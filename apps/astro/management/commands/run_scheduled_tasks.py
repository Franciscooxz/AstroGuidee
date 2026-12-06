from datetime import timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.astro.models import JobState


class Command(BaseCommand):
    help = "Ejecutar cada hora: recordatorios, cierres pendientes y limpieza de límites."

    def handle(self, *args, **options):
        failures = []
        for name in ("send_reminders", "leagues_rollover", "prune_rate_limits"):
            now = timezone.now()
            with transaction.atomic():
                JobState.objects.get_or_create(name=name)
                job = JobState.objects.select_for_update().get(pk=name)
                if job.lease_until and job.lease_until > now:
                    self.stdout.write(f"{name}: ya está en ejecución.")
                    continue
                job.started_at = now
                job.lease_until = now + timedelta(minutes=55)
                job.save()
            try:
                call_command(name, stdout=self.stdout, stderr=self.stderr)
            except Exception:
                failures.append(name)
                JobState.objects.filter(pk=name).update(failed_at=timezone.now(), lease_until=None)
            else:
                JobState.objects.filter(pk=name).update(
                    succeeded_at=timezone.now(), lease_until=None
                )
        if failures:
            raise CommandError("Tareas fallidas: " + ", ".join(failures))
