from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.astro.models import Profile, ReminderDelivery
from apps.astro.reminders import deliver


class Command(BaseCommand):
    help = "Envía recordatorios de la hora local; los fallos no se reintentan automáticamente."

    def add_arguments(self, parser):
        parser.add_argument(
            "--retry-failed",
            action="store_true",
            help="Reintenta fallos de hoy. SMTP ambiguo podría duplicar un correo.",
        )

    def handle(self, *args, **options):
        sent = failed = 0
        profiles = Profile.objects.filter(reminder_on=True, user__is_active=True)
        if options["retry_failed"]:
            profiles = profiles.filter(
                user_id__in=ReminderDelivery.objects.filter(
                    day=timezone.localdate(), status="failed"
                ).values("user_id")
            )
        else:
            profiles = profiles.filter(reminder_hour=timezone.localtime().hour)
        for profile in profiles.select_related("user").iterator():
            try:
                sent += deliver(profile.user, retry_failed=options["retry_failed"])
            except RuntimeError:
                failed += 1
        self.stdout.write(f"Avisos enviados: {sent}")
        if failed:
            raise CommandError(
                f"No se confirmaron {failed} envíos; revisa ReminderDelivery y SMTP."
            )
