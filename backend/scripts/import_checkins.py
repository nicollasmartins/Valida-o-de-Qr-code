#!/usr/bin/env python3
"""Importa check-ins para o banco de destino com merge idempotente.

Chave de merge: ``CheckIn.uuid``. Se o UUID já existe, a linha é ignorada;
se já existe check-in para (sessão, sujeito), o UUID ausente é tratado como
duplicata lógica e também ignorado — nunca duplicamos presença.
"""

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

import django
from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.dateparse import parse_datetime

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
if not django_apps.ready:
    django.setup()

from apps.registry.models import EventSession, Member, Vehicle  # noqa: E402
from apps.checkin.models import CheckIn, ConformityCheck  # noqa: E402

FORMAT = "mrp-checkin-merge-v1"


def _session(raw):
    return EventSession.objects.filter(
        name=raw["name"],
        kind=raw["kind"],
        date=date.fromisoformat(raw["date"]),
    ).first()


def _member(raw):
    if not raw:
        return None
    return Member.objects.filter(
        team__registration_code=raw["registration_code"], ra=raw["ra"]
    ).first()


def _vehicle(raw):
    if not raw:
        return None
    return Vehicle.objects.filter(
        team__registration_code=raw["registration_code"], name=raw["name"]
    ).first()


def _staff(username):
    return get_user_model().objects.filter(username=username, is_active=True).first()


def import_payload(payload, dry_run=False):
    if payload.get("format") != FORMAT:
        raise ValueError(f"formato inesperado: {payload.get('format')!r}")
    stats = {
        "checkins_created": 0,
        "checkins_skipped": 0,
        "conformity_created": 0,
        "conformity_skipped": 0,
    }

    with transaction.atomic():
        for raw in payload.get("checkins", []):
            session = _session(raw["session"])
            subject = (
                _member(raw.get("subject"))
                if raw["subject_type"] == "member"
                else _vehicle(raw.get("subject"))
            )
            staff = _staff(raw.get("staff_username"))
            if session is None or subject is None or staff is None:
                stats["checkins_skipped"] += 1
                continue
            if CheckIn.objects.filter(uuid=raw["uuid"]).exists():
                stats["checkins_skipped"] += 1
                continue
            fields = {
                "session": session,
                "subject_type": raw["subject_type"],
                "member": subject if raw["subject_type"] == "member" else None,
                "vehicle": subject if raw["subject_type"] == "vehicle" else None,
                "staff": staff,
            }
            duplicate = CheckIn.objects.filter(
                session=session,
                subject_type=raw["subject_type"],
                member=fields["member"],
                vehicle=fields["vehicle"],
            ).exists()
            if duplicate:
                stats["checkins_skipped"] += 1
                continue
            if not dry_run:
                CheckIn.objects.create(
                    uuid=raw["uuid"],
                    last_seen_at=parse_datetime(raw["last_seen_at"]),
                    **fields,
                )
            stats["checkins_created"] += 1

        for raw in payload.get("conformity", []):
            session = _session(raw["session"])
            vehicle = _vehicle(raw.get("vehicle"))
            staff = _staff(raw.get("staff_username"))
            if session is None or vehicle is None or staff is None:
                stats["conformity_skipped"] += 1
                continue
            fields = {
                "session": session,
                "vehicle": vehicle,
                "staff": staff,
                "result": raw["result"],
                "checked_at": parse_datetime(raw["checked_at"]),
            }
            if ConformityCheck.objects.filter(**fields).exists():
                stats["conformity_skipped"] += 1
                continue
            if not dry_run:
                ConformityCheck.objects.create(
                    items=raw.get("items", {}),
                    notes=raw.get("notes", ""),
                    **fields,
                )
            stats["conformity_created"] += 1
        if dry_run:
            transaction.set_rollback(True)
    return stats


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="arquivo JSON exportado por export_checkins.py")
    parser.add_argument("--dry-run", action="store_true", help="valida sem gravar")
    args = parser.parse_args(argv if argv is not None else [])
    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    stats = import_payload(payload, dry_run=args.dry_run)
    print(json.dumps(stats, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
