"""Casos de uso de evaluación; el coordinador de intentos bloquea el perfil."""

from django.db import transaction

from .domain import (
    COINS_PER_LESSON,
    COINS_PERFECT_BONUS,
    DAILY_BONUS,
    EXAM_BONUS,
    EXAM_HONORS,
    EXAM_PASS,
    HEARTS_MAX,
    XP_PER_CORRECT,
    XP_PER_REVIEW,
    XP_PERFECT_BONUS,
    LessonProgress,
    Notification,
    ReviewItem,
    UnitExam,
    _award_achievements,
    _check_streak_chest,
    _duel_role,
    _is_first_unit,
    _lesson_status,
    _lessons_done_today,
    _needed_correct,
    _norm_text,
    _record_answer,
    _refill_hearts,
    _seed_reviews,
    math,
    reverse,
    services,
    timezone,
)
from .economy import OperationError, locked_profile
from .models import ReviewDay


def save_progress(profile):
    # No sobrescribir preferencias que otra pestaña pudo guardar durante el quiz.
    profile.save(
        update_fields=[
            "xp",
            "coins",
            "hearts",
            "hearts_updated",
            "streak",
            "best_streak",
            "last_active",
            "streak_freezes",
            "double_xp_pending",
            "perfect_quizzes",
            "weekly_xp",
            "week_key",
            "week_perfect",
            "streak_reward_max",
            "pending_chest",
            "daily_claimed",
        ]
    )


def _grade_lesson(lesson_obj, answers, questions):
    total = len(questions)
    correct = 0
    for q in questions:
        val = answers.get(str(q.id), "")
        if q.qtype == "text":
            typed = _norm_text(str(val))
            accepted = [_norm_text(o.text) for o in q.options.all() if o.is_correct]
            ok = bool(typed) and typed in accepted
        else:
            chosen = str(val)
            ok = any(o.is_correct and str(o.id) == chosen for o in q.options.all())
        if ok:
            correct += 1
    difficulty = lesson_obj.category.difficulty
    needed = _needed_correct(total, difficulty)
    return {
        "correct": correct,
        "total": total,
        "needed": needed,
        "passed": total > 0 and correct >= needed,
        "perfect": total > 0 and correct == total,
        "questions": questions,
        "feedback": services.answer_feedback(questions, answers),
    }


def commit_quiz(user, lesson_obj, answers, questions, profile):
    graded = _grade_lesson(lesson_obj, answers, questions)
    questions = graded.pop("questions")
    correct = graded["correct"]
    total = graded["total"]
    passed = graded["passed"]
    perfect = graded["perfect"]
    for q in questions:
        val = answers.get(str(q.id), "")
        if q.qtype == "text":
            typed = _norm_text(str(val))
            accepted = [_norm_text(o.text) for o in q.options.all() if o.is_correct]
            ok = bool(typed) and typed in accepted
        else:
            ok = any(o.is_correct and str(o.id) == str(val) for o in q.options.all())
        _record_answer(user, q, ok)

    already_completed = LessonProgress.objects.filter(
        user=user, lesson=lesson_obj, completed=True
    ).exists()

    _refill_hearts(profile)
    hearts_lost = 0
    if not _is_first_unit(lesson_obj):
        hearts_lost = min(total - correct, profile.hearts)
        profile.hearts -= hearts_lost

    xp_earned = 0
    coins_earned = 0
    doubled = False
    newly = []
    level_before = profile.xp // 100 + 1
    if passed:
        if perfect and not already_completed:
            profile.perfect_quizzes += 1
            profile.add_week_perfect()
        if not already_completed:
            xp_earned = correct * XP_PER_CORRECT + (XP_PERFECT_BONUS if perfect else 0)
            if profile.double_xp_pending:
                xp_earned *= 2
                profile.double_xp_pending = False
                doubled = True
            profile.add_xp(xp_earned)
            profile.add_weekly_xp(xp_earned)
            coins_earned = COINS_PER_LESSON + (COINS_PERFECT_BONUS if perfect else 0)
            profile.add_coins(coins_earned)
        profile.register_activity()
        _check_streak_chest(profile)
        save_progress(profile)

        prog, _ = LessonProgress.objects.get_or_create(user=user, lesson=lesson_obj)
        if not prog.completed:
            prog.completed = True
            prog.completed_at = timezone.now()
            prog.save()
        _seed_reviews(user, lesson_obj)

        level_after = profile.xp // 100 + 1
        if level_after > level_before:
            Notification.push(
                user,
                f"¡Subiste al nivel {level_after}! Sigue así.",
                icon="star",
                url=reverse("astro:profile"),
            )

        newly = _award_achievements(user)

    # Meta diaria: si cumpliste la meta de hoy y no la habias cobrado, bono de Cosmos
    daily_bonus = 0
    today = timezone.localdate()
    done_today = _lessons_done_today(user)
    if passed and done_today >= profile.daily_goal and profile.daily_claimed != today:
        profile.daily_claimed = today
        profile.add_coins(DAILY_BONUS)
        daily_bonus = DAILY_BONUS
        Notification.push(
            user,
            f"Meta diaria cumplida! +{DAILY_BONUS} Cosmos.",
            icon="coin",
            url=reverse("astro:store"),
        )

    save_progress(profile)  # persiste vidas, meta diaria y demas

    return {
        "feedback": graded["feedback"],
        "correct": correct,
        "total": total,
        "needed": graded["needed"],
        "passed": passed,
        "perfect": perfect,
        "xp_earned": xp_earned,
        "doubled": doubled,
        "coins_earned": coins_earned,
        "daily_bonus": daily_bonus,
        "hearts": profile.hearts,
        "hearts_lost": hearts_lost,
        "hearts_max": HEARTS_MAX,
        "total_xp": profile.xp,
        "total_coins": profile.coins,
        "streak": profile.streak,
        "newly_achievements": [{"name": a.name, "icon": a.icon} for a in newly],
    }


