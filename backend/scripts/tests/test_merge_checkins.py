"""Testes do merge idempotente Oracle -> LAN (chave = CheckIn.uuid)."""

import json
import uuid
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.checkin.models import CheckIn, ConformityCheck
from apps.registry.models import EventSession, Member, Team, Vehicle

from ..export_checkins import FORMAT, build_payload
from ..import_checkins import import_payload

User = get_user_model()


class MergeCheckinsTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="fiscal.merge", password="SenhaForte123!", is_staff=True
        )
        self.team = Team.objects.create(
            name="Equipe Merge",
            course="Engenharia",
            campus="Campus",
            registration_code=uuid.uuid4(),
        )
        now = timezone.now()
        members = Member.objects.bulk_create(
            [
                Member(
                    team=self.team,
                    name="Pessoa Não Deve Vazar",
                    email="vaza@exemplo.test",
                    ra="RAMERGE00001",
                    role="leader",
                    consent_at=now,
                    consent_version=1,
                ),
                *[
                    Member(
                        team=self.team,
                        name=f"Integrante {idx}",
                        email=f"merge{idx}@exemplo.test",
                        ra=f"RAMERGE{idx:05d}",
                        role="member",
                        consent_at=now,
                        consent_version=1,
                    )
                    for idx in range(2, 4)
                ],
            ]
        )
        self.member = members[0]
        self.vehicle = Vehicle.objects.create(team=self.team, name="Chassi Merge")
        self.session = EventSession.objects.create(
            name="Validação Merge",
            kind="validation",
            date=date(2026, 10, 5),
            status="closed",
        )
        self.checkin = CheckIn.objects.create(
            session=self.session,
            subject_type="member",
            member=self.member,
            staff=self.staff,
        )
        self.conformity = ConformityCheck.objects.create(
            session=self.session,
            vehicle=self.vehicle,
            staff=self.staff,
            result="pass",
            items={"dimensoes": True},
            notes="_ok",
        )

    def _payload_without_local_rows(self):
        payload = build_payload()
        CheckIn.objects.all().delete()
        ConformityCheck.objects.all().delete()
        return payload

    def test_export_format_and_no_name_or_email(self):
        payload = build_payload()
        raw = json.dumps(payload, ensure_ascii=False)

        self.assertEqual(payload["format"], FORMAT)
        self.assertEqual(len(payload["checkins"]), 1)
        self.assertEqual(len(payload["conformity"]), 1)
        self.assertNotIn(self.member.name, raw)
        self.assertNotIn(self.member.email, raw)
        self.assertEqual(payload["checkins"][0]["uuid"], str(self.checkin.uuid))

    def test_import_is_idempotent(self):
        payload = self._payload_without_local_rows()

        first = import_payload(payload)
        self.assertEqual(first["checkins_created"], 1)
        self.assertEqual(first["conformity_created"], 1)
        self.assertEqual(CheckIn.objects.count(), 1)
        self.assertEqual(ConformityCheck.objects.count(), 1)

        second = import_payload(payload)
        self.assertEqual(second["checkins_skipped"], 1)
        self.assertEqual(second["conformity_skipped"], 1)
        self.assertEqual(CheckIn.objects.count(), 1)
        self.assertEqual(ConformityCheck.objects.count(), 1)
        self.assertEqual(CheckIn.objects.get().uuid, self.checkin.uuid)

    def test_dry_run_does_not_write(self):
        payload = self._payload_without_local_rows()

        stats = import_payload(payload, dry_run=True)

        self.assertEqual(stats["checkins_created"], 1)
        self.assertEqual(stats["conformity_created"], 1)
        self.assertEqual(CheckIn.objects.count(), 0)
        self.assertEqual(ConformityCheck.objects.count(), 0)

    def test_wrong_format_is_rejected(self):
        with self.assertRaises(ValueError):
            import_payload({"format": "outro"})
