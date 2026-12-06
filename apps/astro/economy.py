"""Operaciones de saldo: bloquear perfil antes de leer y registrar cada movimiento."""

from datetime import timedelta
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from . import domain as d
from .models import BalanceEntry, Checkout, MissionClaim, Profile, Purchase, ShopItem


class OperationError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def locked_profile(user):
    # Solo dentro de atomic: orden común perfil -> intento/compra -> estadísticas.
    Profile.objects.get_or_create(user=user)
    return Profile.objects.select_for_update().get(user=user)


def opening_balance(profile):
    BalanceEntry.objects.get_or_create(
        user=profile.user,
        reference="opening",
        defaults={
            "reason": "opening",
            "xp_delta": profile.xp,
            "coins_delta": profile.coins,
            "xp_after": profile.xp,
            "coins_after": profile.coins,
        },
    )


def record_balance(profile, before, reference, reason):
    return BalanceEntry.objects.create(
        user=profile.user,
        reference=reference,
        reason=reason,
        xp_delta=profile.xp - before[0],
        coins_delta=profile.coins - before[1],
        xp_after=profile.xp,
        coins_after=profile.coins,
    )


@transaction.atomic
def refresh_hearts(user):
    profile = locked_profile(user)
    d._refill_hearts(profile)
    profile.save(update_fields=["hearts", "hearts_updated"])
    return profile


@transaction.atomic
def prepare_checkouts(user, items):
    locked_profile(user)
    for item in items:
        checkout = Checkout.objects.filter(
            user=user,
            item=item,
            price=item.price,
            effect=item.effect,
            completed_at__isnull=True,
            expires_at__gt=timezone.now(),
        ).first()
        if not checkout:
            checkout = Checkout.objects.create(
                user=user,
                item=item,
                price=item.price,
                effect=item.effect,
                expires_at=timezone.now() + timedelta(minutes=30),
            )
        item.checkout_id = checkout.pk


@transaction.atomic
def buy(user, key, checkout_id):
    profile = locked_profile(user)
    try:
        checkout_id = UUID(str(checkout_id))
    except ValueError:
        raise OperationError("Abre la tienda de nuevo para confirmar la compra.", 400) from None
    checkout = (
        Checkout.objects.select_for_update()
        .filter(pk=checkout_id, user=user, item__key=key)
        .first()
    )
    if not checkout:
        raise OperationError("Compra no disponible.", 404)
    if checkout.completed_at:
        return checkout.result
    item = ShopItem.objects.select_for_update().get(pk=checkout.item_id)
    if (
        checkout.expires_at <= timezone.now()
        or not item.is_active
        or (item.price, item.effect) != (checkout.price, checkout.effect)
    ):
        raise OperationError("La oferta cambió o caducó. Vuelve a abrir la tienda.")
    d._refill_hearts(profile)
    if item.effect == "frame" and Purchase.objects.filter(user=user, item=item).exists():
        raise OperationError("Ya tienes ese marco.")
    if item.effect == "double_xp" and profile.double_xp_pending:
        raise OperationError("Ya tienes doble XP pendiente.")
    if item.effect == "refill_hearts" and profile.hearts >= d.HEARTS_MAX:
        raise OperationError("Ya tienes todas tus vidas.")
    if profile.coins < item.price:
        raise OperationError("No tienes suficientes Cosmos.")
    opening_balance(profile)
    before = (profile.xp, profile.coins)
    profile.coins -= item.price
    if item.effect == "streak_freeze":
        profile.streak_freezes += 1
    elif item.effect == "double_xp":
        profile.double_xp_pending = True
    elif item.effect == "refill_hearts":
        profile.hearts = d.HEARTS_MAX
        profile.hearts_updated = timezone.now()
    elif item.effect == "frame":
        Purchase.objects.create(user=user, item=item)
        profile.frame = item.key
    else:
        raise OperationError("Artículo no disponible.")
    profile.save(
        update_fields=[
            "coins",
            "streak_freezes",
            "double_xp_pending",
            "hearts",
            "hearts_updated",
            "frame",
        ]
    )
    record_balance(profile, before, f"purchase:{checkout.pk}", "purchase")
    checkout.result = {
        "message": f'Compraste "{item.name}". Te quedan {profile.coins} Cosmos.',
        "coins": profile.coins,
    }
    checkout.completed_at = timezone.now()
    checkout.save(update_fields=["result", "completed_at"])
    return checkout.result


@transaction.atomic
def claim_mission(user, key):
    profile = locked_profile(user)
    items, week = d._build_missions(user)
    mission = next((item for item in items if item["key"] == key), None)
    if not mission or not mission["done"]:
        raise OperationError("Aún no completaste esa misión.")
    _, created = MissionClaim.objects.get_or_create(user=user, mission_key=key, week_key=week)
    if not created:
        return "Ya reclamaste esa misión."
    opening_balance(profile)
    before = (profile.xp, profile.coins)
    profile.add_coins(mission["reward"])
    profile.save(update_fields=["coins"])
    record_balance(profile, before, f"mission:{week}:{key}", "mission")
    return f'Misión completada: +{mission["reward"]} Cosmos.'


@transaction.atomic
def open_chest(user):
    profile = locked_profile(user)
    if profile.pending_chest <= 0:
        return "No tienes cofres por abrir."
    day = profile.pending_chest
    reference = f"chest:{day}"
    if BalanceEntry.objects.filter(user=user, reference=reference).exists():
        profile.pending_chest = 0
        profile.save(update_fields=["pending_chest"])
        return "Ya abriste ese cofre."
    opening_balance(profile)
    before = (profile.xp, profile.coins)
    reward = dict(d.STREAK_REWARDS).get(day, 15)
    profile.add_coins(reward)
    profile.streak_freezes += int(day >= 7)
    profile.pending_chest = 0
    profile.save(update_fields=["coins", "streak_freezes", "pending_chest"])
    record_balance(profile, before, reference, "chest")
    return f"Cofre de {day} días abierto: +{reward} Cosmos."


@transaction.atomic
def equip(user, key):
    profile = locked_profile(user)
    if (
        key != "none"
        and not Purchase.objects.filter(
            user=user, item__key=key, item__effect="frame", item__is_active=True
        ).exists()
    ):
        raise OperationError("No tienes ese marco.", 403)
    profile.frame = "" if key == "none" else key
    profile.save(update_fields=["frame"])
