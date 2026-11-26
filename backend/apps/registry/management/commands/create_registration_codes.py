"""Gera equipes prontas para inscrição e exporta seus códigos de acesso.

Uso:
    python manage.py create_registration_codes --count 20 --output media/codigos.csv

Cada linha vira uma ``Team`` ativa, sem ``registered_at`` e sem ``TeamAuth`` —
exatamente o estado exigido por ``POST /api/v1/teams/register``. A senha NÃO é
gerada aqui: o participante escolhe a senha no formulário. O CSV é confidencial
e fica fora do git (``backend/media/`` é ignorado).
"""

import csv
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.registry.models import Team


class Command(BaseCommand):
    help = "Cria códigos de inscrição (UUID) e exporta uma lista em CSV."

    def add_arguments(self, parser):
        parser.add_argument(
            "--count",
            type=int,
            default=10,
            help="Quantidade de códigos válidos a gerar (default: 10).",
        )
        parser.add_argument(
            "--prefix",
            default="Equipe",
            help="Prefixo do nome das equipes (default: Equipe).",
        )
        parser.add_argument(
            "--course",
            default="Engenharia",
            help="Curso gravado nas equipes criadas (default: Engenharia).",
        )
        parser.add_argument(
            "--campus",
            default="Campus Central",
            help="Campus gravado nas equipes criadas (default: Campus Central).",
        )
        parser.add_argument(
            "--output",
            type=Path,
            default=Path("media/registration-codes.csv"),
            help="Arquivo CSV de saída (default: media/registration-codes.csv).",
        )

    def handle(self, *args, **options):
        count = options["count"]
        if count < 1:
            raise CommandError("--count deve ser maior que zero.")

        output: Path = options["output"]
        output.parent.mkdir(parents=True, exist_ok=True)

        rows = []
        skipped = 0
        number = 1
        attempts = 0
        max_attempts = count * 10 + 1000

        while len(rows) < count and attempts < max_attempts:
            name = f"{options['prefix']} {number:03d}"
            number += 1
            attempts += 1

            team, created = Team.objects.get_or_create(
                name=name,
                defaults={
                    "course": options["course"],
                    "campus": options["campus"],
                    "status": "active",
                },
            )
            if not created and (
                team.registered_at is not None or hasattr(team, "auth")
            ):
                skipped += 1
                continue

            rows.append(
                {
                    "team_id": team.pk,
                    "name": team.name,
                    "registration_code": str(team.registration_code),
                }
            )

        if len(rows) < count:
            raise CommandError(
                f"Só foi possível gerar {len(rows)} de {count} códigos; "
                "aumente o max_attempts ou escolha outro --prefix."
            )

        with output.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle, fieldnames=["team_id", "name", "registration_code"]
            )
            writer.writeheader()
            writer.writerows(rows)

        self.stdout.write(
            self.style.SUCCESS(
                f"gerados={len(rows)} ignorados={skipped} arquivo={output}"
            )
        )
