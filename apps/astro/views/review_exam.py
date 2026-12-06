"""Vistas: review_exam."""

from .. import attempts
from ..security import rate_limit, validated_answers
from .common import *  # noqa: F401,F403
from .operations import finish_response


@login_required(login_url=LOGIN_URL)
@rate_limit("start_attempt", limit=60, window=600)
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
            **attempts.start(request, "exam", unit.pk, questions),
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
    return finish_response(request, "exam", unit.pk)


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
@rate_limit("start_attempt", limit=60, window=600)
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
            **attempts.start(request, "review", 0, questions),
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
@rate_limit("start_attempt", limit=60, window=600)
def review_weak(request):
    """Practica dirigida: prioriza las preguntas donde mas fallas."""
    questions = _weak_questions(request.user)
    return render(
        request,
        "astro/app/review.html",
        {
            "items": questions,
            **attempts.start(request, "review", 1, questions),
            "weak": True,
            "active_nav": "review",
        },
    )


@login_required(login_url=LOGIN_URL)
@require_POST
@rate_limit("quiz", limit=30, window=60)
@validated_answers
def finish_review(request):
    return finish_response(request, "review", None)
