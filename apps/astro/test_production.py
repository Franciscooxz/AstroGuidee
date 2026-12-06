"""Integraciones aisladas: SMTP real local, restauración y publicación editorial."""

import json
import socketserver
import sqlite3
import tempfile
import threading
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.core.management import call_command
from django.db import DatabaseError
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from astroguide.telemetry import scrub_event

from .backups import backup_bundle, restore_bundle
from .checks import production_services
from .content import apply_release, read_release
from .models import ContentRelease, JobState, Notification, Option, Profile, ReminderDelivery
from .panel_forms import OptionFormSet, UnitForm
from .reminders import deliver
from .tests import AstroBaseTest


class EditorialTests(AstroBaseTest):
    def options(self, kind, rows):
        self.q1.qtype = kind
        self.q1.options.all().delete()
        data = {
            "options-TOTAL_FORMS": str(len(rows)),
            "options-INITIAL_FORMS": "0",
            "options-MIN_NUM_FORMS": "1",
            "options-MAX_NUM_FORMS": "1000",
        }
        for n, (label, correct) in enumerate(rows):
            data[f"options-{n}-text"] = label
            data[f"options-{n}-order"] = str(n + 1)
            if correct:
                data[f"options-{n}-is_correct"] = "on"
        return OptionFormSet(data, instance=self.q1, prefix="options")

    def test_question_types_require_consistent_solutions(self):
        for kind, rows, valid in [
            ("single", [("A", True), ("B", True)], False),
            ("single", [("A", False), ("B", False)], False),
            ("single", [("A", True), ("B", False)], True),
            ("text", [("Sol", True)], True),
            ("text", [("Sol", False)], False),
            ("text", [("Sol", True), ("SÓL", True)], False),
            ("truefalse", [("Sí", True), ("No", False)], False),
            ("truefalse", [("Verdadero", True), ("Falso", False)], True),
        ]:
            with self.subTest(kind=kind, rows=rows):
                formset = self.options(kind, rows)
                self.assertEqual(formset.is_valid(), valid, formset.errors)

    def test_empty_unit_cannot_be_published(self):
        form = UnitForm(
            {
                "name": "Empty",
                "order": 1,
                "difficulty": 1,
                "accent": "#123456",
                "status": "published",
                "is_active": True,
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("status", form.errors)

    def test_release_preserves_option_ids_and_does_not_overwrite_twice(self):
        ids = list(
            Option.objects.filter(question__lesson__slug="u01-escalas").values_list("pk", flat=True)
        )
        self.assertTrue(apply_release("2026.11.24"))
        self.assertEqual(
            ids,
            list(
                Option.objects.filter(question__lesson__slug="u01-escalas").values_list(
                    "pk", flat=True
                )
            ),
        )
        Option.objects.filter(pk=ids[0]).update(text="Editorial edit")
        self.assertFalse(apply_release("2026.11.24"))
        self.assertEqual(Option.objects.get(pk=ids[0]).text, "Editorial edit")

    def test_dry_run_and_changed_release_roll_back(self):
        self.assertTrue(apply_release("2026.11.24", dry_run=True))
        self.assertFalse(ContentRelease.objects.exists())
        apply_release("2026.11.24")
        payload, _ = read_release("2026.11.24")
        with patch("apps.astro.content.read_release", return_value=(payload, "different")):
            with self.assertRaises(ValueError):
                apply_release("2026.11.24")

    def test_private_image_signature_does_not_invalidate_attempt(self):
        self.client.force_login(self.user)
        self.q1.image = "astro/questions/example.png"
        self.q1.save()
        from itertools import count

        signatures = count()
        with patch(
            "apps.astro.attempts.default_storage.url",
            side_effect=lambda name: "https://example.test/"
            + name
            + "?signature="
            + str(next(signatures)),
        ):
            first = self.client.get(reverse("astro:quiz", args=[self.l1.slug])).context["attempt"]
            second = self.client.get(reverse("astro:quiz", args=[self.l1.slug])).context["attempt"]
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(first.snapshot[0]["image_name"], self.q1.image.name)
        from .attempts import snapshot_image_url

        self.assertEqual(snapshot_image_url({"image": "/media/legacy.png"}), "/media/legacy.png")

    def test_panel_saves_text_question_and_audit_atomically(self):
        from django.contrib.admin.models import LogEntry

        from .models import Question

        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)
        data = {
            "lesson": self.l1.pk,
            "text": "Editorial question",
            "qtype": "text",
            "explanation": "Explanation",
            "order": 3,
            "is_active": "on",
            "options-TOTAL_FORMS": "1",
            "options-INITIAL_FORMS": "0",
            "options-MIN_NUM_FORMS": "1",
            "options-MAX_NUM_FORMS": "1000",
            "options-0-text": "Answer",
            "options-0-is_correct": "on",
            "options-0-order": "1",
        }
        response = self.client.post(reverse("gestion:question_new"), data)
        self.assertEqual(response.status_code, 302)
        question = Question.objects.get(text="Editorial question")
        self.assertEqual(question.options.get().text, "Answer")
        self.assertTrue(
            LogEntry.objects.filter(user=self.user, object_id=str(question.pk)).exists()
        )
        data["text"] = "Must roll back"
        with patch(
            "apps.astro.panel_views.OptionFormSet.save", side_effect=RuntimeError("storage")
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(reverse("gestion:question_new"), data)
        self.assertFalse(Question.objects.filter(text="Must roll back").exists())


class ReminderTests(AstroBaseTest):
    def setUp(self):
        super().setUp()
        self.user.email = "learner@example.test"
        self.user.save()
        Profile.objects.create(
            user=self.user, reminder_on=True, reminder_hour=timezone.localtime().hour
        )

    def test_retry_only_when_explicit_and_notifications_not_duplicated(self):
        with patch("apps.astro.reminders.send_mail", side_effect=OSError("SMTP unavailable")):
            with self.assertRaises(RuntimeError):
                deliver(self.user)
        self.assertFalse(deliver(self.user))
        self.assertEqual(Notification.objects.filter(user=self.user).count(), 1)
        with patch("apps.astro.reminders.send_mail", return_value=1) as send:
            self.assertTrue(deliver(self.user, retry_failed=True))
            self.assertFalse(deliver(self.user, retry_failed=True))
            send.assert_called_once()
        self.assertEqual(ReminderDelivery.objects.get(user=self.user).status, "sent")

    def test_inactive_account_gets_no_mail(self):
        self.user.is_active = False
        with patch("apps.astro.reminders.send_mail") as send:
            self.assertFalse(deliver(self.user))
            send.assert_not_called()

    def test_scheduler_keeps_running_other_tasks_after_failure(self):
        from django.core.management.base import CommandError

        with patch(
            "apps.astro.management.commands.run_scheduled_tasks.call_command",
            side_effect=[RuntimeError("failure"), None, None],
        ) as call:
            with self.assertRaises(CommandError):
                call_command("run_scheduled_tasks")
        self.assertEqual(call.call_count, 3)
        self.assertIsNotNone(JobState.objects.get(pk="send_reminders").failed_at)
        self.assertIsNotNone(JobState.objects.get(pk="leagues_rollover").succeeded_at)

    def test_password_reset_and_reminder_over_local_smtp(self):
        messages = []

        class SMTP(socketserver.StreamRequestHandler):
            def handle(self):
                self.wfile.write(b"220 local test SMTP\r\n")
                while line := self.rfile.readline():
                    command = line.split(b" ", 1)[0].strip().upper()
                    if command == b"DATA":
                        self.wfile.write(b"354 send data\r\n")
                        body = []
                        while (line := self.rfile.readline()) not in (b".\r\n", b""):
                            body.append(line)
                        messages.append(b"".join(body))
                        self.wfile.write(b"250 accepted\r\n")
                    elif command == b"QUIT":
                        self.wfile.write(b"221 bye\r\n")
                        break
                    else:
                        self.wfile.write(b"250 ok\r\n")

        with socketserver.TCPServer(("127.0.0.1", 0), SMTP) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with override_settings(
                    EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
                    EMAIL_HOST="127.0.0.1",
                    EMAIL_PORT=server.server_address[1],
                    EMAIL_HOST_USER="",
                    EMAIL_HOST_PASSWORD="",
                    EMAIL_USE_TLS=False,
                    EMAIL_USE_SSL=False,
                    APP_BASE_URL="https://astro.example",
                ):
                    self.assertTrue(deliver(self.user))
                    response = self.client.post(
                        reverse("astro:password_reset"), {"email": self.user.email}, secure=True
                    )
                    self.assertEqual(response.status_code, 302)
                self.assertEqual(len(messages), 2)
                self.assertIn(b"https://astro.example/app/repaso/", messages[0])
                self.assertIn(b"restablecer/", messages[1])
            finally:
                server.shutdown()
                thread.join(timeout=3)


class InfrastructureTests(TestCase):
    def test_health_failure_is_generic(self):
        with patch(
            "apps.astro.health.connection.cursor", side_effect=DatabaseError("private password")
        ):
            response = self.client.get(reverse("health_ready"))
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b"private password", response.content)
        self.assertIn("no-store", response["Cache-Control"])

    @override_settings(
        DEBUG=False,
        EMAIL_HOST="",
        MEDIA_STORAGE="local",
        APP_BASE_URL="http://localhost",
        SENTRY_DSN="",
    )
    def test_deployment_rejects_incomplete_services(self):
        codes = {check.id for check in production_services(None)}
        self.assertTrue({"astro.E001", "astro.E003", "astro.E004", "astro.W001"}.issubset(codes))

    def test_telemetry_strips_request_payload_and_user(self):
        result = scrub_event(
            {
                "request": {
                    "url": "https://site.test/restablecer/secret/?token=secret",
                    "data": "password",
                    "headers": {"Cookie": "secret"},
                },
                "user": {"email": "private"},
                "extra": {"secret": 1},
                "breadcrumbs": ["sensitive"],
            },
            {},
        )
        self.assertNotIn("secret", json.dumps(result))
        self.assertNotIn("user", result)

    def test_sqlite_and_image_backup_restores_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "source.sqlite3"
            with closing(sqlite3.connect(database)) as conn:
                conn.execute("CREATE TABLE balances (coins INTEGER)")
                conn.execute("INSERT INTO balances VALUES (42)")
                conn.commit()
            media = root / "media"
            media.mkdir()
            (media / "image.png").write_bytes(b"image-content")
            manager = MagicMock()
            manager.exclude.return_value = manager
            manager.values_list.return_value = ["image.png"]
            conf = SimpleNamespace(
                DATABASES={
                    "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": str(database)}
                },
                MEDIA_ROOT=media,
                STATIC_ROOT=root / "static",
            )
            with (
                patch("apps.astro.backups.settings", conf),
                patch("apps.astro.backups.default_storage", FileSystemStorage(location=media)),
                patch("apps.astro.backups.Card.objects", manager),
                patch("apps.astro.backups.Question.objects", manager),
            ):
                bundle = root / "backup.zip"
                backup_bundle(bundle)
                with self.assertRaises(ValueError):
                    backup_bundle(media / "unsafe.zip")
                restore_bundle(bundle, root / "restored-media", root / "restored.sqlite3")
                with closing(sqlite3.connect(root / "restored.sqlite3")) as restored:
                    self.assertEqual(
                        restored.execute("SELECT coins FROM balances").fetchone()[0], 42
                    )
                self.assertEqual((root / "restored-media/image.png").read_bytes(), b"image-content")
                with self.assertRaises(ValueError):
                    restore_bundle(bundle, root / "other-media", database)


