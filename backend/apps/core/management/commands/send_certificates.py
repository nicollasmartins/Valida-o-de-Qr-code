"""Envia certificado de participação por e-mail aos participantes presentes.

Extensão autorizada ao Projeto 7: o texto original cobre apenas presença e
conformidade. A seleção usa CheckIn de membros em sessões fechadas; quando a
pessoa comparece em mais de uma sessão, prevalece a mais recente. Nenhum nome
ou e-mail entra em logs — a saída usa apenas IDs opacos.
"""

import logging
from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.mail import EmailMessage

from apps.checkin.models import CheckIn
from apps.core.models import CertificateDelivery
from apps.core.services.certificate_service import render_certificate
from apps.registry.models import EventSession

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Gera e envia certificados aos membros com check-in em sessões fechadas."

    def add_arguments(self, parser):
        parser.add_argument(
            "--session",
            type=int,
            help="ID de uma EventSession específica (padrão: todas as fechadas).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Gera os PDFs e mostra o que seria enviado, sem envio nem gravação.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Reenvia mesmo quando já existe entrega registrada como sent.",
        )
        parser.add_argument(
            "--output-dir",
            type=Path,
            help="Diretório local para salvar os PDFs gerados (fora do git).",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=0,
            help="Limita o número de destinatários (0 = todos).",
        )

    def _select_recipients(self, session_id):
        sessions = EventSession.objects.filter(status="closed")
        if session_id:
            sessions = sessions.filter(pk=session_id)
        if not sessions.exists():
            raise CommandError("Nenhuma sessão fechada encontrada para emissão.")

        checkins = (
            CheckIn.objects.filter(
                session__in=sessions,
                subject_type="member",
                member__isnull=False,
            )
            .select_related("member", "session")
            .order_by("session__date", "pk")
        )

        latest = {}
        for checkin in checkins:
            member = checkin.member
            if member.consent_at is None:
                continue
            if not member.email or member.email.lower().startswith("apagado."):
                continue
            key = (checkin.session.date, checkin.session_id)
            current = latest.get(member.pk)
            if current is None or key > (current.session.date, current.session_id):
                latest[member.pk] = checkin

        return sorted(latest.values(), key=lambda item: (item.member.name, item.pk))

    def handle(self, *args, **options):
        template = Path(settings.CERTIFICATE_TEMPLATE_PATH)
        if not template.is_file():
            raise CommandError(f"Template de certificado não encontrado: {template}")

        recipients = self._select_recipients(options["session"])
        if options["limit"] > 0:
            recipients = recipients[: options["limit"]]

        output_dir = options["output_dir"]
        if output_dir:
            output_dir.mkdir(parents=True, exist_ok=True)

        stats = {"would_send": 0, "sent": 0, "failed": 0, "skipped": 0, "generated": 0}

        for checkin in recipients:
            member = checkin.member
            event_date: date = checkin.session.date

            existing = CertificateDelivery.objects.filter(
                member=member, session=checkin.session
            ).first()
            if existing and existing.status == "sent" and not options["force"]:
                stats["skipped"] += 1
                logger.info(
                    "certificate.skipped member_id=%s session_id=%s",
                    member.pk,
                    checkin.session_id,
                )
                continue

            pdf_bytes = render_certificate(member.name, event_date)
            stats["generated"] += 1
            filename = f"certificado-{member.pk}-{checkin.session_id}.pdf"

            if output_dir:
                (output_dir / filename).write_bytes(pdf_bytes)

            if options["dry_run"]:
                stats["would_send"] += 1
                self.stdout.write(
                    f"dry-run member_id={member.pk} session_id={checkin.session_id} "
                    f"date={event_date.isoformat()} pdf={filename}"
                )
                continue

            message = EmailMessage(
                subject=settings.CERTIFICATE_SUBJECT,
                body=settings.CERTIFICATE_BODY,
                to=[member.email],
            )
            message.attach(filename, pdf_bytes, "application/pdf")
            try:
                message.send(fail_silently=False)
            except Exception as exc:  # SMTP indisponível não impede o restante.
                error_code = type(exc).__name__[:64]
                stats["failed"] += 1
                logger.warning(
                    "certificate.send_failed member_id=%s session_id=%s error=%s",
                    member.pk,
                    checkin.session_id,
                    error_code,
                )
            else:
                error_code = ""
                stats["sent"] += 1
                logger.info(
                    "certificate.sent member_id=%s session_id=%s",
                    member.pk,
                    checkin.session_id,
                )

            CertificateDelivery.objects.update_or_create(
                member=member,
                session=checkin.session,
                defaults={
                    "status": "failed" if error_code else "sent",
                    "error_code": error_code,
                },
            )

        self.stdout.write(
            self.style.SUCCESS(
                "certificados: gerados={generated} enviados={sent} falhas={failed} "
                "dry_run={would_send} ignorados={skipped}".format(**stats)
            )
        )
