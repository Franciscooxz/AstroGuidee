from django.apps import AppConfig


class AstroConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.astro"
    label = "astro"
    verbose_name = "AstroCards"

    def ready(self):
        from . import checks  # noqa: F401
