"""Cierre auditable de semanas terminadas, serializado con las operaciones de XP."""

from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

from .domain import DIVISIONS, LEAGUE_PROMOTE, LEAGUE_RELEGATE, get_division
from .economy import OperationError
from .models import LeagueClosure, LeaguePlacement, Notification, Profile, WeeklyScore


def monday(day=None):
    day = day or timezone.localdate()
    return day - timedelta(days=day.weekday())


def parse_week(key):
    year, week = key.split("-")
    return date.fromisocalendar(int(year), int(week), 1)


@transaction.atomic
def close_week(week):
    current = monday()
    if week >= current or week.weekday() != 0:
        raise OperationError("Solo se pueden cerrar semanas terminadas.")
    # El mismo orden de bloqueo que premios/compras; también serializa dos cierres.
    profiles = list(
        Profile.objects.select_for_update(of=("self",)).select_related("user").order_by("pk")
    )
    closure, _ = LeagueClosure.objects.get_or_create(week_start=week)
    closure = LeagueClosure.objects.select_for_update().get(pk=week)
    if closure.completed_at:
        return False
    if LeagueClosure.objects.filter(week_start__gt=week, completed_at__isnull=False).exists():
        raise OperationError(
            "Hay una semana posterior cerrada. Revisa el historial antes de continuar."
        )
    for profile in profiles:
        if profile.week_key == week.strftime("%G-%V"):
            WeeklyScore.objects.get_or_create(
                user_id=profile.user_id,
                week_start=week,
                defaults={
                    "xp": profile.weekly_xp,
                    "perfect": profile.week_perfect,
                    "division": profile.division,
                },
            )
    # Incluye participantes inactivos ya registrados esa semana, sin premiar XP cero.
    for profile in profiles:
        if profile.user.date_joined.date() < week + timedelta(days=7):
            WeeklyScore.objects.get_or_create(
                user_id=profile.user_id, week_start=week, defaults={"division": profile.division}
            )
    scores = list(WeeklyScore.objects.filter(week_start=week).select_related("user"))
    by_user = {p.user_id: p for p in profiles}
    for division in range(len(DIVISIONS)):
        members = sorted(
            (s for s in scores if s.division == division),
            key=lambda s: (-s.xp, s.user.username.casefold(), s.user_id),
        )
        promote = LEAGUE_PROMOTE if division < len(DIVISIONS) - 1 else 0
        relegate = LEAGUE_RELEGATE if division > 0 else 0
        cut = len(members) - relegate if len(members) > promote + relegate else len(members)
        for rank, score in enumerate(members, 1):
            profile = by_user[score.user_id]
            after = division
            if rank <= promote and score.xp > 0:
                after += 1
            elif rank > cut:
                after -= 1
            LeaguePlacement.objects.create(
                closure=closure,
                user_id=score.user_id,
                rank=rank,
                xp=score.xp,
                division_before=division,
                division_after=after,
            )
            if after != division:
                profile.division = after
                profile.save(update_fields=["division"])
                WeeklyScore.objects.filter(user_id=score.user_id, week_start__gt=week).update(
                    division=after
                )
                info = get_division(after)
                verb = "Ascendiste" if after > division else "Bajaste"
                Notification.push(
                    score.user,
                    f'{verb} a la liga {info["name"]}.',
                    icon=info["icon"],
                    url="/app/ligas/",
                )
    for profile in profiles:
        if profile.week_key == week.strftime("%G-%V"):
            profile.week_key = current.strftime("%G-%V")
            score = WeeklyScore.objects.filter(user_id=profile.user_id, week_start=current).first()
            profile.weekly_xp = score.xp if score else 0
            profile.week_perfect = score.perfect if score else 0
            profile.save(update_fields=["week_key", "weekly_xp", "week_perfect"])
    closure.completed_at = timezone.now()
    closure.save(update_fields=["completed_at"])
    return True


def pending_weeks():
    current = monday()
    weeks = set(
        WeeklyScore.objects.filter(week_start__lt=current).values_list("week_start", flat=True)
    )
    for key in Profile.objects.exclude(week_key="").values_list("week_key", flat=True).distinct():
        try:
            week = parse_week(key)
        except (ValueError, TypeError):
            continue
        if week < current:
            weeks.add(week)
    weeks.add(current - timedelta(days=7))
    weeks.difference_update(
        LeagueClosure.objects.filter(completed_at__isnull=False).values_list(
            "week_start", flat=True
        )
    )
    return sorted(weeks)
