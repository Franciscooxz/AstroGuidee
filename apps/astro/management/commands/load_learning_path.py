from django.core.management.base import BaseCommand, CommandError

from apps.astro.content import apply_release


class Command(BaseCommand):
    help = "Valida una versión y muestra el resultado sin guardar, salvo --apply."

    def add_arguments(self, parser):
        parser.add_argument("--version", default="2026.11.24")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        try:
            changed = apply_release(options["version"], dry_run=not options["apply"])
        except (ValueError, OSError, RuntimeError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            "Versión ya aplicada; no se modifica el contenido editorial."
            if not changed
            else (
                "Versión aplicada."
                if options["apply"]
                else "Versión validada; no se guardaron cambios. Usa --apply para publicarla."
            )
        )
