"""Elimina contadores antiabuso caducados; ejecutar diariamente."""

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.astro.models import RateLimitBucket


class Command(BaseCommand):
    help = "Elimina contadores antiabuso caducados."

    def handle(self, *args, **options):
        count, _ = RateLimitBucket.objects.filter(expires_at__lte=timezone.now()).delete()
        self.stdout.write(f"Contadores eliminados: {count}")
