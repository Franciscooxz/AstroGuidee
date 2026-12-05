"""Vistas: review_exam."""

from ..security import rate_limit, validated_answers
from .common import *  # noqa: F401,F403


@login_required(login_url=LOGIN_URL)
def exam(request, slug):
    """Examen final de una unidad: todas sus preguntas, disponible al completarla."""
    unit = get_object_or_404(Category, slug=slug, is_active=True, status="published")
    complete, lessons = _unit_complete(request.user, unit)
    if not complete:
        return redirect("astro:ruta")
    questions = list(
        Question.objects.filter(lesson__in=lessons, is_active=True).prefetch_related("options")
    )
    if not questions:
        return redirect("astro:certificate", slug=unit.slug)
    return render(
        request,
        "astro/app/exam.html",
        {
            "unit": unit,
            "questions": questions,
            "needed": math.ceil(EXAM_PASS * len(questions)),
            "active_nav": "ruta",
        },
    )


@login_required(login_url=LOGIN_URL)
@require_POST
@rate_limit("quiz", limit=30, window=60)
@validated_answers
def finish_exam(request, slug):
    unit = get_object_or_404(Category, slug=slug, is_active=True, status="published")
    complete, lessons = _unit_complete(request.user, unit)
    if not complete:
        return JsonResponse({"error": "locked"}, status=403)

    answers = request.answers

    questions = list(
        Question.objects.filter(lesson__in=lessons, is_active=True).prefetch_related("options")
    )
    if not set(answers).issubset({str(q.pk) for q in questions}):
        return JsonResponse({"error": "Las respuestas no pertenecen a este examen."}, status=400)
    total = len(questions)
    correct = 0
    for q in questions:
        val = answers.get(str(q.id), "")
        ok = services.grade_question(q, val)
        if ok:
            correct += 1
        _record_answer(request.user, q, ok)

    pct = round(correct / total * 100) if total else 0
    passed = total > 0 and correct >= math.ceil(EXAM_PASS * total)
    honors = pct >= EXAM_HONORS

    ex, _ = UnitExam.objects.get_or_create(user=request.user, category=unit)
    ex.attempts += 1
    ex.best_score = max(ex.best_score, pct)
    newly_passed = passed and not ex.passed
    bonus = 0
    if passed:
        ex.passed = True
        if not ex.passed_at:
            ex.passed_at = timezone.now()
    ex.save()

    if newly_passed:
        profile = _get_profile(request.user)
        bonus = EXAM_BONUS
        profile.add_coins(bonus)
        profile.save(update_fields=["coins"])
        Notification.push(
            request.user,
            f"Examen final de {unit.name} superado! +{bonus} Cosmos.",
            icon="trophy",
            url=reverse("astro:certificate", args=[unit.slug]),
        )

    return JsonResponse(
        {
            "correct": correct,
            "total": total,
            "pct": pct,
            "feedback": services.answer_feedback(questions, answers),
            "passed": passed,
            "honors": honors,
            "bonus": bonus,
            "best_score": ex.best_score,
            "cert_url": reverse("astro:certificate", args=[unit.slug]),
        }
    )


def _review_batch(user):
    """Tanda de hoy: vencidas, si no las falladas, si no las más cercanas."""
    due = list(_due_reviews(user)[:REVIEW_BATCH])
    if due:
        return [it.question for it in due], "due"
    weak = _weak_questions(user)
    if weak:
        return weak, "weak"
    soon = list(
        ReviewItem.objects.filter(
            user=user,
            question__is_active=True,
            question__lesson__is_active=True,
            question__lesson__category__is_active=True,
            question__lesson__category__status="published",
        )
        .select_related("question", "question__lesson")
        .prefetch_related("question__options")
        .order_by("due")[:REVIEW_BATCH]
    )
    if soon:
        return [it.question for it in soon], "soon"
    return [], "empty"


@login_required(login_url=LOGIN_URL)
def review(request):
    """Repaso: lo que vence, y si no hay, otra tanda el mismo día."""
    questions, kind = _review_batch(request.user)
    total_due = _due_reviews(request.user).count()
    next_item = (
        ReviewItem.objects.filter(user=request.user, due__gt=timezone.localdate())
        .order_by("due")
        .first()
    )
    total_items = ReviewItem.objects.filter(user=request.user).count()
    weak_available = QuestionStat.objects.filter(
        user=request.user, seen__gt=0, correct__lt=F("seen")
    ).exists()
    return render(
        request,
        "astro/app/review.html",
        {
            "items": questions,
            "questions": questions,
            "review_note": {
                "weak": "Otra vuelta por lo que fallaste.",
                "soon": "Nada vence hoy. Practicamos lo que viene antes.",
            }.get(kind, ""),
            "total_due": total_due,
            "next_due": next_item.due if next_item else None,
            "total_items": total_items,
            "weak_available": weak_available,
            "active_nav": "review",
        },
    )


@login_required(login_url=LOGIN_URL)
def review_weak(request):
    """Practica dirigida: prioriza las preguntas donde mas fallas."""
    questions = _weak_questions(request.user)
    return render(
        request,
        "astro/app/review.html",
        {
            "items": questions,
            "questions": questions,
            "weak": True,
            "active_nav": "review",
        },
    )


@login_required(login_url=LOGIN_URL)
@require_POST
@rate_limit("quiz", limit=30, window=60)
@validated_answers
def finish_review(request):
    """Corrige una sesion de repaso: reprograma (SM-2) y acumula estadisticas.

    Califica las preguntas realmente enviadas, asi sirve tanto al repaso por
    vencimiento como al modo 'practicar temas flojos'.
    """
    answers = request.answers

    if len(answers) > REVIEW_BATCH:
        return JsonResponse({"error": "Demasiadas preguntas en el repaso."}, status=400)
    studied = ReviewItem.objects.filter(user=request.user).values("question_id")
    seen = QuestionStat.objects.filter(user=request.user, seen__gt=0).values("question_id")
    questions = list(
        Question.objects.filter(
            Q(pk__in=studied) | Q(pk__in=seen),
            pk__in=answers.keys(),
            is_active=True,
            lesson__is_active=True,
            lesson__category__is_active=True,
            lesson__category__status="published",
        ).prefetch_related("options")
    )
    status, _ = _lesson_status(request.user)
    if len(questions) != len(answers) or any(
        status.get(q.lesson_id) not in {"current", "completed"} for q in questions
    ):
        return JsonResponse({"error": "Este repaso contiene preguntas no disponibles."}, status=403)
    correct = 0
    total = 0
    for q in questions:
        val = answers.get(str(q.id), "")
        ok = services.grade_question(q, val)
        item, _ = ReviewItem.objects.get_or_create(user=request.user, question=q)
        item.schedule(ok)
        item.save()
        _record_answer(request.user, q, ok)
        total += 1
        if ok:
            correct += 1

    xp_earned = correct * XP_PER_REVIEW
    profile = _get_profile(request.user)
    if xp_earned:
        profile.add_xp(xp_earned)
        profile.add_weekly_xp(xp_earned)
    if total:
        profile.register_activity()
        _check_streak_chest(profile)
    profile.save()

    return JsonResponse(
        {
            "correct": correct,
            "total": total,
            "xp_earned": xp_earned,
            "feedback": services.answer_feedback(questions, answers),
            "total_xp": profile.xp,
            "streak": profile.streak,
        }
    )