def commit_exam(user, unit, answers, questions, profile):
    total = len(questions)
    correct = sum(services.grade_question(q, answers.get(str(q.pk), "")) for q in questions)
    for q in questions:
        _record_answer(user, q, services.grade_question(q, answers.get(str(q.pk), "")))
    pct = round(correct / total * 100) if total else 0
    passed = total > 0 and correct >= math.ceil(EXAM_PASS * total)
    honors = total > 0 and correct * 100 >= EXAM_HONORS * total
    exam, _ = UnitExam.objects.get_or_create(user=user, category=unit)
    newly = passed and not exam.passed
    exam.attempts += 1
    exam.best_score = max(exam.best_score, pct)
    if passed:
        exam.passed = True
        exam.passed_at = exam.passed_at or timezone.now()
    exam.save()
    bonus = EXAM_BONUS if newly else 0
    if bonus:
        profile.add_coins(bonus)
        profile.save(update_fields=["coins"])
        Notification.push(
            user,
            f"Examen final de {unit.name} superado! +{bonus} Cosmos.",
            icon="trophy",
            url=reverse("astro:certificate", args=[unit.slug]),
        )
    return {
        "correct": correct,
        "total": total,
        "pct": pct,
        "passed": passed,
        "honors": honors,
        "bonus": bonus,
        "best_score": exam.best_score,
        "cert_url": reverse("astro:certificate", args=[unit.slug]),
        "feedback": services.answer_feedback(questions, answers),
    }


def commit_review(user, answers, questions, profile):
    correct = rewarded = 0
    for q in questions:
        ok = services.grade_question(q, answers.get(str(q.pk), ""))
        day, created = ReviewDay.objects.get_or_create(
            user=user, question=q, day=timezone.localdate()
        )
        item, _ = ReviewItem.objects.get_or_create(user=user, question=q)
        if created:
            item.schedule(ok)
            item.save()
        if ok and not day.rewarded:
            day.rewarded = True
            day.save(update_fields=["rewarded"])
            rewarded += 1
        correct += int(ok)
        _record_answer(user, q, ok)
    xp = rewarded * XP_PER_REVIEW
    if xp:
        profile.add_xp(xp)
        profile.add_weekly_xp(xp)
    if questions:
        profile.register_activity()
        _check_streak_chest(profile)
    save_progress(profile)
    return {
        "correct": correct,
        "total": len(questions),
        "xp_earned": xp,
        "total_xp": profile.xp,
        "streak": profile.streak,
        "feedback": services.answer_feedback(questions, answers),
    }


def commit_duel(user, duel, answers, questions, profile):
    role = _duel_role(duel, user)
    if getattr(duel, role + "_done"):
        raise OperationError("Ya terminaste este duelo.")
    correct = 0
    for q in questions:
        ok = services.grade_question(q, answers.get(str(q.pk), ""))
        correct += int(ok)
        _record_answer(user, q, ok)
    setattr(duel, role + "_score", correct)
    setattr(duel, role + "_done", True)
    both = duel.challenger_done and duel.opponent_done
    if both:
        duel.status = "complete"
        duel.completed_at = timezone.now()
    duel.save()
    result = {
        "my_score": correct,
        "total": len(questions),
        "both_done": both,
        "feedback": services.answer_feedback(questions, answers),
    }
    if both:
        winner = duel.winner_id
        result["outcome"] = "tie" if winner is None else ("win" if winner == user.pk else "lose")
        result["rival_score"] = (
            duel.opponent_score if role == "challenger" else duel.challenger_score
        )
        for player, rival in [(duel.challenger, duel.opponent), (duel.opponent, duel.challenger)]:
            verb = (
                "Empataste"
                if winner is None
                else ("Ganaste" if winner == player.pk else "Perdiste")
            )
            Notification.push(
                player,
                f"{verb} el duelo con {rival.username}.",
                icon="flame",
                url=reverse("astro:duels"),
            )
    return result


@transaction.atomic
def complete_reading(user, lesson):
    profile = locked_profile(user)
    status, _ = _lesson_status(user)
    if status.get(lesson.pk) not in {"current", "completed"} or lesson.has_quiz:
        raise OperationError("Debes desbloquear la lección y aprobar su quiz si lo tiene.", 403)
    progress, _ = LessonProgress.objects.get_or_create(user=user, lesson=lesson)
    if not progress.completed:
        progress.completed = True
        progress.completed_at = timezone.now()
        progress.save()
        profile.register_activity()
        _check_streak_chest(profile)
        save_progress(profile)
        _seed_reviews(user, lesson)
        _award_achievements(user)
