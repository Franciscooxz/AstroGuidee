"""Coordina evaluación, borradores y premios en una única transacción."""

import hashlib
import json
import secrets
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID

from django.core.files.storage import default_storage
from django.db import transaction
from django.http import Http404
from django.urls import reverse
from django.utils import timezone

from . import domain as d
from . import evaluation
from .economy import OperationError, locked_profile, opening_balance, record_balance
from .models import Attempt, Category, Duel, Lesson, Question, QuestionStat, ReviewItem


def owner_key(request):
    if request.user.is_authenticated:
        return f"user:{request.user.pk}"
    token = request.session.get("attempt_owner")
    if not token:
        token = secrets.token_hex(24)
        request.session["attempt_owner"] = token
    return "guest:" + token


def question_snapshot(questions):
    return [
        {
            "id": q.pk,
            "text": q.text,
            "qtype": q.qtype,
            "explanation": q.explanation,
            "lesson_id": q.lesson_id,
            "lesson_title": q.lesson.title,
            "difficulty": q.lesson.category.difficulty,
            "image_name": q.image.name if q.image else "",
            "options": [
                {"id": o.pk, "text": o.text, "is_correct": o.is_correct} for o in q.options.all()
            ],
        }
        for q in questions
    ]


def fingerprint(snapshot):
    return hashlib.sha256(
        json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def load_questions(ids):
    found = (
        Question.objects.filter(
            pk__in=ids,
            is_active=True,
            lesson__is_active=True,
            lesson__category__is_active=True,
            lesson__category__status="published",
        )
        .select_related("lesson__category")
        .prefetch_related("options")
        .in_bulk()
    )
    return [found[pk] for pk in ids if pk in found]


def content_matches(attempt, questions):
    if fingerprint(question_snapshot(questions)) != attempt.content_version:
        return False
    if attempt.kind in {"quiz", "exam"}:
        scope = (
            {"lesson_id": attempt.target_id}
            if attempt.kind == "quiz"
            else {"lesson__category_id": attempt.target_id, "lesson__is_active": True}
        )
        assigned = set(
            Question.objects.filter(is_active=True, **scope).values_list("pk", flat=True)
        )
        return assigned == {q["id"] for q in attempt.snapshot}
    return True


def snapshot_image_url(question):
    # Los intentos anteriores a fase 4 almacenaban la URL local en "image".
    if "image_name" in question:
        return default_storage.url(question["image_name"]) if question["image_name"] else ""
    return question.get("image", "")


def display_questions(attempt):
    return [
        SimpleNamespace(
            id=q["id"],
            pk=q["id"],
            text=q["text"],
            qtype=q["qtype"],
            lesson=SimpleNamespace(title=q["lesson_title"]),
            image=(
                SimpleNamespace(url=snapshot_image_url(q))
                if q.get("image_name") or q.get("image")
                else None
            ),
            options=SimpleNamespace(all=[SimpleNamespace(**option) for option in q["options"]]),
        )
        for q in attempt.snapshot
    ]


@transaction.atomic
def start(request, kind, target_id, questions):
    owner = owner_key(request)
    if request.user.is_authenticated:
        locked_profile(request.user)
    # Un enlace con el ID permite recuperar también un resultado cuyo HTTP se perdió.
    requested = request.GET.get("attempt")
    if requested:
        try:
            attempt = Attempt.objects.filter(
                pk=UUID(requested), owner_key=owner, kind=kind, target_id=target_id
            ).first()
        except ValueError:
            raise Http404 from None
        if not attempt:
            raise Http404
        if attempt.status == "complete":
            return context(attempt)
    attempt = (
        Attempt.objects.select_for_update()
        .filter(owner_key=owner, kind=kind, target_id=target_id, status="open")
        .first()
    )
    if attempt:
        current = load_questions([q["id"] for q in attempt.snapshot])
        if attempt.expires_at <= timezone.now() or not content_matches(attempt, current):
            attempt.status = "expired"
            attempt.save(update_fields=["status"])
            attempt = None
    if not attempt:
        questions = load_questions([q.pk for q in questions])
        if not questions:
            return {"questions": [], "attempt": None, "draft_answers": {}, "saved_result": {}}
        snapshot = question_snapshot(questions)
        attempt, _ = Attempt.objects.get_or_create(
            owner_key=owner,
            kind=kind,
            target_id=target_id,
            status="open",
            defaults={
                "user": request.user if request.user.is_authenticated else None,
                "snapshot": snapshot,
                "content_version": fingerprint(snapshot),
                "expires_at": timezone.now() + timedelta(hours=2),
            },
        )
    return context(attempt)


def context(attempt):
    return {
        "attempt": attempt,
        "questions": display_questions(attempt),
        "draft_answers": attempt.answers,
        "saved_result": attempt.result if attempt.status == "complete" else {},
    }


def resolve_target(user, kind, target_id):
    if kind == "review":
        if not user.is_authenticated:
            raise OperationError("Inicia sesión.", 401)
        return None
    if kind == "quiz":
        lesson = Lesson.objects.filter(
            pk=target_id, is_active=True, category__is_active=True, category__status="published"
        ).first()
        first = d._first_lesson()
        if not user.is_authenticated:
            if not lesson or not first or lesson.pk != first.pk:
                raise OperationError("Inicia sesión.", 401)
        elif not lesson or d._lesson_status(user)[0].get(lesson.pk) not in {"current", "completed"}:
            raise OperationError("Lección bloqueada.", 403)
        return lesson
    if kind == "exam":
        unit = Category.objects.filter(pk=target_id, is_active=True, status="published").first()
        if not user.is_authenticated or not unit or not d._unit_complete(user, unit)[0]:
            raise OperationError("Examen bloqueado.", 403)
        return unit
    duel = Duel.objects.select_for_update().filter(pk=target_id).first()
    if not duel or not user.is_authenticated or not d._duel_role(duel, user):
        raise OperationError("Duelo no disponible.", 403)
    return duel


def bound_attempt(request, token, kind=None, target_id=None):
    try:
        token = UUID(str(token))
    except ValueError:
        raise OperationError("Abre la evaluación antes de enviar respuestas.", 400) from None
    attempt = (
        Attempt.objects.select_for_update().filter(pk=token, owner_key=owner_key(request)).first()
    )
    if not attempt:
        raise OperationError("Intento no disponible.", 404)
    if kind and (
        attempt.kind != kind or (target_id is not None and attempt.target_id != target_id)
    ):
        raise OperationError("El intento no pertenece a esta evaluación.", 403)
    return attempt


def validate_open(attempt, user, answers):
    if attempt.status != "open" or attempt.expires_at <= timezone.now():
        raise OperationError("Este intento caducó. Vuelve a abrir la evaluación.", 410)
    ids = [q["id"] for q in attempt.snapshot]
    if not set(answers).issubset({str(pk) for pk in ids}):
        raise OperationError("Hay preguntas que no pertenecen a este intento.", 400)
    questions = load_questions(ids)
    if not content_matches(attempt, questions):
        raise OperationError("El contenido cambió. Vuelve a abrir la evaluación.")
    if attempt.kind == "review":
        studied = set(
            ReviewItem.objects.filter(user=user, question_id__in=ids).values_list(
                "question_id", flat=True
            )
        )
        studied.update(
            QuestionStat.objects.filter(user=user, question_id__in=ids, seen__gt=0).values_list(
                "question_id", flat=True
            )
        )
        status, _ = d._lesson_status(user)
        if any(
            q.pk not in studied or status.get(q.lesson_id) not in {"current", "completed"}
            for q in questions
        ):
            raise OperationError("Preguntas no disponibles para este repaso.", 403)
    return questions


@transaction.atomic
def save_draft(request, token):
    if request.user.is_authenticated:
        locked_profile(request.user)
    attempt = bound_attempt(request, token)
    if attempt.status == "complete":
        return {"complete": True, "result": attempt.result}
    resolve_target(request.user, attempt.kind, attempt.target_id)
    validate_open(attempt, request.user, request.answers)
    # Las respuestas ya guardadas son inmutables: otra pestaña no puede borrarlas.
    if any(
        key in attempt.answers and attempt.answers[key] != value
        for key, value in request.answers.items()
    ):
        raise OperationError("Una respuesta ya fue guardada. Recarga para recuperar el intento.")
    attempt.answers.update(request.answers)
    attempt.save(update_fields=["answers"])
    return {"saved": True}


@transaction.atomic
def finish(request, kind, target_id):
    profile = locked_profile(request.user) if request.user.is_authenticated else None
    # Permisos se comprueban incluso si falta el ID, sin entregar soluciones.
    target = resolve_target(request.user, kind, target_id)
    attempt = bound_attempt(request, request.json_payload.get("attempt_id"), kind, target_id)
    answers = request.answers
    if attempt.status == "complete":
        if attempt.answers != answers:
            raise OperationError("Este intento ya se envió con otras respuestas.")
        return attempt.result
    questions = validate_open(attempt, request.user, answers)
    if set(answers) != {str(q.pk) for q in questions}:
        raise OperationError("Responde todas las preguntas antes de finalizar.", 400)
    if any(key in answers and answers[key] != value for key, value in attempt.answers.items()):
        raise OperationError("No puedes cambiar una respuesta guardada.")
    if profile:
        opening_balance(profile)
        before = (profile.xp, profile.coins)
    if kind == "quiz":
        if profile:
            d._refill_hearts(profile)
            if not d._is_first_unit(target) and profile.hearts < 1:
                raise OperationError("No tienes vidas. Espera a que se recarguen.", 403)
            result = evaluation.commit_quiz(request.user, target, answers, questions, profile)
        else:
            result = evaluation._grade_lesson(target, answers, questions)
            result.pop("questions")
            result.update(
                {
                    "saved": False,
                    "signup_url": reverse("astro:register"),
                    "xp_earned": 0,
                    "coins_earned": 0,
                    "daily_bonus": 0,
                    "hearts_lost": 0,
                    "hearts": 0,
                    "hearts_max": d.HEARTS_MAX,
                    "doubled": False,
                    "streak": 0,
                    "total_xp": 0,
                    "total_coins": 0,
                    "newly_achievements": [],
                }
            )
            request.session["guest_attempt"] = str(attempt.pk)
    elif kind == "review":
        result = evaluation.commit_review(request.user, answers, questions, profile)
    elif kind == "exam":
        result = evaluation.commit_exam(request.user, target, answers, questions, profile)
    else:
        result = evaluation.commit_duel(request.user, target, answers, questions, profile)
    if profile:
        record_balance(profile, before, f"attempt:{attempt.pk}", kind)
    attempt.answers = answers
    attempt.result = result
    attempt.status = "complete"
    attempt.completed_at = timezone.now()
    attempt.save(update_fields=["answers", "result", "status", "completed_at"])
    return result


@transaction.atomic
def claim_guest(request):
    token = request.session.get("guest_attempt")
    owner = "guest:" + request.session.get("attempt_owner", "")
    if not token or not request.user.is_authenticated:
        return
    profile = locked_profile(request.user)
    attempt = (
        Attempt.objects.select_for_update()
        .filter(
            pk=token,
            owner_key=owner,
            kind="quiz",
            status="complete",
            user__isnull=True,
            claimed_at__isnull=True,
        )
        .first()
    )
    if not attempt:
        return
    lesson = resolve_target(request.user, "quiz", attempt.target_id)
    questions = load_questions([q["id"] for q in attempt.snapshot])
    if not content_matches(attempt, questions):
        return
    opening_balance(profile)
    before = (profile.xp, profile.coins)
    attempt.result = evaluation.commit_quiz(
        request.user, lesson, attempt.answers, questions, profile
    )
    record_balance(profile, before, f"attempt:{attempt.pk}", "guest_quiz")
    attempt.user = request.user
    attempt.owner_key = f"user:{request.user.pk}"
    attempt.claimed_at = timezone.now()
    attempt.save(update_fields=["user", "owner_key", "claimed_at", "result"])
    request.session.pop("guest_attempt", None)
