"""Aplica retenção (12 meses) e garante revogação de QR em até 24h.

Uso:
    python manage.py cleanup_lgpd --dry-run
    python manage.py cleanup_lgpd
"""

import json
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.checkin.models import ConformityCheck
from apps.core.services.audit_service import ACTION_CONSENT_REVOKE, write_audit
from apps.credentials.services import qr_service
from apps.registry.models import Member, Team


class Command(BaseCommand):
    help = "Anonimiza dados acima da retenção e revoga QRs pendentes (LGPD)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=365,
            help="retenção em dias (default: 365 = 12 meses)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="mostra o que seria feito sem gravar",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        now = timezone.now()
        cutoff = now - timedelta(days=options["days"])
        revocation_cutoff = now - timedelta(hours=24)
        dry_run = options["dry_run"]

        stale_members = list(
            Member.objects.filter(consent_at__lt=cutoff).select_related("team")
        )
        stats = {
            "anonymized_members": 0,
            "revoked_qr_tokens": 0,
            "inactive_teams_checked": 0,
            "cleared_conformity_notes": 0,
            "dry_run": dry_run,
        }

        for member in stale_members:
            if not dry_run:
                Member.objects.filter(pk=member.pk).update(
                    name="[apagado]",
                    email=f"apagado.{member.pk}@mousetrap.local",
                    ra=f"APAGADO-{member.pk}",
                    consent_at=None,
                    consent_version=None,
                    updated_at=now,
                )
                stats["revoked_qr_tokens"] += qr_service.revoke_for_subject(
                    "member", member=member
                )
                write_audit(
                    ACTION_CONSENT_REVOKE,
                    actor_team=member.team,
                    target_type="member",
                    target_id=member.pk,
                    meta={"reason": "retention_12m"},
                )
            else:
                stats["revoked_qr_tokens"] += member.qr_tokens.filter(
                    status="active"
                ).count()
            stats["anonymized_members"] += 1

        inactive_teams = Team.objects.filter(
            status="inactive", updated_at__lt=revocation_cutoff
        )
        for team in inactive_teams:
            stats["inactive_teams_checked"] += 1
            if not dry_run:
                for member in team.members.all():
                    stats["revoked_qr_tokens"] += qr_service.revoke_for_subject(
                        "member", member=member
                    )
                vehicle = getattr(team, "vehicle", None)
                if vehicle is not None:
                    stats["revoked_qr_tokens"] += qr_service.revoke_for_subject(
                        "vehicle", vehicle=vehicle
                    )
            else:
                active_tokens = sum(
                    member.qr_tokens.filter(status="active").count()
                    for member in team.members.all()
                )
                vehicle = getattr(team, "vehicle", None)
                if vehicle is not None:
                    active_tokens += vehicle.qr_tokens.filter(status="active").count()
                stats["revoked_qr_tokens"] += active_tokens

        old_notes = ConformityCheck.objects.filter(session__date__lt=cutoff.date())
        stats["cleared_conformity_notes"] = old_notes.count()
        if not dry_run:
            old_notes.update(notes="")

        self.stdout.write(json.dumps(stats, sort_keys=True))
