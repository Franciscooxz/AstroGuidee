"""Regresiones de persistencia, idempotencia, contabilidad y concurrencia real."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import close_old_connections, connection, connections
from django.db.models import Sum
from django.test import Client, RequestFactory, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import attempts, economy
from .leagues import close_week, monday
from .models import (
    Attempt,
    BalanceEntry,
    Category,
    Checkout,
    Duel,
    LeagueClosure,
    LeaguePlacement,
    Lesson,
    LessonProgress,
    Notification,
    Option,
    Profile,
    Question,
    QuestionStat,
    ReviewItem,
    ShopItem,
    UnitExam,
    WeeklyScore,
)
from .tests import AstroBaseTest


class AttemptTests(AstroBaseTest):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        self.answers = {str(self.q1.pk): self.o_ok.pk, str(self.q2.pk): "sol"}
        self.url = reverse("astro:finish_quiz", args=[self.l1.slug])
        self.page_url = reverse("astro:quiz", args=[self.l1.slug])

    def begin(self, url=None):
        return self.client.get(url or self.page_url).context["attempt"]

    def finish(self, attempt, answers=None, url=None, client=None):
        return (client or self.client).post(
            url or self.url,
            json.dumps(
                {
                    "attempt_id": str(attempt.pk),
                    "answers": self.answers if answers is None else answers,
                }
            ),
            content_type="application/json",
        )

    def test_retry_is_same_result_without_side_effects(self):
        attempt = self.begin()
        first = self.finish(attempt)
        second = self.finish(attempt)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(QuestionStat.objects.get(user=self.user, question=self.q1).seen, 1)
        self.assertEqual(BalanceEntry.objects.filter(user=self.user, reason="quiz").count(), 1)
        self.assertEqual(
            self.client.get(self.page_url, {"attempt": str(attempt.pk)}).context["saved_result"],
            first.json(),
        )
        profile = Profile.objects.get(user=self.user)
        sums = BalanceEntry.objects.filter(user=self.user).aggregate(
            xp=Sum("xp_delta"), coins=Sum("coins_delta")
        )
        self.assertEqual((profile.xp, profile.coins), (sums["xp"], sums["coins"]))

    def test_new_perfect_attempt_does_not_repeat_perfect_or_xp(self):
        self.finish(self.begin())
        second = self.finish(self.begin())
        self.assertEqual(second.json()["xp_earned"], 0)
        self.assertEqual(Profile.objects.get(user=self.user).perfect_quizzes, 1)

    def test_changed_replay_rejected(self):
        attempt = self.begin()
        self.finish(attempt)
        self.assertEqual(
            self.finish(attempt, {**self.answers, str(self.q2.pk): "luna"}).status_code, 409
        )

    def test_draft_resumes_and_cannot_be_overwritten(self):
        attempt = self.begin()
        draft = reverse("astro:save_attempt", args=[attempt.pk])
        payload = {"answers": {str(self.q1.pk): self.o_ok.pk}}
        self.assertEqual(
            self.client.post(
                draft, json.dumps(payload), content_type="application/json"
            ).status_code,
            200,
        )
        page = self.client.get(self.page_url)
        self.assertEqual(page.context["attempt"].pk, attempt.pk)
        self.assertEqual(page.context["draft_answers"], payload["answers"])
        self.assertEqual(
            self.finish(attempt, {**self.answers, str(self.q1.pk): "wrong"}).status_code, 409
        )
        self.assertEqual(self.finish(attempt).status_code, 200)

    def test_owner_and_target_binding(self):
        attempt = self.begin()
        other = User.objects.create_user("outsider")
        client = Client()
        client.force_login(other)
        self.assertEqual(self.finish(attempt, client=client).status_code, 404)
        LessonProgress.objects.create(user=self.user, lesson=self.l1, completed=True)
        self.assertEqual(
            self.finish(attempt, url=reverse("astro:finish_quiz", args=[self.l2.slug])).status_code,
            403,
        )
        self.assertFalse(QuestionStat.objects.exists())

    def test_missing_or_partial_attempt_cannot_award(self):
        self.assertEqual(
            self.client.post(
                self.url, json.dumps({"answers": self.answers}), content_type="application/json"
            ).status_code,
            400,
        )
        self.assertEqual(
            self.finish(self.begin(), {str(self.q1.pk): self.o_ok.pk}).status_code, 400
        )
        self.assertFalse(QuestionStat.objects.exists())

    def test_expiry_and_content_changes_do_not_award(self):
        attempt = self.begin()
        Attempt.objects.filter(pk=attempt.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(self.finish(attempt).status_code, 410)
        replacement = self.begin()
        self.assertNotEqual(attempt.pk, replacement.pk)
        self.o_ok.text = "Edited"
        self.o_ok.save()
        self.assertEqual(self.finish(replacement).status_code, 409)
        self.assertFalse(QuestionStat.objects.exists())

    def test_new_question_invalidates_existing_assignment(self):
        attempt = self.begin()
        question = Question.objects.create(lesson=self.l1, text="New question")
        Option.objects.create(question=question, text="Yes", is_correct=True)
        self.assertEqual(self.finish(attempt).status_code, 409)
        replacement = self.begin()
        self.assertNotEqual(attempt.pk, replacement.pk)
        self.assertEqual(len(replacement.snapshot), 3)

    def test_all_writes_roll_back_if_ledger_fails(self):
        attempt = self.begin()
        with patch("apps.astro.attempts.record_balance", side_effect=RuntimeError("storage")):
            with self.assertRaises(RuntimeError):
                self.finish(attempt)
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, "open")
        self.assertFalse(QuestionStat.objects.exists())
        self.assertFalse(LessonProgress.objects.filter(user=self.user).exists())
        self.assertEqual(Profile.objects.get(user=self.user).xp, 0)
        self.assertEqual(self.finish(attempt).status_code, 200)

    def test_hearts_rechecked_and_completed_result_survives_zero_hearts(self):
        for lesson in (self.l1, self.l2):
            LessonProgress.objects.create(user=self.user, lesson=lesson, completed=True)
        cat = Category.objects.create(name="Paid", slug="paid", order=2)
        lesson = Lesson.objects.create(category=cat, title="Paid", slug="paid")
        q = Question.objects.create(lesson=lesson, text="Paid?")
        Option.objects.create(question=q, text="Yes", is_correct=True)
        page = reverse("astro:quiz", args=[lesson.slug])
        url = reverse("astro:finish_quiz", args=[lesson.slug])
        attempt = self.begin(page)
        Profile.objects.filter(user=self.user).update(hearts=0, hearts_updated=timezone.now())
        self.assertEqual(self.finish(attempt, {str(q.pk): "wrong"}, url).status_code, 403)
        Profile.objects.filter(user=self.user).update(hearts=1)
        result = self.finish(attempt, {str(q.pk): "wrong"}, url)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.finish(attempt, {str(q.pk): "wrong"}, url).json(), result.json())
        self.assertEqual(
            self.client.get(page, {"attempt": str(attempt.pk)}).context["saved_result"],
            result.json(),
        )

    def test_review_repeat_daily_has_no_more_xp_or_srs_changes(self):
        self.finish(self.begin())
        page = reverse("astro:review")
        url = reverse("astro:finish_review")
        attempt = self.begin(page)
        first = self.finish(attempt, url=url)
        self.assertEqual(first.json()["xp_earned"], 6)
        self.assertEqual(self.finish(attempt, url=url).json(), first.json())
        second = self.finish(self.begin(page), url=url)
        self.assertEqual(second.json()["xp_earned"], 0)
        self.assertEqual(ReviewItem.objects.get(user=self.user, question=self.q1).reps, 1)

    def test_review_rejects_foreign_question_in_valid_attempt(self):
        ReviewItem.objects.create(user=self.user, question=self.q1)
        attempt = self.begin(reverse("astro:review"))
        response = self.finish(attempt, {str(self.q2.pk): "sol"}, reverse("astro:finish_review"))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(QuestionStat.objects.exists())

    def test_exam_retry_keeps_single_exam_attempt_and_bonus(self):
        for lesson in (self.l1, self.l2):
            LessonProgress.objects.create(user=self.user, lesson=lesson, completed=True)
        attempt = self.begin(reverse("astro:exam", args=[self.cat.slug]))
        url = reverse("astro:finish_exam", args=[self.cat.slug])
        first = self.finish(attempt, url=url)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json(), self.finish(attempt, url=url).json())
        self.assertEqual(UnitExam.objects.get(user=self.user, category=self.cat).attempts, 1)
        self.assertEqual(Profile.objects.get(user=self.user).coins, first.json()["bonus"])

    def test_guest_result_can_only_be_claimed_once(self):
        self.client.logout()
        attempt = self.begin()
        self.assertEqual(self.finish(attempt).status_code, 200)
        self.client.post(
            reverse("astro:login"), {"username": "tester", "password": "Cosmos2026xyz"}
        )
        attempt.refresh_from_db()
        self.assertEqual(attempt.user_id, self.user.pk)
        self.assertIsNotNone(attempt.claimed_at)
        request = RequestFactory().get("/")
        request.user = self.user
        request.session = self.client.session
        request.session["guest_attempt"] = str(attempt.pk)
        attempts.claim_guest(request)
        self.assertEqual(
            BalanceEntry.objects.filter(user=self.user, reason="guest_quiz").count(), 1
        )
        self.assertEqual(QuestionStat.objects.get(user=self.user, question=self.q1).seen, 1)


class EconomyTests(AstroBaseTest):
    def setUp(self):
        super().setUp()
        self.profile = Profile.objects.create(user=self.user, coins=100)
        self.item = ShopItem.objects.create(
            key="freeze-operation", name="Freeze", effect="streak_freeze", price=30
        )

    def checkout(self):
        economy.prepare_checkouts(self.user, [self.item])
        return self.item.checkout_id

    def test_same_checkout_only_debits_once(self):
        token = self.checkout()
        first = economy.buy(self.user, self.item.key, token)
        self.assertEqual(economy.buy(self.user, self.item.key, token), first)
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.coins, self.profile.streak_freezes), (70, 1))
        self.assertEqual(BalanceEntry.objects.filter(reason="purchase").count(), 1)

    def test_stale_offer_or_other_owner_cannot_purchase(self):
        token = self.checkout()
        other = User.objects.create_user("buyer")
        with self.assertRaises(economy.OperationError):
            economy.buy(other, self.item.key, token)
        self.item.price = 31
        self.item.save()
        with self.assertRaises(economy.OperationError):
            economy.buy(self.user, self.item.key, token)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.coins, 100)

    def test_purchase_rollback_is_complete(self):
        token = self.checkout()
        with patch("apps.astro.economy.record_balance", side_effect=RuntimeError("storage")):
            with self.assertRaises(RuntimeError):
                economy.buy(self.user, self.item.key, token)
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.coins, self.profile.streak_freezes), (100, 0))
        self.assertIsNone(Checkout.objects.get(pk=token).completed_at)

    def test_chest_and_mission_claim_are_idempotent(self):
        self.profile.pending_chest = 7
        self.profile.save()
        economy.open_chest(self.user)
        economy.open_chest(self.user)
        self.assertEqual(BalanceEntry.objects.filter(reason="chest").count(), 1)
        mission = {"key": "test", "done": True, "reward": 25}
        with patch("apps.astro.domain._build_missions", return_value=([mission], "2026-49")):
            economy.claim_mission(self.user, "test")
            economy.claim_mission(self.user, "test")
        self.assertEqual(BalanceEntry.objects.filter(reason="mission").count(), 1)


class LeagueClosureTests(AstroBaseTest):
    def setUp(self):
        super().setUp()
        self.week = monday() - timedelta(days=7)
        self.profile = Profile.objects.create(
            user=self.user, division=1, weekly_xp=12, week_key=monday().strftime("%G-%V")
        )
        WeeklyScore.objects.create(user=self.user, week_start=self.week, division=1, xp=120)
        WeeklyScore.objects.create(user=self.user, week_start=monday(), division=1, xp=12)

    def test_close_preserves_new_week_and_repeated_close_changes_nothing(self):
        self.assertTrue(close_week(self.week))
        count = Notification.objects.filter(user=self.user).count()
        self.assertFalse(close_week(self.week))
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.division, self.profile.weekly_xp), (2, 12))
        self.assertEqual(Notification.objects.filter(user=self.user).count(), count)
        self.assertEqual(LeaguePlacement.objects.get(user=self.user).xp, 120)
        self.assertEqual(WeeklyScore.objects.get(user=self.user, week_start=monday()).division, 2)

    def test_current_week_rejected_and_failure_rolls_back(self):
        with self.assertRaises(economy.OperationError):
            close_week(monday())
        with patch("apps.astro.leagues.Notification.push", side_effect=RuntimeError("storage")):
            with self.assertRaises(RuntimeError):
                close_week(self.week)
        self.assertFalse(LeagueClosure.objects.exists())
        self.assertFalse(LeaguePlacement.objects.exists())
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.division, 1)

    def test_week_transition_preserves_previous_score_before_closure(self):
        WeeklyScore.objects.all().delete()
        self.profile.week_key = self.week.strftime("%G-%V")
        self.profile.weekly_xp = 90
        self.profile.week_perfect = 2
        self.profile.save()
        from django.db import transaction

        with transaction.atomic():
            profile = economy.locked_profile(self.user)
            profile.add_weekly_xp(10)
            profile.save()
        previous = WeeklyScore.objects.get(user=self.user, week_start=self.week)
        self.assertEqual((previous.xp, previous.perfect), (90, 2))
        close_week(self.week)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.weekly_xp, 10)
        self.assertEqual(LeaguePlacement.objects.get(user=self.user).xp, 90)

    def test_backfill_preserves_existing_balances_and_is_repeatable(self):
        import importlib
        from types import SimpleNamespace

        from django.apps import apps

        WeeklyScore.objects.all().delete()
        self.profile.xp = 270
        self.profile.coins = 45
        self.profile.save()
        migrate = importlib.import_module("apps.astro.migrations.0062_opening_balances").backfill
        migrate(apps, SimpleNamespace(connection=connection))
        migrate(apps, SimpleNamespace(connection=connection))
        entry = BalanceEntry.objects.get(user=self.user, reference="opening")
        self.assertEqual((entry.xp_delta, entry.coins_delta), (270, 45))
        self.assertEqual(WeeklyScore.objects.get(user=self.user).xp, 12)

    def test_iso_year_boundary_and_zero_xp_no_promotion(self):
        WeeklyScore.objects.all().delete()
        WeeklyScore.objects.create(user=self.user, week_start=date(2020, 12, 28), division=1, xp=0)
        with patch("apps.astro.leagues.timezone.localdate", return_value=date(2021, 1, 4)):
            self.assertTrue(close_week(date(2020, 12, 28)))
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.division, 1)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ConcurrentOperationsTests(TransactionTestCase):
    def setUp(self):
        if connection.vendor == "sqlite" and connection.creation.is_in_memory_db(
            connection.settings_dict["NAME"]
        ):
            self.skipTest("Usa TEST_DATABASE_NAME con archivo para concurrencia SQLite.")
        self.user = User.objects.create_user("race")
        self.profile = Profile.objects.create(user=self.user, coins=50)
        self.item = ShopItem.objects.create(
            key="race-freeze", name="Freeze", effect="streak_freeze", price=30
        )

    def race(self, *actions):
        barrier = Barrier(len(actions))

        def run(action):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return action()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(actions)) as pool:
            return list(pool.map(run, actions))

    def new_checkout(self):
        return Checkout.objects.create(
            user=self.user,
            item=self.item,
            price=self.item.price,
            effect=self.item.effect,
            expires_at=timezone.now() + timedelta(minutes=30),
        )

    def test_parallel_different_purchases_cannot_overspend(self):
        tokens = [self.new_checkout().pk, self.new_checkout().pk]

        def buy(token):
            try:
                economy.buy(self.user, self.item.key, token)
                return "ok"
            except economy.OperationError:
                return "funds"

        self.assertCountEqual(
            self.race(*(lambda token=token: buy(token) for token in tokens)), ["ok", "funds"]
        )
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.coins, self.profile.streak_freezes), (20, 1))

    def test_parallel_duplicate_purchase_chest_and_mission(self):
        token = self.new_checkout().pk

        def action():
            return economy.buy(self.user, self.item.key, token)

        results = self.race(action, action)
        self.assertEqual(results[0], results[1])
        self.assertEqual(BalanceEntry.objects.filter(reason="purchase").count(), 1)
        Profile.objects.filter(pk=self.profile.pk).update(pending_chest=7)
        self.race(lambda: economy.open_chest(self.user), lambda: economy.open_chest(self.user))
        self.assertEqual(BalanceEntry.objects.filter(reason="chest").count(), 1)
        with patch(
            "apps.astro.domain._build_missions",
            return_value=([{"key": "race", "done": True, "reward": 10}], "2026-49"),
        ):
            self.race(
                lambda: economy.claim_mission(self.user, "race"),
                lambda: economy.claim_mission(self.user, "race"),
            )
        self.assertEqual(BalanceEntry.objects.filter(reason="mission").count(), 1)

    def request(self, user, token=None, answers=None):
        request = RequestFactory().post("/")
        request.user = user
        request.session = {}
        request.json_payload = {"attempt_id": str(token)}
        request.answers = answers or {}
        return request

    def make_question(self):
        Category.objects.all().update(is_active=False)
        category = Category.objects.create(name="Race", slug="race", order=0)
        lesson = Lesson.objects.create(category=category, title="Race", slug="race", order=0)
        question = Question.objects.create(lesson=lesson, text="Race?")
        option = Option.objects.create(question=question, text="Yes", is_correct=True)
        return lesson, question, {str(question.pk): option.pk}

    def test_parallel_quiz_submission_only_awards_once(self):
        lesson, question, answers = self.make_question()
        attempt = attempts.start(self.request(self.user), "quiz", lesson.pk, [question])["attempt"]

        def action():
            return attempts.finish(self.request(self.user, attempt.pk, answers), "quiz", lesson.pk)

        results = self.race(action, action)
        self.assertEqual(results[0], results[1])
        self.assertEqual(QuestionStat.objects.get(user=self.user, question=question).seen, 1)
        self.assertEqual(BalanceEntry.objects.filter(reason="quiz").count(), 1)

    def test_opposite_duel_submissions_do_not_lose_a_score(self):
        _, question, answers = self.make_question()
        opponent = User.objects.create_user("rival")
        Profile.objects.create(user=opponent)
        duel = Duel.objects.create(
            challenger=self.user, opponent=opponent, question_ids=[question.pk]
        )
        users = [self.user, opponent]
        tokens = [
            attempts.start(self.request(user), "duel", duel.pk, [question])["attempt"].pk
            for user in users
        ]
        self.race(
            *(
                lambda user=user, token=token: attempts.finish(
                    self.request(user, token, answers), "duel", duel.pk
                )
                for user, token in zip(users, tokens)
            )
        )
        duel.refresh_from_db()
        self.assertEqual(
            (duel.status, duel.challenger_score, duel.opponent_score), ("complete", 1, 1)
        )
        self.assertEqual(Notification.objects.count(), 2)

    def test_parallel_league_closure_notifies_and_moves_once(self):
        week = monday() - timedelta(days=7)
        WeeklyScore.objects.create(user=self.user, week_start=week, division=0, xp=10)
        results = self.race(lambda: close_week(week), lambda: close_week(week))
        self.assertCountEqual(results, [True, False])
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.division, 1)
        self.assertEqual(LeaguePlacement.objects.count(), 1)
        self.assertEqual(Notification.objects.count(), 1)
