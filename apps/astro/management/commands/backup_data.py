import os
import tempfile
import uuid
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.astro.backups import backup_bundle


class Command(BaseCommand):
    help = "Copia base e imágenes; --upload envía a un bucket privado dedicado."

    def add_arguments(self, parser):
        parser.add_argument("destination", nargs="?")
        parser.add_argument("--upload", action="store_true")

    def handle(self, *args, **options):
        if not options["destination"] and not options["upload"]:
            raise CommandError("Especifica un destino local o --upload.")
        bucket = os.environ.get("BACKUP_BUCKET", "")
        if options["upload"] and (
            not bucket or bucket == os.environ.get("AWS_STORAGE_BUCKET_NAME")
        ):
            raise CommandError(
                "BACKUP_BUCKET debe ser un bucket privado dedicado, distinto al de imágenes."
            )
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(options["destination"] or Path(tmp) / "backup.zip")
            try:
                manifest = backup_bundle(destination)
                if options["upload"]:
                    import boto3

                    client = boto3.client(
                        "s3",
                        endpoint_url=os.environ.get("AWS_S3_ENDPOINT_URL") or None,
                        region_name=os.environ.get("AWS_S3_REGION_NAME", "us-east-1"),
                    )
                    key = (
                        "astroguide/"
                        + timezone.now().strftime("%Y/%m/%d/%H%M%S-")
                        + uuid.uuid4().hex
                        + ".zip"
                    )
                    client.upload_file(
                        str(destination),
                        bucket,
                        key,
                        ExtraArgs={
                            "ServerSideEncryption": "AES256",
                            "ContentType": "application/zip",
                        },
                    )
                    self.stdout.write("Copia enviada al bucket privado: " + key)
            except Exception as exc:
                raise CommandError(
                    "No se completó la copia. Revisa destino, cliente PostgreSQL y almacenamiento."
                ) from exc
            self.stdout.write(f'Copia creada: {len(manifest["files"])} archivos.')
