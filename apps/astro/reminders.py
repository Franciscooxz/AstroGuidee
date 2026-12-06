"""Reclama un envío antes de llamar a SMTP para evitar envíos concurrentes."""

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from .economy import locked_profile
from .models import Notification, ReminderDelivery, ReviewItem

logger = logging.getLogger(__name__)


def deliver(user, retry_failed=False):
    now = timezone.localtime()
    with transaction.atomic():
        profile = locked_profile(user)
        if not user.is_active or not profile.reminder_on or profile.last_reminded == now.date():
            return False
        if retry_failed:
            delivery = ReminderDelivery.objects.filter(
                user=user, day=now.date(), status="failed"
            ).first()
            if not delivery:
                return False
            created = False
        else:
            if profile.reminder_hour != now.hour:
                return False
            delivery, created = ReminderDelivery.objects.get_or_create(user=user, day=now.date())
            if not created:
                return False
        text = (
            "Tienes un repaso esperando en AstroGuide."
            if ReviewItem.objects.filter(user=user).exists()
            else "Tu ruta de AstroGuide te espera."
        )
        path = reverse("astro:review")
        if created:
            Notification.push(user, text, icon="progress", url=path)
        delivery.status = "sending"
        delivery.save(update_fields=["status", "updated_at"])
    try:
        if user.email:
            count = send_mail(
                "Tu repaso de AstroGuide",
                f"{text}\n\n{settings.APP_BASE_URL}{path}",
                settings.DEFAULT_FROM_EMAIL,
                [user.email],
                fail_silently=False,
            )
            if count != 1:
                raise RuntimeError("SMTP did not confirm delivery")
    except Exception:
        ReminderDelivery.objects.filter(pk=delivery.pk).update(
            status="failed", updated_at=timezone.now()
        )
        logger.error(
            "Reminder delivery failed (delivery_id=%s); manual retry required", delivery.pk
        )
        raise RuntimeError("No se pudo confirmar el envío; revisa el servicio de correo.") from None
    with transaction.atomic():
        profile = locked_profile(user)
        profile.last_reminded = now.date()
        profile.save(update_fields=["last_reminded"])
        ReminderDelivery.objects.filter(pk=delivery.pk).update(
            status="sent", updated_at=timezone.now()
        )
    return True
