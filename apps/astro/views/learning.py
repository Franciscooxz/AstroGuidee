"""Vistas: learning."""

from .. import attempts, economy, evaluation
from ..models import CardProgress
from ..security import rate_limit, validated_answers
from .common import *  # noqa: F401,F403
from .operations import finish_response

# ---------- App (requiere sesion) ----------


@login_required(login_url=LOGIN_URL)
def ruta(request):
    lessons = _ordered_lessons()
    status, completed = _lesson_status(request.user, lessons)

    # Agrupar por unidad conservando el orden
    units, current_unit = [], None
    current_lesson = None
    for lesson in lessons:
        lesson.status = status[lesson.id]
        if lesson.status == "current" and current_lesson is None:
            current_lesson = lesson
        if current_unit is None or current_unit["unit"].id != lesson.category_id:
            current_unit = {"unit": lesson.category, "lessons": [], "done": 0, "total": 0}
            units.append(current_unit)
        current_unit["lessons"].append(lesson)
        current_unit["total"] += 1
        if lesson.status == "completed":
            current_unit["done"] += 1

    started_ids = set(
        LessonProgress.objects.filter(user=request.user, completed=False).values_list(
            "lesson_id", flat=True
        )
    )
    started_ids.update(
        CardProgress.objects.filter(
            user=request.user, known=True, card__lesson_id__isnull=False
        ).values_list("card__lesson_id", flat=True)
    )
    for i, u in enumerate(units, start=1):
        u["index"] = i
        u["complete"] = u["total"] > 0 and u["done"] == u["total"]
        u["pct"] = round(100 * u["done"] / u["total"]) if u["total"] else 0
        for n, lesson in enumerate(u["lessons"], start=1):
            lesson.n = n
            lesson.side = "left" if n % 2 else "right"
            lesson.started = lesson.id in started_ids

    current_index = next(
        (i for i, u in enumerate(units) if any(l.status == "current" for l in u["lessons"])),
        None,
    )
    if current_index is None and units:
        current_index = len(units) - 1 if all(u["complete"] for u in units) else 0
    for i, u in enumerate(units):
        if current_index is None:
            u["fold"] = "locked"
        elif i < current_index:
            u["fold"] = "done"
        elif i == current_index:
            u["fold"] = "current"
        elif i == current_index + 1:
            u["fold"] = "next"
        else:
            u["fold"] = "locked"
    featured = units[current_index] if current_index is not None else None
    earlier = [u for u in units if u["fold"] == "done"]
    upcoming = [u for u in units if u["fold"] in ("next", "locked")]

    total = len(lessons)
    done = len(completed)
    profile = economy.refresh_hearts(request.user)
    daily_done = _lessons_done_today(request.user)
    reviews_due = _due_reviews(request.user).count()
    mission_items, _ = _build_missions(request.user)
    missions_claimable = sum(1 for m in mission_items if m["claimable"])
    return render(
        request,
        "astro/app/ruta.html",
        {
            "units": units,
            "featured": featured,
            "earlier": earlier,
            "upcoming": upcoming,
            "current_lesson": current_lesson,
            "reviews_due": reviews_due,
            "can_practice": bool(
                reviews_due
                or ReviewItem.objects.filter(user=request.user).exists()
                or QuestionStat.objects.filter(
                    user=request.user, seen__gt=0, correct__lt=F("seen")
                ).exists()
            ),
            "missions_claimable": missions_claimable,
            "pending_chest": profile.pending_chest,
            "chest_reward": dict(STREAK_REWARDS).get(profile.pending_chest, 0),
            "all_done": total > 0 and done == total,
            "total": total,
            "done": done,
            "pct": round(done / total * 100) if total else 0,
            "xp": profile.xp,
            "streak": profile.streak,
            "coins": profile.coins,
            "hearts": profile.hearts,
            "hearts_max": HEARTS_MAX,
            "next_heart": _next_heart_minutes(profile),
            "daily_done": min(daily_done, profile.daily_goal),
            "daily_goal": profile.daily_goal,
            "daily_met": daily_done >= profile.daily_goal,
            "active_nav": "ruta",
            "draft_units": Category.objects.filter(status="draft")
            .select_related("stage")
            .order_by("order"),
        },
    )


