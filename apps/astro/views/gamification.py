"""Vistas: gamification."""

from .. import economy
from .common import *  # noqa: F401,F403


@login_required(login_url=LOGIN_URL)
def missions(request):
    items, _ = _build_missions(request.user)
    return render(
        request,
        "astro/app/missions.html",
        {
            "missions": items,
            "active_nav": "missions",
        },
    )


@login_required(login_url=LOGIN_URL)
@require_POST
def open_chest(request):
    messages.info(request, economy.open_chest(request.user))
    return redirect("astro:ruta")


@login_required(login_url=LOGIN_URL)
@require_POST
def claim_mission(request, key):
    try:
        messages.info(request, economy.claim_mission(request.user, key))
    except economy.OperationError as exc:
        messages.error(request, str(exc))
    return redirect("astro:missions")


@login_required(login_url=LOGIN_URL)
def league(request):
    wk = timezone.localdate().strftime("%G-%V")
    profile = _get_profile(request.user)
    div = get_division(profile.division)

    # Cohorte = todos los de tu division, ordenados por XP de esta semana
    cohort = list(Profile.objects.filter(division=profile.division).select_related("user"))
    for p in cohort:
        p.eff = _weekly_of(p, wk)
    cohort.sort(key=lambda p: (-p.eff, p.user.username.casefold(), p.user_id))

    total = len(cohort)
    promote_n = 0 if div["is_top"] else LEAGUE_PROMOTE
    relegate_n = 0 if div["is_bottom"] else LEAGUE_RELEGATE
    # Solo tiene sentido zona de descenso si la cohorte es mayor que las dos zonas
    relegate_cut = (total - relegate_n) if total > promote_n + relegate_n else total

    rows, my_rank = [], None
    for i, p in enumerate(cohort, start=1):
        zone = "up" if i <= promote_n and p.eff > 0 else ("down" if i > relegate_cut else "")
        if p.user_id == request.user.id:
            my_rank = i
        if i <= LEAGUE_SHOW or p.user_id == request.user.id:
            rows.append(
                {
                    "pos": i,
                    "p": p,
                    "eff": p.eff,
                    "zone": zone,
                    "me": p.user_id == request.user.id,
                    "rank": get_rank(p.xp),
                }
            )

    relegate_start = relegate_cut + 1 if relegate_n and total > promote_n + relegate_n else None
    days_left = (7 - timezone.localdate().weekday()) % 7 or 7
    ladder = []
    for i in range(len(DIVISIONS)):
        if i > profile.division + 1:
            break
        item = get_division(i)
        if i < profile.division:
            item["state"] = "past"
        elif i == profile.division:
            item["state"] = "current"
        else:
            item["state"] = "locked"
        ladder.append(item)
    return render(
        request,
        "astro/app/league.html",
        {
            "division": div,
            "ladder": ladder,
            "days_left": days_left,
            "rows": rows,
            "my_rank": my_rank,
            "my_weekly": _weekly_of(profile, wk),
            "total": total,
            "promote_n": promote_n,
            "relegate_n": relegate_n,
            "relegate_start": relegate_start,
            "active_nav": "league",
        },
    )


@login_required(login_url=LOGIN_URL)
def store(request):
    profile = economy.refresh_hearts(request.user)
    items = list(ShopItem.objects.filter(is_active=True))
    economy.prepare_checkouts(request.user, items)
    for item in items:
        item.shortfall = max(0, item.price - profile.coins)
    owned = set(Purchase.objects.filter(user=request.user).values_list("item__key", flat=True))
    return render(
        request,
        "astro/app/store.html",
        {
            "powerups": [i for i in items if i.effect != "frame"],
            "frames": [i for i in items if i.effect == "frame"],
            "owned": owned,
            "profile": profile,
            "hearts_max": HEARTS_MAX,
            "active_nav": "store",
        },
    )


@login_required(login_url=LOGIN_URL)
@require_POST
def buy_item(request, key):
    try:
        result = economy.buy(request.user, key, request.POST.get("checkout_id"))
        messages.success(request, result["message"])
    except economy.OperationError as exc:
        messages.error(request, str(exc))
    return redirect("astro:store")


@login_required(login_url=LOGIN_URL)
@require_POST
def equip_frame(request, key):
    try:
        economy.equip(request.user, key)
        messages.success(request, "Marco actualizado.")
    except economy.OperationError as exc:
        messages.error(request, str(exc))
    return redirect("astro:store")
