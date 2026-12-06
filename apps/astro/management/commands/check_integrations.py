import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.mail import get_connection, send_mail
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email


class Command(BaseCommand):
    help = "Comprueba SMTP y opcionalmente sube/lee/elimina una imagen de prueba propia."

    def add_arguments(self, parser):
        parser.add_argument("--storage", action="store_true")
        parser.add_argument("--email-to", help="Destinatario explícito para un correo de prueba.")

    def handle(self, *args, **options):
        if settings.EMAIL_BACKEND != "django.core.mail.backends.smtp.EmailBackend":
            raise CommandError("Selecciona el backend SMTP para comprobar el correo real.")
        try:
            with get_connection() as backend:
                backend.open()
                if options["email_to"]:
                    validate_email(options["email_to"])
                    count = send_mail(
                        "AstroGuide: prueba de correo",
                        "La conexión de correo de AstroGuide funciona.",
                        settings.DEFAULT_FROM_EMAIL,
                        [options["email_to"]],
                        connection=backend,
                    )
                    if count != 1:
                        raise RuntimeError("No confirmation")
            self.stdout.write(
                "SMTP: conexión correcta. La entrega final se confirma en el buzón si se envió un correo."
            )
            if options["storage"]:
                name = default_storage.save(
                    "operations-probe/" + uuid.uuid4().hex + ".txt",
                    ContentFile(b"astroguide-storage-check"),
                )
                try:
                    with default_storage.open(name, "rb") as obj:
                        if obj.read() != b"astroguide-storage-check":
                            raise RuntimeError("Storage mismatch")
                finally:
                    default_storage.delete(name)
                self.stdout.write(
                    "Almacenamiento: escritura, lectura y borrado de prueba correctos."
                )
        except Exception as exc:
            raise CommandError(
                "Falló la integración. Revisa conectividad, permisos y configuración del proveedor."
            ) from exc
