import logging
import uuid
from datetime import date
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from pypdf import PdfReader

from apps.checkin.models import CheckIn
from apps.registry.models import EventSession, Member, Team

from .logging import PiiScrubber
from .models import CertificateDelivery
from .services.certificate_service import format_event_date, render_certificate


def _scrub(message, args=()):
    record = logging.LogRecord("test", logging.INFO, __file__, 1, message, args, None)
    PiiScrubber().filter(record)
    return record.getMessage()


class PiiScrubberTest(SimpleTestCase):
    def test_scrubs_email(self):
        out = _scrub("participante ana@example.com registrado")
        self.assertNotIn("ana@example.com", out)
        self.assertIn("[EMAIL_REDACTED]", out)

    def test_scrubs_authorization_header(self):
        out = _scrub("falha auth para token Authorization: Bearer abc.def.ghi")
        self.assertNotIn("abc.def.ghi", out)
        self.assertIn("[REDACTED]", out)

    def test_scrubs_cookie_header(self):
        out = _scrub("request invalido Cookie: sessionid=deadbeef1234")
        self.assertNotIn("deadbeef1234", out)
        self.assertIn("[REDACTED]", out)

    def test_scrubs_name_in_json(self):
        out = _scrub('{"action": "checkin.presence", "name": "Maria Silva"}')
        self.assertNotIn("Maria Silva", out)

    def test_scrubs_formatted_arguments(self):
        out = _scrub("duplicado %s", ("ana@example.com",))
        self.assertNotIn("ana@example.com", out)

    def test_percent_literal_is_safe(self):
        out = _scrub("progresso 100% ok")
        self.assertIn("100%", out)


TEMPLATE_PATH = (
    settings.BASE_DIR.parent / "Certificado de Participação - Mousetrap Racing.pdf"
)


@override_settings(
    CERTIFICATE_TEMPLATE_PATH=TEMPLATE_PATH,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class CertificateServiceTests(SimpleTestCase):
    def test_format_event_date(self):
        self.assertEqual(format_event_date(date(2026, 12, 5)), "5 de dezembro de 2026")

    def test_render_overlays_name_and_session_date(self):
        pdf_bytes = render_certificate("  Ana   Silva ", date(2026, 12, 5))
        text = "".join(
            page.extract_text() for page in PdfReader(BytesIO(pdf_bytes)).pages
        )

        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertIn("Ana Silva", text)
        self.assertIn("5 de dezembro de 2026", text)

    def test_render_rejects_blank_name(self):
        with self.assertRaises(ValueError):
            render_certificate("   ", date(2026, 12, 5))


@override_settings(
    CERTIFICATE_TEMPLATE_PATH=TEMPLATE_PATH,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class SendCertificatesCommandTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(
            username="fiscal.certificados", password="SenhaForte123!"
        )
        self.team = Team.objects.create(
            name="Equipe Certificados",
            course="Engenharia",
            campus="Campus",
            registration_code=uuid.uuid4(),
        )
        now = timezone.now()
        self.members = Member.objects.bulk_create(
            [
                Member(
                    team=self.team,
                    name="Ana Lider",
                    email="ana.cert@exemplo.test",
                    ra="RACERT001",
                    role="leader",
                    consent_at=now,
                    consent_version=2,
                ),
                Member(
                    team=self.team,
                    name="Bruno Membro",
                    email="bruno.cert@exemplo.test",
                    ra="RACERT002",
                    role="member",
                    consent_at=now,
                    consent_version=2,
                ),
                Member(
                    team=self.team,
                    name="Carla Ausente",
                    email="carla.cert@exemplo.test",
                    ra="RACERT003",
                    role="member",
                    consent_at=now,
                    consent_version=2,
                ),
                Member(
                    team=self.team,
                    name="Diego Revogado",
                    email="apagado.4@mousetrap.local",
                    ra="RACERT004",
                    role="member",
                    consent_at=None,
                    consent_version=None,
                ),
            ]
        )
        self.validation = EventSession.objects.create(
            name="Validação",
            kind="validation",
            date=date(2026, 11, 28),
            status="closed",
        )
        self.final = EventSession.objects.create(
            name="Final", kind="final", date=date(2026, 12, 5), status="closed"
        )
        self.planned = EventSession.objects.create(
            name="Planejada", kind="final", date=date(2026, 12, 12), status="planned"
        )
        for member, session in [
            (self.members[0], self.validation),
            (self.members[0], self.final),
            (self.members[1], self.validation),
            (self.members[2], self.planned),
            (self.members[3], self.final),
        ]:
            CheckIn.objects.create(
                session=session,
                subject_type="member",
                member=member,
                staff=self.staff,
            )

    def test_sends_once_to_present_members_using_latest_session(self):
        stdout = StringIO()

        call_command("send_certificates", stdout=stdout)

        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(
            {message.to[0] for message in mail.outbox},
            {"ana.cert@exemplo.test", "bruno.cert@exemplo.test"},
        )
        self.assertEqual(CertificateDelivery.objects.count(), 2)
        self.assertEqual(
            CertificateDelivery.objects.get(member=self.members[0]).session, self.final
        )
        self.assertEqual(
            CertificateDelivery.objects.get(member=self.members[1]).session,
            self.validation,
        )
        filename, content, mimetype = mail.outbox[0].attachments[0]
        self.assertTrue(filename.startswith("certificado-"))
        self.assertTrue(filename.endswith(".pdf"))
        self.assertTrue(content.startswith(b"%PDF"))
        self.assertEqual(mimetype, "application/pdf")
        self.assertIn("enviados=2", stdout.getvalue())

    def test_second_run_is_idempotent_and_force_resends(self):
        call_command("send_certificates", stdout=StringIO())
        call_command("send_certificates", stdout=StringIO())

        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(CertificateDelivery.objects.count(), 2)

        call_command("send_certificates", "--force", stdout=StringIO())

        self.assertEqual(len(mail.outbox), 4)
        self.assertEqual(CertificateDelivery.objects.count(), 2)

    def test_dry_run_writes_pdfs_without_sending_or_recording(self):
        with TemporaryDirectory() as directory:
            stdout = StringIO()

            call_command(
                "send_certificates",
                "--dry-run",
                "--output-dir",
                directory,
                stdout=stdout,
            )

            self.assertEqual(len(mail.outbox), 0)
            self.assertEqual(CertificateDelivery.objects.count(), 0)
            self.assertEqual(len(list(Path(directory).glob("*.pdf"))), 2)
        self.assertIn("dry_run=2", stdout.getvalue())

    def test_session_filter_limits_recipients(self):
        call_command(
            "send_certificates", "--session", str(self.validation.pk), stdout=StringIO()
        )

        self.assertEqual(len(mail.outbox), 2)
        self.assertTrue(
            all(
                delivery.session_id == self.validation.pk
                for delivery in CertificateDelivery.objects.all()
            )
        )