class PostgresRestoreTests(TransactionTestCase):
    def test_restore_into_new_database_preserves_profiles(self):
        import shutil
        import uuid

        from django.contrib.auth.models import User
        from django.db import connection

        if connection.vendor != "postgresql":
            self.skipTest("Restauración PostgreSQL se ejecuta en el trabajo PostgreSQL de CI.")
        self.assertIsNotNone(shutil.which("pg_dump"), "Instala pg_dump para validar restauración")
        import psycopg2
        from psycopg2 import sql

        config = settings.DATABASES["default"].copy()
        self.assertTrue(config["NAME"].startswith("test_"))
        target_name = "test_restore_" + uuid.uuid4().hex[:16]
        user = User.objects.create_user("restore-proof")
        Profile.objects.create(user=user, coins=123, xp=456)
        kwargs = {
            "host": config["HOST"],
            "port": config["PORT"],
            "dbname": config["NAME"],
            "user": config["USER"],
            "password": config["PASSWORD"],
        }
        with closing(psycopg2.connect(**kwargs)) as control:
            control.autocommit = True
            with control.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target_name)))
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    bundle = root / "backup.zip"
                    backup_bundle(bundle)
                    restore_bundle(
                        bundle, root / "restored-media", pg_config={**config, "NAME": target_name}
                    )
                    with closing(psycopg2.connect(**{**kwargs, "dbname": target_name})) as restored:
                        with restored.cursor() as cursor:
                            cursor.execute(
                                "SELECT coins, xp FROM astro_profile WHERE user_id=%s", [user.pk]
                            )
                            self.assertEqual(cursor.fetchone(), (123, 456))
            finally:
                with control.cursor() as cursor:
                    cursor.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(target_name)))
