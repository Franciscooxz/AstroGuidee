"""Regresiones de autorización, entradas, corrección y protección antiabuso."""

import json
import os
import subprocess
import sys
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser, User
from django.core.cache import cache
from django.http import JsonResponse
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (
    Category,
    Duel,
    Lesson,
    LessonProgress,
    Option,
    Profile,
    Question,
    QuestionStat,
    RateLimitBucket,
    ReviewItem,
    UnitExam,
)
from .security import client_ip, rate_limit, turnstile_ok
from .tests import AstroBaseTest


class LearningSecurityTests(AstroBaseTest):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def post_answers(self, name, answers, args=None):
        return self.client.post(
            reverse(name, args=args),
            json.dumps({"answers": answers}),
            content_type="application/json",
        )

    def test_cannot_complete_a_quiz_lesson_without_passing(self):
        response = self.client.post(reverse("astro:complete_lesson", args=[self.l1.slug]))
        self.assertEqual(response.status_code, 403)
        self.assertFalse(LessonProgress.objects.filter(user=self.user).exists())
        self.assertFalse(QuestionStat.objects.filter(user=self.user).exists())

    def test_lesson_without_quiz_can_be_completed_when_unlocked(self):
        self.complete_l1()
        response = self.client.post(reverse("astro:complete_lesson", args=[self.l2.slug]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(LessonProgress.objects.get(user=self.user, lesson=self.l2).completed)

    def test_locked_lesson_cannot_be_completed_or_graded(self):
        self.assertEqual(
            self.client.post(reverse("astro:complete_lesson", args=[self.l2.slug])).status_code, 403
        )
        response = self.post_answers("astro:finish_quiz", {}, [self.l2.slug])
        self.assertEqual(response.status_code, 403)
        self.assertFalse(LessonProgress.objects.filter(user=self.user).exists())

    def test_inactive_or_draft_category_is_not_accessible(self):
        for active, status in [(False, "published"), (True, "draft"), (True, "archived")]:
            with self.subTest(active=active, status=status):
                self.cat.is_active, self.cat.status = active, status
                self.cat.save()
                for name in ["astro:lesson", "astro:quiz"]:
                    self.assertEqual(
                        self.client.get(reverse(name, args=[self.l1.slug])).status_code, 302
                    )
                self.assertEqual(
                    self.post_answers("astro:finish_quiz", {}, [self.l1.slug]).status_code, 403
                )
                self.assertEqual(
                    self.client.post(
                        reverse("astro:complete_lesson", args=[self.l1.slug])
                    ).status_code,
                    403,
                )
        self.assertFalse(LessonProgress.objects.filter(user=self.user).exists())

    def test_completed_later_lesson_does_not_unlock_a_gap(self):
        LessonProgress.objects.create(user=self.user, lesson=self.l2, completed=True)
        later = Lesson.objects.create(category=self.cat, title="Later", slug="later", order=3)
        self.assertEqual(self.post_answers("astro:finish_quiz", {}, [later.slug]).status_code, 403)

    def make_paid_lesson(self):
        for lesson in (self.l1, self.l2):
            LessonProgress.objects.create(user=self.user, lesson=lesson, completed=True)
        category = Category.objects.create(name="Next", slug="next", order=2)
        lesson = Lesson.objects.create(category=category, title="Next", slug="next")
        question = Question.objects.create(lesson=lesson, text="Next?")
        option = Option.objects.create(question=question, text="Yes", is_correct=True)
        profile, _ = Profile.objects.get_or_create(user=self.user)
        profile.hearts = 0
        profile.hearts_updated = timezone.now()
        profile.save()
        return lesson, question, option, profile

    def test_finish_rechecks_hearts_even_without_opening_quiz(self):
        lesson, question, option, profile = self.make_paid_lesson()
        response = self.post_answers(
            "astro:finish_quiz", {str(question.pk): option.pk}, [lesson.slug]
        )
        self.assertEqual(response.status_code, 403)
        profile.refresh_from_db()
        self.assertEqual((profile.xp, profile.coins, profile.hearts), (0, 0, 0))
        self.assertFalse(QuestionStat.objects.filter(user=self.user).exists())
        self.assertFalse(LessonProgress.objects.filter(user=self.user, lesson=lesson).exists())

    def test_regenerated_heart_allows_submission(self):
        lesson, question, option, profile = self.make_paid_lesson()
        profile.hearts_updated = timezone.now() - timedelta(minutes=31)
        profile.save()
        response = self.post_answers(
            "astro:finish_quiz", {str(question.pk): option.pk}, [lesson.slug]
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["passed"])

    def test_review_rejects_unstudied_or_other_users_questions(self):
        other = User.objects.create_user("other")
        ReviewItem.objects.create(user=other, question=self.q1)
        response = self.post_answers("astro:finish_review", {str(self.q1.pk): self.o_ok.pk})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(ReviewItem.objects.filter(user=self.user).exists())
        self.assertFalse(QuestionStat.objects.filter(user=self.user).exists())

    def test_review_excludes_archived_content(self):
        self.complete_l1()
        self.cat.status = "archived"
        self.cat.save()
        self.assertNotContains(self.client.get(reverse("astro:review")), self.q1.text)
        response = self.post_answers("astro:finish_review", {str(self.q1.pk): self.o_ok.pk})
        self.assertEqual(response.status_code, 403)

    def test_foreign_question_is_rejected_without_recording_stats(self):
        response = self.post_answers(
            "astro:finish_quiz", {str(self.q1.pk + 100000): self.o_ok.pk}, [self.l1.slug]
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(QuestionStat.objects.filter(user=self.user).exists())

    def test_all_evaluation_pages_hide_solutions_until_submission(self):
        self.q1.explanation = "Private explanation sentinel"
        self.q1.save()
        self.q2.options.update(text="Private answer sentinel")
        for lesson in (self.l1, self.l2):
            LessonProgress.objects.create(user=self.user, lesson=lesson, completed=True)
        ReviewItem.objects.create(user=self.user, question=self.q1)
        ReviewItem.objects.create(user=self.user, question=self.q2)
        other = User.objects.create_user("rival")
        duel = Duel.objects.create(
            challenger=self.user, opponent=other, question_ids=[self.q1.pk, self.q2.pk]
        )
        pages = [
            ("astro:quiz", [self.l1.slug]),
            ("astro:exam", [self.cat.slug]),
            ("astro:review", None),
            ("astro:play_duel", [duel.pk]),
        ]
        for name, args in pages:
            with self.subTest(page=name):
                response = self.client.get(reverse(name, args=args))
                self.assertEqual(response.status_code, 200)
                for secret in [
                    "data-correct",
                    "q-answers",
                    "Private answer sentinel",
                    "Private explanation sentinel",
                ]:
                    self.assertNotContains(response, secret)
        result = self.post_answers(
            "astro:finish_quiz",
            {str(self.q1.pk): self.o_ok.pk, str(self.q2.pk): "Private answer sentinel"},
            [self.l1.slug],
        ).json()
        self.assertEqual(result["correct"], 2)
        self.assertEqual(result["feedback"][0]["explanation"], "Private explanation sentinel")

    def test_duel_result_requires_participation(self):
        other = User.objects.create_user("other")
        rival = User.objects.create_user("rival")
        duel = Duel.objects.create(challenger=other, opponent=rival, question_ids=[self.q1.pk])
        response = self.post_answers(
            "astro:finish_duel", {str(self.q1.pk): self.o_ok.pk}, [duel.pk]
        )
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("feedback", response.json())

    def test_invalid_json_shapes_are_400_in_every_evaluation(self):
        other = User.objects.create_user("rival")
        duel = Duel.objects.create(challenger=self.user, opponent=other, question_ids=[self.q1.pk])
        for lesson in (self.l1, self.l2):
            LessonProgress.objects.create(user=self.user, lesson=lesson, completed=True)
        endpoints = [
            ("astro:finish_quiz", [self.l1.slug]),
            ("astro:finish_review", None),
            ("astro:finish_exam", [self.cat.slug]),
            ("astro:finish_duel", [duel.pk]),
        ]
        invalid = [
            "{",
            "[]",
            "null",
            "{}",
            '{"answers": []}',
            '{"answers": null}',
            '{"answers": {"abc": 1}}',
            '{"answers": {"0": 1}}',
            '{"answers": {"01": 1}}',
            '{"answers": {"1": true}}',
            '{"answers": {"1": {}}}',
            json.dumps({"answers": {"1": "x" * 501}}),
            json.dumps({"answers": {"9" * 25: 1}}),
        ]
        for name, args in endpoints:
            RateLimitBucket.objects.all().delete()
            for payload in invalid:
                with self.subTest(endpoint=name, payload=payload[:50]):
                    response = self.client.post(
                        reverse(name, args=args), payload, content_type="application/json"
                    )
                    self.assertEqual(response.status_code, 400)
        self.assertFalse(QuestionStat.objects.filter(user=self.user).exists())
        self.assertFalse(UnitExam.objects.filter(user=self.user).exists())

    def test_report_rejects_non_string_reason(self):
        response = self.client.post(
            reverse("astro:report_question", args=[self.q1.pk]),
            json.dumps({"reason": []}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_non_json_submission_is_rejected(self):
        response = self.client.post(
            reverse("astro:finish_quiz", args=[self.l1.slug]), {"answers": "{}"}
        )
        self.assertEqual(response.status_code, 400)


class AuthSecurityTests(AstroBaseTest):
    def test_login_rejects_external_or_unsafe_next(self):
        for destination in [
            "https://example.org/",
            "//example.org/",
            "javascript:alert(1)",
            "http://testserver/path",
        ]:
            with self.subTest(destination=destination):
                self.client.logout()
                response = self.client.post(
                    reverse("astro:login"),
                    {
                        "username": self.user.username,
                        "password": "Cosmos2026xyz",
                        "next": destination,
                    },
                    secure=True,
                )
                self.assertRedirects(response, reverse("astro:ruta"), fetch_redirect_response=False)

    def test_login_preserves_local_next(self):
        response = self.client.post(
            reverse("astro:login"),
            {"username": self.user.username, "password": "Cosmos2026xyz", "next": "/app/ajustes/"},
        )
        self.assertRedirects(response, "/app/ajustes/", fetch_redirect_response=False)

    def test_logout_requires_post_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.get(reverse("astro:logout")).status_code, 405)
        self.assertEqual(client.post(reverse("astro:logout")).status_code, 403)
        self.assertIn("_auth_user_id", client.session)
        client.get(reverse("astro:ruta"))
        response = client.post(
            reverse("astro:logout"), HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", client.session)

    def test_quiz_submission_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(
            reverse("astro:finish_quiz", args=[self.l1.slug]),
            json.dumps({"answers": {str(self.q1.pk): self.o_ok.pk}}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(LessonProgress.objects.filter(user=self.user).exists())

    @override_settings(TURNSTILE_SECRET="test-secret")
    @patch("apps.astro.security.urllib.request.urlopen", side_effect=TimeoutError)
    def test_captcha_outage_does_not_create_account(self, mocked):
        response = self.client.post(
            reverse("astro:register"),
            {
                "username": "blocked",
                "email": "test@example.com",
                "password1": "Cosmos2026xyz",
                "password2": "Cosmos2026xyz",
                "cf-turnstile-response": "token",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="blocked").exists())
        mocked.assert_called_once()


class ProxySecurityTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_untrusted_peer_cannot_spoof_ip(self):
        request = self.factory.get("/", REMOTE_ADDR="198.51.100.10", HTTP_X_FORWARDED_FOR="1.2.3.4")
        self.assertEqual(client_ip(request), "198.51.100.10")

    @override_settings(TRUSTED_PROXY_CIDRS=["10.0.0.0/8"])
    def test_trusted_proxy_strips_chain_from_right(self):
        request = self.factory.get(
            "/", REMOTE_ADDR="10.0.0.2", HTTP_X_FORWARDED_FOR="1.2.3.4, 198.51.100.10, 10.0.0.1"
        )
        self.assertEqual(client_ip(request), "198.51.100.10")

    @override_settings(TRUSTED_PROXY_CIDRS=["10.0.0.0/8"])
    def test_malformed_forwarded_header_uses_peer(self):
        request = self.factory.get("/", REMOTE_ADDR="10.0.0.2", HTTP_X_FORWARDED_FOR="not-an-ip")
        self.assertEqual(client_ip(request), "10.0.0.2")

    @override_settings(TURNSTILE_SECRET="test")
    def test_configured_captcha_requires_token(self):
        self.assertFalse(turnstile_ok(self.factory.post("/", {})))


class RateLimitSecurityTests(TestCase):
    def request(self, ip="198.51.100.10", account="target"):
        request = RequestFactory().post(
            "/", {"username": account}, REMOTE_ADDR=ip, HTTP_X_FORWARDED_FOR="1.2.3.4"
        )
        request.user = AnonymousUser()
        return request

    def test_different_workers_share_database_limit(self):
        one = rate_limit("test", 2, 60)(lambda request: JsonResponse({"ok": True}))
        two = rate_limit("test", 2, 60)(lambda request: JsonResponse({"ok": True}))
        self.assertEqual(one(self.request()).status_code, 200)
        cache.clear()
        self.assertEqual(two(self.request()).status_code, 200)
        blocked = one(self.request())
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked["Retry-After"], "60")
        self.assertEqual(RateLimitBucket.objects.get().count, 2)

    def test_account_limit_survives_ip_changes(self):
        view = rate_limit("login-test", 1, 60, account_field="username")(
            lambda request: JsonResponse({"ok": True})
        )
        self.assertEqual(view(self.request()).status_code, 200)
        self.assertEqual(
            view(self.request(ip="198.51.100.11", account=" TARGET ")).status_code, 429
        )

    def test_expired_bucket_allows_new_window(self):
        view = rate_limit("expiry", 1, 60)(lambda request: JsonResponse({"ok": True}))
        self.assertEqual(view(self.request()).status_code, 200)
        RateLimitBucket.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(view(self.request()).status_code, 200)
        self.assertEqual(view(self.request()).status_code, 429)


class DeploymentSecurityTests(SimpleTestCase):
    def import_settings(self, **variables):
        env = {
            key: value
            for key, value in os.environ.items()
            if key
            not in {
                "DJANGO_SECRET_KEY",
                "DJANGO_ALLOWED_HOSTS",
                "DJANGO_DEBUG",
                "TRUSTED_PROXY_CIDRS",
            }
        }
        env.update(variables)
        return subprocess.run(
            [sys.executable, "-c", "import astroguide.settings"],
            env=env,
            capture_output=True,
            text=True,
        )

    def test_production_rejects_missing_secret(self):
        result = self.import_settings(DJANGO_DEBUG="False", DJANGO_ALLOWED_HOSTS="example.com")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY", result.stderr)

    def test_production_rejects_wildcard_hosts(self):
        result = self.import_settings(
            DJANGO_DEBUG="False", DJANGO_SECRET_KEY="test-private-secret", DJANGO_ALLOWED_HOSTS="*"
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DJANGO_ALLOWED_HOSTS", result.stderr)

    def test_production_accepts_explicit_configuration(self):
        result = self.import_settings(
            DJANGO_DEBUG="False",
            DJANGO_SECRET_KEY="test-private-secret",
            DJANGO_ALLOWED_HOSTS="example.com",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_global_or_invalid_proxy_networks_are_rejected(self):
        for cidr in ["0.0.0.0/0", "::/0", "invalid"]:
            with self.subTest(cidr=cidr):
                result = self.import_settings(TRUSTED_PROXY_CIDRS=cidr)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("TRUSTED_PROXY_CIDRS", result.stderr)
