#!/usr/bin/env python3
"""Exporta check-ins/conformidade da origem para merge idempotente pós-evento.

A chave de merge é ``CheckIn.uuid``; sujeitos e sessões são exportados por
chaves naturais estáveis (IDs locais não são portáveis entre Oracle e LAN).
Nenhum nome/e-mail de participante sai no arquivo (LGPD).
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import django
from django.apps import apps as django_apps

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
if not django_apps.ready:
    django.setup()

from apps.checkin.models import CheckIn, ConformityCheck  # noqa: E402

FORMAT = "mrp-checkin-merge-v1"


def session_key(session):
    return {
        "name": session.name,
        "kind": session.kind,
        "date": session.date.isoformat(),
    }


def member_key(member):
    return {
        "registration_code": str(member.team.registration_code),
        "ra": member.ra,
    }


def vehicle_key(vehicle):
    return {
        "registration_code": str(vehicle.team.registration_code),
        "name": vehicle.name,
    }


def build_payload():
    return {
        "format": FORMAT,
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "checkins": [
            {
                "uuid": str(checkin.uuid),
                "session": session_key(checkin.session),
                "subject_type": checkin.subject_type,
                "subject": (
                    member_key(checkin.member)
                    if checkin.subject_type == "member" and checkin.member
                    else vehicle_key(checkin.vehicle)
                    if checkin.subject_type == "vehicle" and checkin.vehicle
                    else None
                ),
                "staff_username": checkin.staff.username,
                "last_seen_at": checkin.last_seen_at.isoformat(),
                "created_at": checkin.created_at.isoformat(),
            }
            for checkin in CheckIn.objects.select_related(
                "session", "member__team", "vehicle__team", "staff"
            )
        ],
        "conformity": [
            {
                "session": session_key(check.session),
                "vehicle": vehicle_key(check.vehicle),
                "staff_username": check.staff.username,
                "result": check.result,
                "items": check.items,
                "notes": check.notes,
                "checked_at": check.checked_at.isoformat(),
                "created_at": check.created_at.isoformat(),
            }
            for check in ConformityCheck.objects.select_related(
                "session", "vehicle__team", "staff"
            )
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", help="arquivo de saída (default: stdout)")
    args = parser.parse_args(argv if argv is not None else [])
    text = json.dumps(build_payload(), ensure_ascii=False, indent=2, sort_keys=True)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