@login_required(login_url=LOGIN_URL)
def onboarding(request):
    profile = _get_profile(request.user)
    if request.method == "POST":
        profile.onboarded = True
        profile.save(update_fields=["onboarded"])
        return redirect("astro:ruta")
    if profile.onboarded:
        return redirect("astro:ruta")
    return render(request, "astro/app/onboarding.html", {})


def _can_open_lesson(request, lesson_obj):
    """La primera lección se puede ver sin cuenta. El resto pide sesión y desbloqueo."""
    if (
        not lesson_obj.is_active
        or not lesson_obj.category.is_active
        or lesson_obj.category.status != "published"
    ):
        return False
    first = _first_lesson()
    if not request.user.is_authenticated:
        return bool(first and lesson_obj.id == first.id)
    status, _ = _lesson_status(request.user)
    return status.get(lesson_obj.id) in {"current", "completed"}


def lesson(request, slug):
    lesson_obj = get_object_or_404(Lesson, slug=slug, is_active=True)
    if not _can_open_lesson(request, lesson_obj):
        if not request.user.is_authenticated:
            return redirect("astro:register")
        return redirect("astro:ruta")

    cards = lesson_obj.cards.filter(is_active=True)
    is_completed = False
    if request.user.is_authenticated:
        status, _ = _lesson_status(request.user)
        is_completed = status.get(lesson_obj.id) == "completed"
    return render(
        request,
        "astro/app/lesson.html",
        {
            "lesson": lesson_obj,
            "cards": cards,
            "is_completed": is_completed,
            "has_quiz": lesson_obj.has_quiz,
        },
    )


@rate_limit("start_attempt", limit=60, window=600)
def quiz(request, slug):
    lesson_obj = get_object_or_404(Lesson, slug=slug, is_active=True)
    if not _can_open_lesson(request, lesson_obj):
        if not request.user.is_authenticated:
            return redirect("astro:register")
        return redirect("astro:ruta")

    questions = list(lesson_obj.questions.filter(is_active=True).prefetch_related("options"))
    if not questions:
        return redirect("astro:lesson", slug=lesson_obj.slug)

    attempt_context = attempts.start(request, "quiz", lesson_obj.pk, questions)
    free_hearts = _is_first_unit(lesson_obj) or not request.user.is_authenticated
    hearts = 0
    if request.user.is_authenticated and not free_hearts:
        profile = economy.refresh_hearts(request.user)
        if profile.hearts < 1 and not attempt_context["saved_result"]:
            return render(
                request,
                "astro/app/no_hearts.html",
                {
                    "lesson": lesson_obj,
                    "next_heart": _next_heart_minutes(profile),
                    "coins": profile.coins,
                },
            )
        hearts = profile.hearts

    difficulty = lesson_obj.category.difficulty
    return render(
        request,
        "astro/app/quiz.html",
        {
            "lesson": lesson_obj,
            **attempt_context,
            "hearts": hearts,
            "hearts_max": HEARTS_MAX,
            "free_hearts": free_hearts,
            "difficulty": difficulty,
            "difficulty_name": lesson_obj.category.difficulty_name,
            "needed": _needed_correct(len(questions), difficulty),
        },
    )


@require_POST
@rate_limit("quiz", limit=30, window=60)
@validated_answers
def finish_quiz(request, slug):
    lesson_obj = get_object_or_404(Lesson, slug=slug, is_active=True)
    return finish_response(request, "quiz", lesson_obj.pk)


def claim_guest_quiz(request):
    try:
        attempts.claim_guest(request)
    except economy.OperationError:
        request.session.pop("guest_attempt", None)


@login_required(login_url=LOGIN_URL)
@require_POST
def complete_lesson(request, slug):
    lesson_obj = get_object_or_404(Lesson, slug=slug, is_active=True)
    try:
        evaluation.complete_reading(request.user, lesson_obj)
    except economy.OperationError as exc:
        return JsonResponse({"error": str(exc)}, status=exc.status)
    return redirect("astro:ruta")
