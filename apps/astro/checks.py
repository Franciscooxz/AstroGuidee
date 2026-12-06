from urllib.parse import urlsplit

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register


@register(Tags.security, deploy=True)
def production_services(app_configs, **kwargs):
    if settings.DEBUG:
        return []
    errors = []
    if (
        settings.EMAIL_BACKEND != "django.core.mail.backends.smtp.EmailBackend"
        or not settings.EMAIL_HOST
        or "localhost" in settings.DEFAULT_FROM_EMAIL
    ):
        errors.append(Error("Configura SMTP y un remitente verificado.", id="astro.E001"))
    if settings.EMAIL_USE_SSL and settings.EMAIL_USE_TLS:
        errors.append(Error("Usa TLS o SSL, no ambos.", id="astro.E002"))
    if settings.MEDIA_STORAGE != "s3" or not settings.STORAGES["default"].get("OPTIONS", {}).get(
        "bucket_name"
    ):
        errors.append(Error("Configura un bucket S3 privado para las imágenes.", id="astro.E003"))
    url = urlsplit(settings.APP_BASE_URL)
    if url.scheme != "https" or not url.netloc or url.path or url.query or url.fragment:
        errors.append(
            Error("APP_BASE_URL debe ser el origen público HTTPS, sin ruta.", id="astro.E004")
        )
    if settings.DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
        errors.append(Error("El despliegue requiere PostgreSQL.", id="astro.E005"))
    if not settings.SENTRY_DSN:
        errors.append(
            Warning(
                "SENTRY_DSN no está configurado; los errores solo quedan en logs.", id="astro.W001"
            )
        )
    return errors
