"""Ejecutar los lunes; repetir el comando no repite ascensos ni notificaciones."""

from django.core.management.base import BaseCommand, CommandError

from apps.astro.economy import OperationError
from apps.astro.leagues import close_week, parse_week, pending_weeks


class Command(BaseCommand):
    help = "Cierra las semanas pendientes sin borrar los puntos de la actual."

    def add_arguments(self, parser):
        parser.add_argument(
            "--week", help="Semana ISO terminada, YYYY-WW; por defecto cierra pendientes."
        )

    def handle(self, *args, **options):
        try:
            weeks = [parse_week(options["week"])] if options["week"] else pending_weeks()
            for week in weeks:
                changed = close_week(week)
                self.stdout.write(f'{week:%G-%V}: {"cerrada" if changed else "ya cerrada"}.')
            if not weeks:
                self.stdout.write("No hay semanas pendientes.")
        except (ValueError, OperationError) as exc:
            raise CommandError(str(exc)) from exc
