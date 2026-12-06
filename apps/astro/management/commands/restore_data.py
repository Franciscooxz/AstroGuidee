import os

import dj_database_url
from django.core.management.base import BaseCommand, CommandError

from apps.astro.backups import restore_bundle


class Command(BaseCommand):
    help = "Comprueba y restaura una copia únicamente en base y carpeta nuevas."

    def add_arguments(self, parser):
        parser.add_argument("bundle")
        parser.add_argument("--media-directory", required=True)
        parser.add_argument("--database-path")

    def handle(self, *args, **options):
        target = os.environ.get("RESTORE_DATABASE_URL")
        try:
            restore_bundle(
                options["bundle"],
                options["media_directory"],
                options["database_path"],
                dj_database_url.parse(target) if target else None,
            )
        except Exception as exc:
            raise CommandError(
                "No se completó la restauración. Comprueba integridad y que los destinos sean nuevos y estén aislados."
            ) from exc
        self.stdout.write(
            "Copia restaurada en destinos aislados. Valida la app antes de cambiar tráfico."
        )
