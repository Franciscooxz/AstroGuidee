"""Intentos, movimientos y cierres auditables de la economía educativa."""

import uuid

from django.conf import settings
from django.db import models


class Attempt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE
    )
    owner_key = models.CharField(max_length=80, db_index=True)
    kind = models.CharField(
        max_length=12, choices=[(x, x) for x in ("quiz", "review", "exam", "duel")]
    )
    target_id = models.PositiveBigIntegerField(default=0)
    snapshot = models.JSONField(default=list)
    content_version = models.CharField(max_length=64)
    answers = models.JSONField(default=dict)
    result = models.JSONField(default=dict)
    status = models.CharField(
        max_length=12, default="open", choices=[(x, x) for x in ("open", "complete", "expired")]
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    completed_at = models.DateTimeField(null=True, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["owner_key", "kind", "target_id"],
                condition=models.Q(status="open"),
                name="one_open_attempt_per_target",
            )
        ]


class BalanceEntry(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="balance_entries"
    )
    reference = models.CharField(max_length=100)
    reason = models.CharField(max_length=40)
    xp_delta = models.IntegerField(default=0)
    coins_delta = models.IntegerField(default=0)
    xp_after = models.PositiveIntegerField()
    coins_after = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "reference"], name="unique_balance_reference")
        ]
        ordering = ["id"]


class Checkout(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    item = models.ForeignKey("ShopItem", on_delete=models.PROTECT)
    price = models.PositiveIntegerField()
    effect = models.CharField(max_length=30)
    result = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    completed_at = models.DateTimeField(null=True, blank=True)


class ReviewDay(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    question = models.ForeignKey("Question", on_delete=models.CASCADE)
    day = models.DateField()
    rewarded = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "question", "day"], name="one_review_reward_per_day"
            )
        ]


class WeeklyScore(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    week_start = models.DateField()
    division = models.PositiveSmallIntegerField(default=0)
    xp = models.PositiveIntegerField(default=0)
    perfect = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "week_start"], name="unique_weekly_score")
        ]


class LeagueClosure(models.Model):
    week_start = models.DateField(primary_key=True)
    completed_at = models.DateTimeField(null=True, blank=True)


class LeaguePlacement(models.Model):
    closure = models.ForeignKey(LeagueClosure, on_delete=models.PROTECT)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    rank = models.PositiveIntegerField()
    xp = models.PositiveIntegerField()
    division_before = models.PositiveSmallIntegerField()
    division_after = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["closure", "user"], name="unique_league_placement")
        ]


class ContentRelease(models.Model):
    version = models.CharField(max_length=80, primary_key=True)
    checksum = models.CharField(max_length=64)
    applied_at = models.DateTimeField(auto_now_add=True)


class ReminderDelivery(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    day = models.DateField()
    status = models.CharField(max_length=16, default="pending")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "day"], name="one_daily_reminder")]


class JobState(models.Model):
    name = models.CharField(max_length=80, primary_key=True)
    lease_until = models.DateTimeField(null=True)
    started_at = models.DateTimeField(null=True)
    succeeded_at = models.DateTimeField(null=True)
    failed_at = models.DateTimeField(null=True)
