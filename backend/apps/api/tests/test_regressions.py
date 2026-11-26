"""Regressões das correções de robustez/auditoria (M0–M5)."""

import json
import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.credentials.services import qr_service
from apps.registry.models import EventSession, Member, Team

from .helpers import api_override_settings, make_keypair

User = get_user_model()


@api_override_settings()
class ApiRegressionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.staff = User.objects.create_user(
            username="staff.regressions", password="SenhaForte123!", is_staff=True
        )

    def _token(self):
        response = self.client.post(
            "/api/v1/auth/staff/login",
            {"username": "staff.regressions", "password": "SenhaForte123!"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["token"]

    def test_staff_login_success_and_x_request_id(self):
        token = self._token()
        self.assertTrue(token)
        response = self.client.get(
            "/api/v1/sessions", HTTP_AUTHORIZATION=f"Bearer {token}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers.get("X-Request-ID"))

    def test_session_list_invalid_status_400(self):
        token = self._token()
        response = self.client.get(
            "/api/v1/sessions?status=inexistente",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "invalid_request")

    def test_public_key_endpoint(self):
        response = self.client.get("/api/v1/credentials/public-key")
        self.assertEqual(response.status_code, 200)
        self.assertIn("BEGIN PUBLIC KEY", response.content.decode("ascii"))

    def test_non_numeric_pk_404(self):
        token = self._token()
        response = self.client.post(
            "/api/v1/credentials/issue/member/abc",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        self.assertEqual(response.status_code, 404)

    @override_settings(TRUSTED_PROXY_IPS=["10.0.0.1"], NUM_PROXIES=1)
    def test_audit_ip_trusts_proxy_only_when_configured(self):
        from apps.core.services.audit_service import request_ip

        class Request:
            META = {
                "REMOTE_ADDR": "10.0.0.1",
                "HTTP_X_FORWARDED_FOR": "198.51.100.7, 10.0.0.1",
            }

        class ForgedRequest:
            META = {
                "REMOTE_ADDR": "203.0.113.9",
                "HTTP_X_FORWARDED_FOR": "198.51.100.7",
            }

        self.assertEqual(request_ip(Request()), "10.0.0.1")
        self.assertEqual(request_ip(ForgedRequest()), "203.0.113.9")

    @override_settings(
        ED25519_PRIVATE_PATH=None,
        ED25519_PUBLIC_PATH=None,
    )
    def test_missing_keys_are_503_not_500(self):
        import tempfile
        from pathlib import Path

        missing = Path(tempfile.mkdtemp()) / "missing.pem"
        with override_settings(
            ED25519_PRIVATE_PATH=missing, ED25519_PUBLIC_PATH=missing
        ):
            response = self.client.post(
                "/api/v1/auth/staff/login",
                {"username": "staff.regressions", "password": "SenhaForte123!"},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "signing_unavailable")


@api_override_settings()
class ConformityAndConsentRegressionTests(TestCase):
    def setUp(self):
        self.team = Team.objects.create(
            name="Equipe Seis",
            course="Engenharia",
            campus="Campus",
            registration_code=uuid.uuid4(),
        )
        now = timezone.now()
        Member.objects.bulk_create(
            [
                Member(
                    team=self.team,
                    name=f"Participante {idx}",
                    email=f"p{idx}@mousetrap.local",
                    ra=f"RA{idx}",
                    role="leader" if idx == 0 else "member",
                    consent_at=now,
                    consent_version=1,
                )
                for idx in range(6)
            ]
        )
        EventSession.objects.create(
            name="Sessão",
            kind="validation",
            date=timezone.localdate() + timedelta(days=10),
            status="open",
        )

    def test_revoke_consent_with_six_members_does_not_raise(self):
        from apps.registry.services import portal_service

        revoked = portal_service.revoke_consent(self.team)
        self.assertEqual(revoked, 0)
        self.team.refresh_from_db()
        self.assertEqual(self.team.status, "inactive")
        self.assertEqual(self.team.members.count(), 6)


class LoggingRegressionTests(TestCase):
    def test_scrubber_redacts_ra_and_exception_text(self):
        import logging

        from apps.core.logging import JsonFormatter, PiiScrubber

        record = logging.LogRecord(
            "apps",
            logging.ERROR,
            __file__,
            1,
            "RA 123456 e nome 'Maria' vazaram",
            (),
            None,
        )
        PiiScrubber().filter(record)
        payload = json.loads(JsonFormatter().format(record))
        self.assertNotIn("123456", payload["msg"])
        self.assertNotIn("Maria", payload["msg"])


class KeyPairFixtureTests(TestCase):
    def test_make_keypair_is_usable(self):
        import tempfile

        private, public, key = make_keypair(tempfile.mkdtemp())
        self.assertTrue(private.exists())
        self.assertTrue(public.exists())
        self.assertIsNotNone(key)


@api_override_settings()
class PdfReadOnlyRegressionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.staff = User.objects.create_user(
            username="staff.pdf", password="SenhaForte123!", is_staff=True
        )
        self.team = Team.objects.create(
            name="Equipe PDF",
            course="Engenharia",
            campus="Campus",
            registration_code=uuid.uuid4(),
        )
        now = timezone.now()
        members = Member.objects.bulk_create(
            [
                Member(
                    team=self.team,
                    name="Participante PDF",
                    email="pdf0@mousetrap.local",
                    ra="RAPDF0",
                    role="leader",
                    consent_at=now,
                    consent_version=1,
                ),
                *[
                    Member(
                        team=self.team,
                        name=f"Participante PDF {idx}",
                        email=f"pdf{idx}@mousetrap.local",
                        ra=f"RAPDF{idx}",
                        role="member",
                        consent_at=now,
                        consent_version=1,
                    )
                    for idx in range(1, 3)
                ],
            ]
        )
        self.member = members[0]
        self.token = qr_service.issue_token("member", member=self.member)

    def test_pdf_get_does_not_reissue_and_emits_audit(self):
        from apps.core.models import AuditLog
        from apps.core.services.audit_service import ACTION_TEAM_PDF
        from apps.credentials.models import QrToken

        login = self.client.post(
            "/api/v1/auth/staff/login",
            {"username": "staff.pdf", "password": "SenhaForte123!"},
            content_type="application/json",
        )
        self.assertEqual(login.status_code, 200)
        token = login.json()["token"]

        response = self.client.get(
            f"/api/v1/credentials/team/{self.team.pk}/pdf",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.token.refresh_from_db()
        self.assertEqual(self.token.status, "active")
        self.assertEqual(QrToken.objects.filter(member=self.member).count(), 1)
        self.assertTrue(AuditLog.objects.filter(action=ACTION_TEAM_PDF).exists())


@api_override_settings()
class CleanupLgpdCommandTests(TestCase):
    def test_cleanup_anonymizes_old_consent_and_revokes_tokens(self):
        from django.core.management import call_command

        from apps.checkin.models import ConformityCheck
        from apps.credentials.models import QrToken
        from apps.registry.models import Vehicle

        team = Team.objects.create(
            name="Equipe Retenção",
            course="Engenharia",
            campus="Campus",
            registration_code=uuid.uuid4(),
        )
        old_consent = timezone.now() - timedelta(days=400)
        members = Member.objects.bulk_create(
            [
                Member(
                    team=team,
                    name="Participante Antigo",
                    email="antigo0@mousetrap.local",
                    ra="RAANTIGO0",
                    role="leader",
                    consent_at=old_consent,
                    consent_version=1,
                ),
                *[
                    Member(
                        team=team,
                        name=f"Participante Antigo {idx}",
                        email=f"antigo{idx}@mousetrap.local",
                        ra=f"RAANTIGO{idx}",
                        role="member",
                        consent_at=old_consent,
                        consent_version=1,
                    )
                    for idx in range(1, 3)
                ],
            ]
        )
        member = members[0]
        token = qr_service.issue_token("member", member=member)
        vehicle = Vehicle.objects.create(team=team, name="Chassi Antigo")
        session = EventSession.objects.create(
            name="Sessão Antiga",
            kind="final",
            date=timezone.localdate() - timedelta(days=400),
            status="closed",
        )
        ConformityCheck.objects.create(
            vehicle=vehicle,
            session=session,
            staff=User.objects.create_user(
                username="staff.antigo", password="x", is_staff=True
            ),
            result="pass",
            notes="Observação com dado pessoal",
        )

        call_command("cleanup_lgpd", days=365, verbosity=0)

        member.refresh_from_db()
        token.refresh_from_db()
        self.assertEqual(member.name, "[apagado]")
        self.assertIsNone(member.consent_at)
        self.assertEqual(
            QrToken.objects.filter(pk=token.pk, status="revoked").count(), 1
        )
        check = ConformityCheck.objects.get(session=session)
        self.assertEqual(check.notes, "")
