from datetime import timedelta
from unittest.mock import Mock, patch
from anymail.exceptions import AnymailError
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import Model
from django.test import TestCase, override_settings
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from .models import Capsule, CapsuleNotification, Memory, PendingMediaDeletion, UploadPolicy
from .forms import CapsuleForm, MemoryForm

class DeploymentHealthCheckTests(TestCase):
    def test_health_endpoint_confirms_database_connection(self):
        response = self.client.get(reverse("health_check"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"ok")


class RenderEmailSmokeViewTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="operator", password="Strong-pass-123", is_staff=True
        )
        self.url = reverse("email_smoke")

    @override_settings(EMAIL_SMOKE_VIEW_ENABLED=False)
    def test_view_is_disabled_by_default_even_for_staff(self):
        self.client.force_login(self.staff)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 404)

    @override_settings(EMAIL_SMOKE_VIEW_ENABLED=True)
    def test_non_staff_user_cannot_access_view(self):
        user = User.objects.create_user(username="regular", password="Strong-pass-123")
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response.url)

    @override_settings(EMAIL_SMOKE_VIEW_ENABLED=True)
    @patch("capsules.views.send_mail")
    def test_get_displays_form_without_sending_email(self, send_mail_mock):
        self.client.force_login(self.staff)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Send one test email")
        send_mail_mock.assert_not_called()

    @override_settings(
        EMAIL_SMOKE_VIEW_ENABLED=True,
        EMAIL_BACKEND="anymail.backends.brevo.EmailBackend",
        ANYMAIL={"BREVO_API_KEY": "test-key"},
        DEFAULT_FROM_EMAIL="no-reply@example.com",
    )
    @patch("capsules.views.send_mail", return_value=1)
    def test_staff_post_sends_exactly_one_explicit_recipient(self, send_mail_mock):
        self.client.force_login(self.staff)
        response = self.client.post(self.url, {"recipient": "operator@example.com"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Brevo accepted one test message")
        send_mail_mock.assert_called_once()
        self.assertEqual(send_mail_mock.call_args.kwargs["recipient_list"], ["operator@example.com"])

    @override_settings(
        EMAIL_SMOKE_VIEW_ENABLED=True,
        EMAIL_BACKEND="anymail.backends.brevo.EmailBackend",
        ANYMAIL={"BREVO_API_KEY": "test-key"},
        DEFAULT_FROM_EMAIL="no-reply@example.com",
    )
    @patch("capsules.views.send_mail")
    def test_invalid_recipient_is_rejected_without_sending(self, send_mail_mock):
        self.client.force_login(self.staff)
        response = self.client.post(self.url, {"recipient": "not-an-email"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "valid recipient")
        send_mail_mock.assert_not_called()

    @override_settings(
        EMAIL_SMOKE_VIEW_ENABLED=True,
        EMAIL_BACKEND="anymail.backends.brevo.EmailBackend",
        ANYMAIL={"BREVO_API_KEY": "test-key"},
        DEFAULT_FROM_EMAIL="no-reply@example.com",
    )
    @patch("capsules.views.is_rate_limited", return_value=True)
    @patch("capsules.views.send_mail")
    def test_staff_email_smoke_send_is_rate_limited(self, send_mail_mock, rate_limit_mock):
        self.client.force_login(self.staff)
        response = self.client.post(self.url, {"recipient": "operator@example.com"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "limited to two per hour")
        send_mail_mock.assert_not_called()
        rate_limit_mock.assert_called_once()

    @override_settings(
        EMAIL_SMOKE_VIEW_ENABLED=True,
        EMAIL_BACKEND="anymail.backends.brevo.EmailBackend",
        ANYMAIL={"BREVO_API_KEY": "test-key"},
        DEFAULT_FROM_EMAIL="no-reply@example.com",
    )
    @patch("capsules.views.send_mail", side_effect=AnymailError("sensitive provider response"))
    def test_provider_failure_does_not_expose_provider_response(self, send_mail_mock):
        self.client.force_login(self.staff)
        response = self.client.post(self.url, {"recipient": "operator@example.com"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "AnymailError")
        self.assertNotContains(response, "sensitive provider response")
        send_mail_mock.assert_called_once()


class CapsuleAccessTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="owner", password="Strong-pass-123")
        self.other = User.objects.create_user(username="other", password="Strong-pass-123")
        self.capsule = Capsule.objects.create(owner=self.user, title="Future me", opens_at=timezone.now()+timedelta(days=2), status=Capsule.Status.SEALED)
        self.memory = Memory.objects.create(capsule=self.capsule, kind=Memory.Kind.LETTER, body="A private note")

    def test_owner_can_edit_draft_capsule(self):
        self.capsule.status = Capsule.Status.DRAFT
        self.capsule.save(update_fields=["status"])
        self.client.force_login(self.user)
        response = self.client.post(reverse("capsule_edit", args=[self.capsule.pk]), {
            "title": "Updated future me", "recipient": "Future me", "message": "Remember this.",
            "opens_at": (timezone.now() + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M"),
        })
        self.assertRedirects(response, reverse("capsule_detail", args=[self.capsule.pk]))
        self.capsule.refresh_from_db()
        self.assertEqual(self.capsule.title, "Updated future me")
        self.assertEqual(self.capsule.message, "Remember this.")

    def test_get_seal_endpoint_redirects_to_capsule_detail(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("capsule_seal", args=[self.capsule.pk]))
        self.assertRedirects(response, reverse("capsule_detail", args=[self.capsule.pk]))

    def test_sealed_capsule_cannot_be_edited(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("capsule_edit", args=[self.capsule.pk]), {
            "title": "Changed", "opens_at": (timezone.now() + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M"),
        })
        self.assertRedirects(response, reverse("capsule_detail", args=[self.capsule.pk]))
        self.capsule.refresh_from_db()
        self.assertEqual(self.capsule.title, "Future me")

    def test_other_user_cannot_edit_capsule(self):
        self.capsule.status = Capsule.Status.DRAFT
        self.capsule.save(update_fields=["status"])
        self.client.force_login(self.other)
        response = self.client.get(reverse("capsule_edit", args=[self.capsule.pk]))
        self.assertEqual(response.status_code, 404)

    def test_capsule_is_owner_scoped(self):
        self.client.force_login(self.other)
        response = self.client.get(reverse("capsule_detail", args=[self.capsule.pk]))
        self.assertEqual(response.status_code, 404)

    def test_sealed_memory_content_is_not_rendered(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("capsule_detail", args=[self.capsule.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "A private note")

    def test_sealed_capsule_cannot_be_changed_by_memory_delete(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("memory_delete", args=[self.capsule.pk, self.memory.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Memory.objects.filter(pk=self.memory.pk).exists())

    def test_unlocked_capsule_renders_photo_and_audio_previews(self):
        self.capsule.opens_at = timezone.now() - timedelta(minutes=1)
        self.capsule.save(update_fields=["opens_at"])
        Memory.objects.create(capsule=self.capsule, kind=Memory.Kind.PHOTO, title="A saved moment", file="owner/1/photo.jpg")
        Memory.objects.create(capsule=self.capsule, kind=Memory.Kind.AUDIO, title="A voice note", file="owner/1/audio.mp3")
        Memory.objects.create(capsule=self.capsule, kind=Memory.Kind.VIDEO, title="A saved video", file="owner/1/video.mp4")
        self.client.force_login(self.user)
        response = self.client.get(reverse("capsule_detail", args=[self.capsule.pk]))
        self.assertContains(response, '<img class="memory-photo"', html=False)
        self.assertContains(response, '<audio class="memory-audio" controls', html=False)
        self.assertContains(response, '<video class="memory-video" controls', html=False)
        self.assertContains(response, "A saved moment")
        self.assertContains(response, "A voice note")
        self.assertContains(response, "A saved video")

    def test_unlocked_capsule_uses_reveal_layout(self):
        self.capsule.opens_at = timezone.now() - timedelta(minutes=1)
        self.capsule.save(update_fields=["opens_at"])
        self.client.force_login(self.user)
        response = self.client.get(reverse("capsule_detail", args=[self.capsule.pk]))
        self.assertContains(response, 'class="reveal-intro"')
        self.assertContains(response, 'class="card memory-card"')

    def test_unlocked_capsule_reveals_memory(self):
        self.capsule.opens_at = timezone.now() - timedelta(minutes=1)
        self.capsule.save(update_fields=["opens_at"])
        self.client.force_login(self.user)
        response = self.client.get(reverse("capsule_detail", args=[self.capsule.pk]))
        self.assertContains(response, "A private note")

    def test_unlocked_capsule_requires_an_envelope_reveal_action(self):
        self.capsule.opens_at = timezone.now() - timedelta(minutes=1)
        self.capsule.save(update_fields=["opens_at"])
        self.client.force_login(self.user)
        response = self.client.get(reverse("capsule_detail", args=[self.capsule.pk]))
        self.assertContains(response, 'data-capsule-reveal')
        self.assertContains(response, 'aria-controls="capsule-memories"')
        self.assertContains(response, 'data-reveal-content')

    def test_capsule_detail_exposes_opening_timestamp_for_local_time_display(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("capsule_detail", args=[self.capsule.pk]))
        self.assertContains(response, 'data-local-opening-time')
        self.assertContains(response, 'data-opening-time=')


class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="reset-user", email="reset@example.com", password="Strong-pass-123")

    def test_password_reset_form_is_available(self):
        response = self.client.get(reverse("password_reset"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Reset password")

    @patch("capsules.forms.PasswordResetForm.send_mail", side_effect=AnymailError("provider unavailable"))
    def test_password_reset_provider_failure_keeps_generic_success_response(self, send_mail_mock):
        with self.assertLogs("capsules.forms", level="ERROR") as captured:
            response = self.client.post(
                reverse("password_reset"),
                {"email": self.user.email},
            )
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertIn(f"user_id={self.user.pk}", captured.output[0])
        self.assertNotIn(self.user.email, captured.output[0])
        send_mail_mock.assert_called_once()

    def test_password_reset_email_is_sent(self):
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
            response = self.client.post(reverse("password_reset"), {"email": self.user.email})
            self.assertRedirects(response, reverse("password_reset_done"))
            self.assertEqual(len(mail.outbox), 1)
            self.assertIn("/accounts/reset/", mail.outbox[0].body)


class CaseInsensitiveLoginTests(TestCase):
    def test_login_accepts_username_with_different_case(self):
        user = User.objects.create_user(
            username="MixedCaseUser",
            password="Strong-pass-123",
            is_active=True,
        )
        response = self.client.post(
            reverse("login"),
            {"username": "mixedcaseuser", "password": "Strong-pass-123"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_unverified_case_insensitive_login_keeps_verification_guidance(self):
        User.objects.create_user(
            username="PendingCaseUser",
            password="Strong-pass-123",
            is_active=False,
        )
        response = self.client.post(
            reverse("login"),
            {"username": "pendingcaseuser", "password": "Strong-pass-123"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "has not been verified yet")


class EmailVerificationTests(TestCase):
    def setUp(self):
        self.email = "new-user@example.com"

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_signup_creates_inactive_user_and_sends_verification_link(self):
        response = self.client.post(reverse("signup"), {
            "username": "new-user",
            "email": self.email,
            "password1": "Strong-pass-123",
            "password2": "Strong-pass-123",
        })
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "registration/verification_sent.html")
        user = User.objects.get(username="new-user")
        self.assertFalse(user.is_active)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/accounts/verify/", mail.outbox[0].body)
        self.assertNotIn("_auth_user_id", self.client.session)

    @patch("capsules.views.send_mail", side_effect=AnymailError("provider unavailable"))
    def test_signup_keeps_account_pending_and_shows_retry_when_email_fails(self, send_mail_mock):
        response = self.client.post(reverse("signup"), {
            "username": "mail-failed-user",
            "email": self.email,
            "password1": "Strong-pass-123",
            "password2": "Strong-pass-123",
        })
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "registration/verification_sent.html")
        self.assertContains(response, "we could not send the verification email")
        self.assertContains(response, reverse("resend_verification"))
        user = User.objects.get(username="mail-failed-user")
        self.assertFalse(user.is_active)
        send_mail_mock.assert_called_once()

    def test_verification_get_does_not_activate_account(self):
        user = User.objects.create_user(username="pending", email=self.email, password="Strong-pass-123", is_active=False)
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        response = self.client.get(reverse("verify_email", kwargs={"uidb64": uid, "token": token}))
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertTemplateUsed(response, "registration/email_verification_confirm.html")

    def test_valid_verification_post_activates_and_logs_in_user(self):
        user = User.objects.create_user(username="pending", email=self.email, password="Strong-pass-123", is_active=False)
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        response = self.client.post(reverse("verify_email", kwargs={"uidb64": uid, "token": token}))
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertRedirects(response, reverse("dashboard"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_invalid_verification_does_not_activate_user(self):
        user = User.objects.create_user(username="pending", email=self.email, password="Strong-pass-123", is_active=False)
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        response = self.client.get(reverse("verify_email", kwargs={"uidb64": uid, "token": "invalid-token"}))
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertTemplateUsed(response, "registration/verification_invalid.html")

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_resend_verification_uses_generic_response_and_sends_for_pending_account(self):
        User.objects.create_user(username="pending", email=self.email, password="Strong-pass-123", is_active=False)
        response = self.client.post(reverse("resend_verification"), {"email": self.email})
        self.assertRedirects(response, reverse("resend_verification"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/accounts/verify/", mail.outbox[0].body)

    @patch("capsules.views.send_mail", side_effect=AnymailError("provider unavailable"))
    def test_resend_verification_handles_email_provider_failure(self, send_mail_mock):
        user = User.objects.create_user(
            username="pending-mail-failure",
            email=self.email,
            password="Strong-pass-123",
            is_active=False,
        )
        response = self.client.post(
            reverse("resend_verification"),
            {"email": self.email},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "If an unverified account uses that address")
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        send_mail_mock.assert_called_once()

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_resend_verification_does_not_disclose_unknown_email(self):
        response = self.client.post(reverse("resend_verification"), {"email": "missing@example.com"})
        self.assertRedirects(response, reverse("resend_verification"))
        self.assertEqual(len(mail.outbox), 0)

    def test_signup_rejects_duplicate_email(self):
        User.objects.create_user(username="existing", email=self.email, password="Strong-pass-123")
        response = self.client.post(reverse("signup"), {
            "username": "another-user",
            "email": self.email.upper(),
            "password1": "Strong-pass-123",
            "password2": "Strong-pass-123",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "An account with this email already exists.")
        self.assertFalse(User.objects.filter(username="another-user").exists())

    def test_signup_rejects_case_insensitive_duplicate_username(self):
        User.objects.create_user(username="ExistingUser", email="first@example.com", password="Strong-pass-123")
        response = self.client.post(reverse("signup"), {
            "username": "existinguser",
            "email": "second@example.com",
            "password1": "Strong-pass-123",
            "password2": "Strong-pass-123",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "An account with this username already exists.")
        self.assertEqual(User.objects.filter(username__iexact="existinguser").count(), 1)

class CapsuleNotificationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="notify", email="notify@example.com", password="Strong-pass-123")

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_due_capsule_notification_is_sent_once(self):
        capsule = Capsule.objects.create(
            owner=self.user, title="Open today", status=Capsule.Status.SEALED,
            opens_at=timezone.now() - timedelta(minutes=1),
        )
        call_command("send_capsule_notifications", stdout=None)
        capsule.refresh_from_db()
        self.assertIsNotNone(capsule.opened_notification_sent_at)
        item = CapsuleNotification.objects.get(capsule=capsule)
        self.assertEqual(item.status, CapsuleNotification.Status.SENT)
        self.assertEqual(item.attempts, 1)
        self.assertIsNotNone(item.sent_at)
        self.assertEqual(len(mail.outbox), 1)
        call_command("send_capsule_notifications", stdout=None)
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_capsule_reminder_is_sent_within_24_hours(self):
        capsule = Capsule.objects.create(
            owner=self.user, title="Tomorrow", status=Capsule.Status.SEALED,
            opens_at=timezone.now() + timedelta(hours=12),
        )
        call_command("send_capsule_notifications", stdout=None)
        capsule.refresh_from_db()
        self.assertIsNotNone(capsule.opening_reminder_sent_at)
        self.assertEqual(len(mail.outbox), 1)

    @patch("capsules.management.commands.send_capsule_notifications.send_mail", side_effect=OSError("provider unavailable"))
    def test_notification_delivery_failure_fails_command_and_keeps_notification_due(self, send_mail_mock):
        from django.core.management.base import CommandError

        capsule = Capsule.objects.create(
            owner=self.user, title="Retry after provider failure", status=Capsule.Status.SEALED,
            opens_at=timezone.now() - timedelta(minutes=1),
        )

        with self.assertRaisesRegex(CommandError, "1 capsule notification"):
            call_command("send_capsule_notifications")

        capsule.refresh_from_db()
        self.assertIsNone(capsule.opened_notification_sent_at)
        item = CapsuleNotification.objects.get(capsule=capsule)
        self.assertEqual(item.status, CapsuleNotification.Status.PENDING)
        self.assertEqual(item.attempts, 1)
        self.assertEqual(item.last_error, "OSError")
        self.assertGreater(item.next_attempt_at, timezone.now())
        send_mail_mock.assert_called_once()

    @patch("capsules.management.commands.send_capsule_notifications.send_mail")
    def test_provider_api_failure_records_safe_status_and_logs_diagnostics(self, send_mail_mock):
        from django.core.management.base import CommandError

        class ProviderAPIError(Exception):
            esp_name = "Brevo"
            status_code = 403

        send_mail_mock.side_effect = ProviderAPIError("sensitive provider response body")

        capsule = Capsule.objects.create(
            owner=self.user, title="Provider diagnostic", status=Capsule.Status.SEALED,
            opens_at=timezone.now() - timedelta(minutes=1),
        )

        with self.assertLogs(
            "capsules.management.commands.send_capsule_notifications",
            level="WARNING",
        ) as captured:
            with self.assertRaises(CommandError):
                call_command("send_capsule_notifications")

        item = CapsuleNotification.objects.get(capsule=capsule)
        self.assertEqual(item.status, CapsuleNotification.Status.PENDING)
        self.assertEqual(item.last_error, "ProviderAPIError: Brevo: HTTP 403")
        self.assertIn("provider=Brevo", captured.output[0])
        self.assertIn("provider_status=403", captured.output[0])
        self.assertNotIn("sensitive provider response body", captured.output[0])

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_failed_notification_remains_eligible_for_a_later_retry(self):
        capsule = Capsule.objects.create(
            owner=self.user, title="Retry delivery", status=Capsule.Status.SEALED,
            opens_at=timezone.now() - timedelta(minutes=1),
        )
        with patch(
            "capsules.management.commands.send_capsule_notifications.send_mail",
            side_effect=OSError("temporary provider failure"),
        ):
            from django.core.management.base import CommandError
            with self.assertRaises(CommandError):
                call_command("send_capsule_notifications")

        item = CapsuleNotification.objects.get(capsule=capsule)
        item.next_attempt_at = timezone.now() - timedelta(seconds=1)
        item.save(update_fields=["next_attempt_at"])
        call_command("send_capsule_notifications")
        capsule.refresh_from_db()
        item.refresh_from_db()
        self.assertIsNotNone(capsule.opened_notification_sent_at)
        self.assertEqual(item.status, CapsuleNotification.Status.SENT)
        self.assertEqual(item.attempts, 2)
        self.assertEqual(len(mail.outbox), 1)


class MemoryUploadValidationTests(TestCase):
    @override_settings(MAX_STORAGE_BYTES=1)
    def test_upload_is_rejected_when_account_storage_quota_would_be_exceeded(self):
        user = User.objects.create_user(username="quota-user", password="Strong-pass-123")
        capsule = Capsule.objects.create(
            owner=user,
            title="Quota test",
            opens_at=timezone.now() + timedelta(days=2),
            status=Capsule.Status.DRAFT,
        )
        self.client.force_login(user)
        upload = SimpleUploadedFile("voice.mp3", b"ID3" + bytes(20), content_type="audio/mpeg")
        response = self.client.post(
            reverse("memory_create", args=[capsule.pk]),
            {"kind": "audio", "title": "Test audio", "file": upload},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "800 MB storage safety limit")
        self.assertFalse(Memory.objects.filter(capsule=capsule).exists())

    @override_settings(MAX_STORAGE_BYTES=25)
    def test_another_users_storage_does_not_count_toward_account_quota(self):
        owner = User.objects.create_user(username="quota-owner", password="Strong-pass-123")
        other = User.objects.create_user(username="other-quota-owner", password="Strong-pass-123")
        other_capsule = Capsule.objects.create(
            owner=other,
            title="Other account storage",
            opens_at=timezone.now() + timedelta(days=2),
            status=Capsule.Status.DRAFT,
        )
        Memory.objects.create(capsule=other_capsule, file_size=20)
        capsule = Capsule.objects.create(
            owner=owner,
            title="Independent account storage",
            opens_at=timezone.now() + timedelta(days=2),
            status=Capsule.Status.DRAFT,
        )
        self.client.force_login(owner)
        upload = SimpleUploadedFile("voice.mp3", b"ID3" + bytes(7), content_type="audio/mpeg")

        response = self.client.post(
            reverse("memory_create", args=[capsule.pk]),
            {"kind": "audio", "title": "My audio", "file": upload},
        )

        self.assertRedirects(response, reverse("capsule_detail", args=[capsule.pk]))
        saved = Memory.objects.get(capsule=capsule)
        self.assertEqual(saved.file_size, 10)

    @override_settings(MAX_STORAGE_BYTES=25)
    def test_existing_usage_from_same_account_counts_toward_quota(self):
        owner = User.objects.create_user(username="same-quota-owner", password="Strong-pass-123")
        capsule = Capsule.objects.create(
            owner=owner,
            title="Existing account storage",
            opens_at=timezone.now() + timedelta(days=2),
            status=Capsule.Status.DRAFT,
        )
        Memory.objects.create(capsule=capsule, file_size=20)
        self.client.force_login(owner)
        upload = SimpleUploadedFile("voice.mp3", b"ID3" + bytes(7), content_type="audio/mpeg")

        response = self.client.post(
            reverse("memory_create", args=[capsule.pk]),
            {"kind": "audio", "title": "Over quota", "file": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "800 MB storage safety limit")
        self.assertEqual(Memory.objects.filter(capsule=capsule).count(), 1)


    def test_admin_policy_pauses_file_uploads_but_keeps_text_memories_available(self):
        user = User.objects.create_user(username="paused-user", password="Strong-pass-123")
        capsule = Capsule.objects.create(
            owner=user,
            title="Paused uploads",
            opens_at=timezone.now() + timedelta(days=2),
            status=Capsule.Status.DRAFT,
        )
        UploadPolicy.objects.filter(pk=1).update(uploads_enabled=False)
        self.client.force_login(user)

        get_response = self.client.get(reverse("memory_create", args=[capsule.pk]))
        self.assertEqual(get_response.status_code, 200)
        self.assertNotContains(get_response, 'name="file"')
        self.assertContains(get_response, "Photo, audio and video uploads are temporarily paused")

        upload = SimpleUploadedFile("voice.mp3", b"ID3" + bytes(20), content_type="audio/mpeg")
        post_response = self.client.post(
            reverse("memory_create", args=[capsule.pk]),
            {"kind": "audio", "title": "Blocked audio", "file": upload},
        )
        self.assertEqual(post_response.status_code, 200)
        self.assertContains(post_response, "Photo, audio and video uploads are temporarily paused")
        self.assertFalse(Memory.objects.filter(capsule=capsule).exists())

        text_response = self.client.post(
            reverse("memory_create", args=[capsule.pk]),
            {"kind": "note", "title": "A text memory", "body": "Still available."},
        )
        self.assertRedirects(text_response, reverse("capsule_detail", args=[capsule.pk]))
        self.assertTrue(Memory.objects.filter(capsule=capsule, body="Still available.").exists())


    def test_file_upload_accepts_exactly_5_mb(self):
        upload = SimpleUploadedFile(
            "voice.mp3",
            b"ID3" + bytes(5 * 1024 * 1024 - 3),
            content_type="audio/mpeg",
        )
        form = MemoryForm(data={"kind": "audio", "title": "5 MB audio"}, files={"file": upload})
        self.assertTrue(form.is_valid(), form.errors)

    def test_file_upload_rejects_files_over_5_mb(self):
        upload = SimpleUploadedFile(
            "voice.mp3",
            b"ID3" + bytes(5 * 1024 * 1024 - 2),
            content_type="audio/mpeg",
        )
        form = MemoryForm(data={"kind": "audio", "title": "Oversized audio"}, files={"file": upload})
        self.assertFalse(form.is_valid())
        self.assertIn("Audio files must be 5 MB or smaller.", form.errors["file"])

    def test_photo_with_image_extension_but_invalid_content_is_rejected(self):
        upload = SimpleUploadedFile("fake.jpg", b"not an image", content_type="image/jpeg")
        form = MemoryForm(data={"kind": "photo", "title": "Fake"}, files={"file": upload})
        self.assertFalse(form.is_valid())
        self.assertIn("file", form.errors)

    def test_video_upload_accepts_exactly_25_mb(self):
        upload = SimpleUploadedFile(
            "clip.mp4",
            b"\x00\x00\x00\x18ftyp" + bytes(25 * 1024 * 1024 - 8),
            content_type="video/mp4",
        )
        form = MemoryForm(data={"kind": "video", "title": "25 MB video"}, files={"file": upload})
        self.assertTrue(form.is_valid(), form.errors)

    def test_video_upload_rejects_files_over_25_mb(self):
        upload = SimpleUploadedFile(
            "clip.mp4",
            b"\x00\x00\x00\x18ftyp" + bytes(25 * 1024 * 1024 - 7),
            content_type="video/mp4",
        )
        form = MemoryForm(data={"kind": "video", "title": "Large video"}, files={"file": upload})
        self.assertFalse(form.is_valid())
        self.assertIn("Video files must be 25 MB or smaller.", form.errors["file"])

    def test_video_upload_rejects_invalid_content(self):
        upload = SimpleUploadedFile("clip.mp4", b"not a video", content_type="video/mp4")
        form = MemoryForm(data={"kind": "video", "title": "Invalid video"}, files={"file": upload})
        self.assertFalse(form.is_valid())
        self.assertIn("file", form.errors)


    def test_audio_upload_rejects_invalid_content_with_supported_extension(self):
        upload = SimpleUploadedFile("voice.mp3", b"plain text, not audio", content_type="audio/mpeg")
        form = MemoryForm(data={"kind": "audio", "title": "Fake audio"}, files={"file": upload})
        self.assertFalse(form.is_valid())
        self.assertIn("file", form.errors)

    @patch("capsules.models.Memory.save", autospec=True)
    def test_database_save_failure_cleans_up_uploaded_object(self, save_mock):
        user = User.objects.create_user(username="rollback-user", password="Strong-pass-123")
        capsule = Capsule.objects.create(
            owner=user, title="Rollback test",
            opens_at=timezone.now() + timedelta(days=2),
            status=Capsule.Status.DRAFT,
        )
        self.client.force_login(user)
        original_save = Model.save
        def save_then_fail(instance, *args, **kwargs):
            original_save(instance, *args, **kwargs)
            raise RuntimeError("simulated database failure")
        save_mock.side_effect = save_then_fail
        upload = SimpleUploadedFile("voice.mp3", b"ID3" + bytes(20), content_type="audio/mpeg")
        response = self.client.post(
            reverse("memory_create", args=[capsule.pk]),
            {"kind": "audio", "title": "Rollback upload", "file": upload},
        )
        self.assertEqual(response.status_code, 503)
        self.assertFalse(Memory.objects.filter(capsule=capsule).exists())

    def test_upload_rejects_extension_that_does_not_match_memory_kind(self):
        upload = SimpleUploadedFile("clip.mp4", b"ID3" + bytes(20), content_type="audio/mpeg")
        form = MemoryForm(data={"kind": "audio", "title": "Mismatched file"}, files={"file": upload})
        self.assertFalse(form.is_valid())
        self.assertIn("Use a supported audio file format.", form.errors["file"])

    def test_video_upload_rejects_unrecognized_extension_even_with_video_signature(self):
        upload = SimpleUploadedFile("clip.bin", b"\\x00\\x00\\x00\\x18ftyp" + bytes(20), content_type="video/mp4")
        form = MemoryForm(data={"kind": "video", "title": "Wrong extension"}, files={"file": upload})
        self.assertFalse(form.is_valid())
        self.assertIn("Use a supported video file format.", form.errors["file"])

class AccountDeletionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="delete-me", password="Strong-pass-123")
        self.capsule = Capsule.objects.create(owner=self.user, title="Goodbye", opens_at=timezone.now()+timedelta(days=2))
        self.memory = Memory.objects.create(capsule=self.capsule, kind=Memory.Kind.NOTE, body="Private")

    def test_account_deletion_requires_correct_password(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("account_delete"), {"password": "wrong"})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())
        self.assertTrue(Capsule.objects.filter(pk=self.capsule.pk).exists())

    def test_account_deletion_queues_media_before_cascading_database_records(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        memory = Memory.objects.create(capsule=self.capsule, kind=Memory.Kind.PHOTO)
        memory.file.save("account-photo.jpg", SimpleUploadedFile("account-photo.jpg", b"image-bytes"), save=True)
        stored_name = memory.file.name
        self.client.force_login(self.user)
        response = self.client.post(reverse("account_delete"), {"password": "Strong-pass-123"})
        self.assertTemplateUsed(response, "registration/account_deleted.html")
        self.assertContains(response, "Uploaded media is queued for secure deletion")
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.assertTrue(PendingMediaDeletion.objects.filter(file_name=stored_name).exists())
        self.assertFalse(Capsule.objects.filter(pk=self.capsule.pk).exists())

    def test_account_deletion_removes_user_and_capsules(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("account_delete"), {"password": "Strong-pass-123"})
        self.assertTemplateUsed(response, "registration/account_deleted.html")
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.assertFalse(Capsule.objects.filter(pk=self.capsule.pk).exists())

class PrivateMemoryFileAccessTests(TestCase):
    def setUp(self):
        from django.core.files.storage import default_storage
        self.storage = default_storage
        self.owner = User.objects.create_user(username="file-owner", password="Strong-pass-123")
        self.other = User.objects.create_user(username="file-other", password="Strong-pass-123")
        self.capsule = Capsule.objects.create(
            owner=self.owner,
            title="Private files",
            opens_at=timezone.now() + timedelta(days=2),
            status=Capsule.Status.DRAFT,
        )
        self.memory = Memory.objects.create(
            capsule=self.capsule,
            kind=Memory.Kind.PHOTO,
            title="Private photo",
        )
        self.memory.file.save("private.png", SimpleUploadedFile("private.png", b"private-image-bytes"), save=True)

    def test_owner_can_retrieve_draft_file(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("memory_file", args=[self.memory.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"private-image-bytes")
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertTrue(response["Content-Disposition"].startswith("inline;"))

    @patch("django.db.models.fields.files.FieldFile.open", side_effect=OSError("provider unavailable"))
    def test_storage_outage_returns_503_instead_of_server_error(self, open_mock):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("memory_file", args=[self.memory.pk]))
        self.assertEqual(response.status_code, 503)

    def test_another_user_cannot_retrieve_file(self):
        self.client.force_login(self.other)
        response = self.client.get(reverse("memory_file", args=[self.memory.pk]))
        self.assertEqual(response.status_code, 404)

    def test_unauthenticated_user_is_redirected_to_login(self):
        response = self.client.get(reverse("memory_file", args=[self.memory.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_sealed_capsule_file_stays_hidden_until_opening(self):
        self.capsule.status = Capsule.Status.SEALED
        self.capsule.save(update_fields=["status"])
        self.client.force_login(self.owner)
        response = self.client.get(reverse("memory_file", args=[self.memory.pk]))
        self.assertEqual(response.status_code, 404)

    def test_opened_capsule_file_becomes_available(self):
        self.capsule.status = Capsule.Status.SEALED
        self.capsule.opens_at = timezone.now() - timedelta(minutes=1)
        self.capsule.save(update_fields=["status", "opens_at"])
        self.client.force_login(self.owner)
        response = self.client.get(reverse("memory_file", args=[self.memory.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"private-image-bytes")

    def test_deleting_draft_memory_removes_its_file(self):
        stored_name = self.memory.file.name
        self.client.force_login(self.owner)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("memory_delete", args=[self.capsule.pk, self.memory.pk])
            )
        self.assertRedirects(response, reverse("capsule_detail", args=[self.capsule.pk]))
        self.assertFalse(self.storage.exists(stored_name))
        self.assertFalse(Memory.objects.filter(pk=self.memory.pk).exists())


    def test_missing_remote_file_returns_404(self):
        self.memory.file.name = "missing/object.png"
        self.memory.save(update_fields=["file"])
        self.client.force_login(self.owner)
        response = self.client.get(reverse("memory_file", args=[self.memory.pk]))
        self.assertEqual(response.status_code, 404)

    def test_get_cannot_delete_draft_memory(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("memory_delete", args=[self.capsule.pk, self.memory.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Memory.objects.filter(pk=self.memory.pk).exists())

    def test_deleting_draft_capsule_removes_its_files(self):
        stored_name = self.memory.file.name
        self.client.force_login(self.owner)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("capsule_delete", args=[self.capsule.pk]))
        self.assertRedirects(response, reverse("dashboard"))
        self.assertFalse(self.storage.exists(stored_name))
        self.assertFalse(Capsule.objects.filter(pk=self.capsule.pk).exists())

    @override_settings(USE_REMOTE_STORAGE=True)
    @patch("django.db.models.fields.files.FieldFile.open", return_value=__import__("io").BytesIO(b"<svg></svg>"))
    def test_active_content_type_is_downloaded_as_attachment(self, open_mock):
        memory = Memory.objects.create(
            capsule=self.capsule,
            kind=Memory.Kind.PHOTO,
            file="private/active.svg",
        )
        self.client.force_login(self.owner)
        response = self.client.get(reverse("memory_file", args=[memory.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/svg+xml")
        self.assertTrue(response["Content-Disposition"].startswith("attachment;"))


    @override_settings(
        USE_REMOTE_STORAGE=True,
        R2_ACCOUNT_ID="test-account",
        R2_ACCESS_KEY_ID="test-access",
        R2_SECRET_ACCESS_KEY="test-secret",
        R2_BUCKET_NAME="test-bucket",
        SUPABASE_S3_ACCESS_KEY_ID="",
        SUPABASE_S3_SECRET_ACCESS_KEY="",
    )
    def test_authenticated_media_route_reads_through_r2_storage_adapter(self):
        from io import BytesIO
        from .storage import R2PrimarySupabaseFallbackStorage

        primary = Mock()
        primary.exists.return_value = True
        primary.open.return_value = BytesIO(b"r2-backed-private-image")
        self.memory.file.name = "owner/1/private.png"
        self.memory.save(update_fields=["file"])

        field = Memory._meta.get_field("file")
        original_storage = field.storage
        try:
            with patch("capsules.storage.S3Storage", return_value=primary):
                field.storage = R2PrimarySupabaseFallbackStorage()
            self.client.force_login(self.owner)
            response = self.client.get(reverse("memory_file", args=[self.memory.pk]))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                b"".join(response.streaming_content),
                b"r2-backed-private-image",
            )
            primary.exists.assert_called_once_with("owner/1/private.png")
            primary.open.assert_called_once_with("owner/1/private.png", "rb")
            self.assertEqual(response["Cache-Control"], "private, no-store")
        finally:
            field.storage = original_storage


class PendingMediaDeletionCommandTests(TestCase):
    @patch("capsules.media_cleanup.default_storage.delete")
    def test_successful_deletion_removes_queue_entry(self, delete_mock):
        item = PendingMediaDeletion.objects.create(file_name="owner/1/photo.jpg")

        call_command("delete_pending_media")

        delete_mock.assert_called_once_with(item.file_name)
        self.assertFalse(PendingMediaDeletion.objects.filter(pk=item.pk).exists())

    @patch(
        "capsules.media_cleanup.default_storage.delete",
        side_effect=[OSError("storage unavailable"), None],
    )
    def test_failed_deletion_is_retained_and_later_retry_clears_entry(self, delete_mock):
        item = PendingMediaDeletion.objects.create(file_name="owner/1/audio.mp3")

        call_command("delete_pending_media")

        item.refresh_from_db()
        self.assertEqual(item.attempts, 1)
        self.assertEqual(item.last_error, "OSError")
        self.assertTrue(PendingMediaDeletion.objects.filter(pk=item.pk).exists())

        call_command("delete_pending_media")

        self.assertEqual(delete_mock.call_count, 2)
        self.assertFalse(PendingMediaDeletion.objects.filter(pk=item.pk).exists())


class ReleaseUxRegressionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="pending-release",
            email="pending-release@example.com",
            password="Strong-pass-123",
            is_active=False,
        )

    def test_pending_account_with_correct_password_gets_verification_guidance(self):
        response = self.client.post(reverse("login"), {
            "username": "pending-release",
            "password": "Strong-pass-123",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This account has not been verified yet.")
        self.assertContains(response, reverse("resend_verification"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_wrong_password_does_not_reveal_pending_account_status(self):
        response = self.client.post(reverse("login"), {
            "username": "pending-release",
            "password": "incorrect-password",
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "This account has not been verified yet.")

    def test_capsule_form_has_local_minimum_and_timezone_help(self):
        user = User.objects.create_user(username="time-owner", password="Strong-pass-123")
        self.client.force_login(user)
        response = self.client.get(reverse("capsule_create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "device's local timezone")
        self.assertTrue(response.context["form"]["opens_at"].field.widget.attrs.get("min"))

    def test_capsule_creation_explains_three_steps(self):
        user = User.objects.create_user(username="progress-owner", password="Strong-pass-123")
        self.client.force_login(user)
        response = self.client.get(reverse("capsule_create"))
        self.assertContains(response, "1. Details")
        self.assertContains(response, "2. Add memories")
        self.assertContains(response, "3. Seal")

    def test_sealed_capsule_hides_cover_message_until_opening(self):
        owner = User.objects.create_user(username="sealed-owner", password="Strong-pass-123")
        capsule = Capsule.objects.create(
            owner=owner,
            title="Future note",
            message="This is the cover message.",
            opens_at=timezone.now() + timedelta(days=2),
            status=Capsule.Status.SEALED,
        )
        self.client.force_login(owner)
        response = self.client.get(reverse("capsule_detail", args=[capsule.pk]))
        self.assertNotContains(response, "This is the cover message.")
        self.assertContains(response, "The contents stay private until then.")

    @override_settings(DEBUG=False)
    def test_not_found_page_uses_branded_template(self):
        response = self.client.get("/this-page-does-not-exist/")
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "errors/404.html")


class FeedbackPresentationContractTests(TestCase):
    def test_500_template_renders_without_request_or_user_context(self):
        html = render_to_string("errors/500.html")
        self.assertIn("Something went wrong", html)
        self.assertIn('href="/"', html)
        self.assertNotIn("base.html", html)

    def test_duplicate_email_is_rendered_as_a_field_error(self):
        User.objects.create_user(
            username="existing-email",
            email="taken@example.com",
            password="Strong-pass-123",
        )
        response = self.client.post(reverse("signup"), {
            "username": "new-account",
            "email": "TAKEN@example.com",
            "password1": "Another-Strong-123",
            "password2": "Another-Strong-123",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "An account with this email already exists.")
        self.assertContains(response, 'class="errorlist"')

    def test_error_messages_are_announced_as_alerts(self):
        user = User.objects.create_user(
            username="feedback-owner",
            password="Strong-pass-123",
        )
        self.client.force_login(user)
        response = self.client.post(
            reverse("account_delete"),
            {"password": "incorrect-password"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response,
            "Password incorrect. Your account was not deleted.",
            status_code=400,
        )
        self.assertContains(response, 'role="alert"', status_code=400)

class CapsuleLifecycleAtomicityTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="lifecycle-owner",
            password="Strong-pass-123",
        )
        self.capsule = Capsule.objects.create(
            owner=self.owner,
            title="Lifecycle capsule",
            opens_at=timezone.now() + timedelta(days=2),
            status=Capsule.Status.DRAFT,
        )
        self.client.force_login(self.owner)

    def test_sealing_requires_at_least_one_memory(self):
        response = self.client.post(reverse("capsule_seal", args=[self.capsule.pk]))
        self.assertRedirects(response, reverse("capsule_detail", args=[self.capsule.pk]))
        self.capsule.refresh_from_db()
        self.assertEqual(self.capsule.status, Capsule.Status.DRAFT)
        self.assertIsNone(self.capsule.sealed_at)

    def test_sealing_sets_status_and_timestamp_once(self):
        Memory.objects.create(capsule=self.capsule, kind=Memory.Kind.NOTE, body="A note")
        response = self.client.post(reverse("capsule_seal", args=[self.capsule.pk]))
        self.assertRedirects(response, reverse("capsule_detail", args=[self.capsule.pk]))
        self.capsule.refresh_from_db()
        self.assertEqual(self.capsule.status, Capsule.Status.SEALED)
        first_sealed_at = self.capsule.sealed_at
        self.assertIsNotNone(first_sealed_at)

        self.client.post(reverse("capsule_seal", args=[self.capsule.pk]))
        self.capsule.refresh_from_db()
        self.assertEqual(self.capsule.sealed_at, first_sealed_at)

    def test_capsule_with_past_opening_time_cannot_be_sealed(self):
        Memory.objects.create(capsule=self.capsule, kind=Memory.Kind.NOTE, body="A note")
        Capsule.objects.filter(pk=self.capsule.pk).update(
            opens_at=timezone.now() - timedelta(minutes=1)
        )
        response = self.client.post(reverse("capsule_seal", args=[self.capsule.pk]))
        self.assertRedirects(response, reverse("capsule_detail", args=[self.capsule.pk]))
        self.capsule.refresh_from_db()
        self.assertEqual(self.capsule.status, Capsule.Status.DRAFT)
        self.assertIsNone(self.capsule.sealed_at)

    def test_memory_cannot_be_added_to_a_sealed_capsule(self):
        self.capsule.status = Capsule.Status.SEALED
        self.capsule.sealed_at = timezone.now()
        self.capsule.save(update_fields=["status", "sealed_at"])

        response = self.client.post(
            reverse("memory_create", args=[self.capsule.pk]),
            {"kind": "note", "title": "Too late", "body": "Must remain unchanged."},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Memory.objects.filter(capsule=self.capsule).exists())




class DurableMediaDeletionTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="durable-delete-owner",
            password="Strong-pass-123",
        )
        self.capsule = Capsule.objects.create(
            owner=self.owner,
            title="Deletion test",
            opens_at=timezone.now() + timedelta(days=2),
            status=Capsule.Status.DRAFT,
        )
        self.client.force_login(self.owner)

    @patch(
        "capsules.media_cleanup.default_storage.delete",
        side_effect=OSError("remote storage unavailable"),
    )
    def test_memory_record_is_removed_and_failed_file_deletion_is_queued(self, delete_mock):
        memory = Memory.objects.create(
            capsule=self.capsule,
            kind=Memory.Kind.PHOTO,
            file="durable-delete/photo.jpg",
        )

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("memory_delete", args=[self.capsule.pk, memory.pk])
            )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Memory.objects.filter(pk=memory.pk).exists())
        item = PendingMediaDeletion.objects.get(file_name="durable-delete/photo.jpg")
        self.assertEqual(item.attempts, 1)
        self.assertEqual(item.last_error, "OSError")
        delete_mock.assert_called_once_with("durable-delete/photo.jpg")

    @patch(
        "capsules.media_cleanup.default_storage.delete",
        side_effect=OSError("remote storage unavailable"),
    )
    def test_capsule_deletion_queues_every_file_when_storage_is_unavailable(self, delete_mock):
        first = Memory.objects.create(
            capsule=self.capsule,
            kind=Memory.Kind.PHOTO,
            file="durable-delete/first.jpg",
        )
        second = Memory.objects.create(
            capsule=self.capsule,
            kind=Memory.Kind.AUDIO,
            file="durable-delete/second.mp3",
        )

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("capsule_delete", args=[self.capsule.pk]))

        self.assertRedirects(response, reverse("dashboard"))
        self.assertFalse(Capsule.objects.filter(pk=self.capsule.pk).exists())
        self.assertFalse(Memory.objects.filter(pk__in=[first.pk, second.pk]).exists())
        self.assertSetEqual(
            set(PendingMediaDeletion.objects.values_list("file_name", flat=True)),
            {"durable-delete/first.jpg", "durable-delete/second.mp3"},
        )
        self.assertEqual(delete_mock.call_count, 2)

    @patch("capsules.media_cleanup.default_storage.delete")
    def test_successful_deletion_clears_its_queue_entry(self, delete_mock):
        memory = Memory.objects.create(
            capsule=self.capsule,
            kind=Memory.Kind.PHOTO,
            file="durable-delete/success.jpg",
        )

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("memory_delete", args=[self.capsule.pk, memory.pk])
            )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(PendingMediaDeletion.objects.filter(
            file_name="durable-delete/success.jpg"
        ).exists())
        delete_mock.assert_called_once_with("durable-delete/success.jpg")



class RemoteStorageDeletionTests(TestCase):
    def test_fallback_bucket_is_attempted_even_when_primary_delete_fails(self):
        from .storage import R2PrimarySupabaseFallbackStorage

        storage = R2PrimarySupabaseFallbackStorage.__new__(R2PrimarySupabaseFallbackStorage)
        storage.primary = Mock()
        storage.fallback = Mock()
        storage.primary.delete.side_effect = OSError("R2 unavailable")

        with self.assertRaises(OSError):
            storage.delete("owner/capsule/photo.jpg")

        storage.primary.delete.assert_called_once_with("owner/capsule/photo.jpg")
        storage.fallback.delete.assert_called_once_with("owner/capsule/photo.jpg")

    def test_primary_bucket_is_deleted_even_when_fallback_delete_fails(self):
        from .storage import R2PrimarySupabaseFallbackStorage

        storage = R2PrimarySupabaseFallbackStorage.__new__(R2PrimarySupabaseFallbackStorage)
        storage.primary = Mock()
        storage.fallback = Mock()
        storage.fallback.delete.side_effect = OSError("Supabase unavailable")

        with self.assertRaises(OSError):
            storage.delete("owner/capsule/photo.jpg")

        storage.primary.delete.assert_called_once_with("owner/capsule/photo.jpg")
        storage.fallback.delete.assert_called_once_with("owner/capsule/photo.jpg")


class MemoryUniverseVisibilityTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="universe-owner",
            password="Strong-pass-123",
        )
        self.other = User.objects.create_user(
            username="universe-other",
            password="Strong-pass-123",
        )
        self.client.force_login(self.owner)

    def test_universe_shows_drafts_and_opened_capsules_only(self):
        now = timezone.now()
        draft = Capsule.objects.create(
            owner=self.owner,
            title="Draft",
            opens_at=now + timedelta(days=2),
            status=Capsule.Status.DRAFT,
        )
        sealed_future = Capsule.objects.create(
            owner=self.owner,
            title="Still sealed",
            opens_at=now + timedelta(days=2),
            status=Capsule.Status.SEALED,
        )
        opened = Capsule.objects.create(
            owner=self.owner,
            title="Opened",
            opens_at=now - timedelta(minutes=1),
            status=Capsule.Status.SEALED,
        )
        for capsule, title in (
            (draft, "Draft memory"),
            (sealed_future, "Private memory"),
            (opened, "Opened memory"),
        ):
            Memory.objects.create(
                capsule=capsule,
                kind=Memory.Kind.NOTE,
                title=title,
                body=title,
            )

        response = self.client.get(reverse("universe"))

        self.assertEqual(response.status_code, 200)
        memories = list(response.context["memories"])
        self.assertSetEqual(
            {memory.title for memory in memories},
            {"Draft memory", "Opened memory"},
        )

    def test_universe_never_includes_another_users_memories(self):
        capsule = Capsule.objects.create(
            owner=self.other,
            title="Another user's capsule",
            opens_at=timezone.now() - timedelta(days=1),
            status=Capsule.Status.SEALED,
        )
        Memory.objects.create(
            capsule=capsule,
            kind=Memory.Kind.NOTE,
            title="Not yours",
            body="Private",
        )

        response = self.client.get(reverse("universe"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["memories"]), [])


class RemoteStorageReadFallbackTests(TestCase):
    def setUp(self):
        from .storage import R2PrimarySupabaseFallbackStorage

        self.storage = R2PrimarySupabaseFallbackStorage.__new__(R2PrimarySupabaseFallbackStorage)
        self.storage.primary = Mock()
        self.storage.fallback = Mock()

    def test_legacy_bucket_is_used_when_primary_object_is_absent(self):
        self.storage.primary.exists.return_value = False
        self.storage.fallback.exists.return_value = True
        self.storage.fallback.open.return_value = b"legacy"

        result = self.storage._open("owner/capsule/photo.jpg")

        self.assertEqual(result, b"legacy")
        self.storage.primary.open.assert_not_called()
        self.storage.fallback.open.assert_called_once_with("owner/capsule/photo.jpg", "rb")

    def test_legacy_bucket_is_used_when_primary_storage_is_unavailable(self):
        self.storage.primary.exists.side_effect = OSError("R2 unavailable")
        self.storage.fallback.exists.return_value = True
        self.storage.fallback.open.return_value = b"legacy"

        result = self.storage._open("owner/capsule/photo.jpg")

        self.assertEqual(result, b"legacy")
        self.storage.fallback.open.assert_called_once_with("owner/capsule/photo.jpg", "rb")

    def test_primary_object_is_preferred_when_available(self):
        self.storage.primary.exists.return_value = True
        self.storage.primary.open.return_value = b"primary"

        result = self.storage._open("owner/capsule/photo.jpg")

        self.assertEqual(result, b"primary")
        self.storage.fallback.exists.assert_not_called()

    def test_primary_error_is_preserved_when_fallback_also_fails(self):
        self.storage.primary.exists.side_effect = OSError("R2 unavailable")
        self.storage.fallback.exists.side_effect = OSError("Supabase unavailable")

        with self.assertRaisesRegex(OSError, "R2 unavailable"):
            self.storage._open("owner/capsule/photo.jpg")


class MediaCleanupCommandObservabilityTests(TestCase):
    @patch(
        "capsules.media_cleanup.default_storage.delete",
        side_effect=OSError("storage unavailable"),
    )
    def test_fail_on_errors_returns_nonzero_when_deletion_remains_queued(self, delete_mock):
        from django.core.management.base import CommandError

        item = PendingMediaDeletion.objects.create(file_name="monitoring/pending.jpg")

        with self.assertRaisesRegex(CommandError, "remain queued"):
            call_command("delete_pending_media", fail_on_errors=True)

        item.refresh_from_db()
        self.assertEqual(item.attempts, 1)
        self.assertEqual(item.last_error, "OSError")
        delete_mock.assert_called_once_with(item.file_name)

    def test_invalid_limit_is_a_command_error(self):
        from django.core.management.base import CommandError

        with self.assertRaisesRegex(CommandError, "--limit must be at least 1"):
            call_command("delete_pending_media", limit=0)


class AuthenticationLifecycleRegressionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="complete-reset-user",
            email="complete-reset@example.com",
            password="Old-Strong-123",
        )

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_link_completes_and_new_password_authenticates(self):
        response = self.client.post(
            reverse("password_reset"),
            {"email": self.user.email},
        )
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

        reset_path = mail.outbox[0].body.split("http://testserver", 1)[1].split()[0]
        confirm = self.client.get(reset_path, follow=True)
        self.assertEqual(confirm.status_code, 200)
        self.assertContains(confirm, "Save new password")
        confirm_path = confirm.request["PATH_INFO"]

        response = self.client.post(confirm_path, {
            "new_password1": "New-Strong-456",
            "new_password2": "New-Strong-456",
        })
        self.assertRedirects(response, reverse("password_reset_complete"))
        self.assertTrue(self.client.login(
            username="complete-reset-user",
            password="New-Strong-456",
        ))

    def test_invalid_password_reset_token_is_not_accepted(self):
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        response = self.client.get(
            reverse("password_reset_confirm", kwargs={
                "uidb64": uid,
                "token": "invalid-token",
            })
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "invalid or has expired")
        self.assertNotContains(response, "Save new password")

    def test_login_preserves_valid_next_destination(self):
        response = self.client.post(
            reverse("login") + "?next=/archive/",
            {"username": self.user.username, "password": "Old-Strong-123"},
        )
        self.assertRedirects(response, "/archive/")

    def test_account_deletion_rejects_get_without_mutating_account(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("account_delete"))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())


class LandingAccessibilityRegressionTests(TestCase):
    def test_homepage_uses_native_envelope_button_with_explicit_state(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<button class="envelope envelope-hero" type="button"', html=False)
        self.assertContains(response, 'aria-controls="hero-letter"', html=False)
        self.assertContains(response, 'aria-expanded="false"', html=False)
        self.assertContains(response, 'id="hero-letter"', html=False)

    def test_homepage_exposes_one_primary_heading_and_section_headings(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, "<h1", html=False)
        self.assertContains(response, "<h2", html=False)
        self.assertContains(response, "<h3", html=False)


class LandingDecorativeAccessibilityTests(TestCase):
    def test_decorative_hero_note_chips_are_hidden_from_assistive_technology(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, 'class="float float-note note-a" aria-hidden="true"', html=False)
        self.assertContains(response, 'class="float float-note note-b" aria-hidden="true"', html=False)
        self.assertContains(response, 'class="star star-one" aria-hidden="true"', html=False)
        self.assertContains(response, 'class="star star-two" aria-hidden="true"', html=False)


class LandingPerformanceRegressionTests(TestCase):
    def test_homepage_does_not_eagerly_load_webgl_libraries(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "three@0.134.0/build/three.min.js")
        self.assertNotContains(response, "vanta@0.5.24/dist/vanta.fog.min.js")
        self.assertContains(response, 'id="vanta-scene" aria-hidden="true"', html=False)


class FinalReleaseRegressionTests(TestCase):
    @patch("capsules.media_cleanup.default_storage.delete")
    def test_duplicate_media_deletion_requests_are_idempotent(self, delete_mock):
        from capsules.media_cleanup import schedule_media_deletion

        with self.captureOnCommitCallbacks(execute=True):
            schedule_media_deletion("release-check/shared-object.jpg")
            schedule_media_deletion("release-check/shared-object.jpg")

        self.assertFalse(
            PendingMediaDeletion.objects.filter(
                file_name="release-check/shared-object.jpg"
            ).exists()
        )
        delete_mock.assert_called_once_with("release-check/shared-object.jpg")

    @patch("capsules.views.connection.ensure_connection")
    def test_health_endpoint_returns_503_when_database_connection_fails(self, ensure_mock):
        from django.db import DatabaseError

        ensure_mock.side_effect = DatabaseError("database unavailable")
        response = self.client.get(reverse("health_check"))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.content, b"unavailable")


class AuthenticationRateLimitTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def test_login_is_throttled_after_ten_attempts(self):
        for _ in range(10):
            response = self.client.post(reverse("login"), {"username": "missing", "password": "wrong"})
            self.assertNotEqual(response.status_code, 429)
        response = self.client.post(reverse("login"), {"username": "missing", "password": "wrong"})
        self.assertEqual(response.status_code, 429)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_is_throttled_after_five_requests(self):
        for _ in range(5):
            response = self.client.post(reverse("password_reset"), {"email": "unknown@example.com"})
            self.assertNotEqual(response.status_code, 429)
        response = self.client.post(reverse("password_reset"), {"email": "unknown@example.com"})
        self.assertEqual(response.status_code, 429)

    def test_login_has_an_independent_per_ip_limit(self):
        for index in range(30):
            response = self.client.post(
                reverse("login"),
                {"username": "different-user-{}".format(index), "password": "wrong"},
            )
            self.assertNotEqual(response.status_code, 429)
        response = self.client.post(
            reverse("login"),
            {"username": "another-user", "password": "wrong"},
        )
        self.assertEqual(response.status_code, 429)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_has_an_independent_per_ip_limit(self):
        for index in range(20):
            response = self.client.post(
                reverse("password_reset"),
                {"email": "different-{}@example.com".format(index)},
            )
            self.assertNotEqual(response.status_code, 429)
        response = self.client.post(
            reverse("password_reset"),
            {"email": "another@example.com"},
        )
        self.assertEqual(response.status_code, 429)

    def test_verification_resend_has_an_independent_per_ip_limit(self):
        for index in range(10):
            response = self.client.post(
                reverse("resend_verification"),
                {"email": "different-{}@example.com".format(index)},
            )
            self.assertEqual(response.status_code, 302)
        response = self.client.post(
            reverse("resend_verification"),
            {"email": "another@example.com"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "If an unverified account uses that address")

    def test_verification_resend_is_throttled_without_disclosing_account_state(self):
        for _ in range(3):
            response = self.client.post(reverse("resend_verification"), {"email": "unknown@example.com"})
            self.assertEqual(response.status_code, 302)
        response = self.client.post(reverse("resend_verification"), {"email": "unknown@example.com"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "If an unverified account uses that address")


class AuditTwoTemplateRegressionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="audit-two-user",
            password="Strong-pass-123",
        )
        self.client.force_login(self.user)

    def test_password_change_uses_branded_template(self):
        response = self.client.get(reverse("password_change"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "registration/password_change_form.html")
        self.assertContains(response, "Update password")

    def test_password_change_done_uses_branded_template(self):
        response = self.client.get(reverse("password_change_done"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "registration/password_change_done.html")

    def test_capsule_message_is_inside_hidden_reveal_content(self):
        capsule = Capsule.objects.create(
            owner=self.user,
            title="Reveal message",
            message="Only reveal this later",
            opens_at=timezone.now() - timedelta(minutes=1),
            status=Capsule.Status.SEALED,
        )
        response = self.client.get(reverse("capsule_detail", args=[capsule.pk]))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        hidden_start = html.index('id="capsule-memories"')
        hidden_end = html.index("</div>", hidden_start)
        self.assertIn("Only reveal this later", html[hidden_start:hidden_end])
        self.assertNotIn("Only reveal this later", html[:hidden_start])

class StorageReadFailoverRegressionTests(TestCase):
    def setUp(self):
        from .storage import R2PrimarySupabaseFallbackStorage

        self.storage = R2PrimarySupabaseFallbackStorage.__new__(R2PrimarySupabaseFallbackStorage)
        self.storage.primary = Mock()
        self.storage.fallback = Mock()

    def test_size_falls_back_when_primary_object_exists_but_size_fails(self):
        self.storage.primary.exists.return_value = True
        self.storage.primary.size.side_effect = OSError("R2 unavailable")
        self.storage.fallback.exists.return_value = True
        self.storage.fallback.size.return_value = 123

        self.assertEqual(self.storage.size("legacy/object.mp3"), 123)
        self.storage.fallback.size.assert_called_once_with("legacy/object.mp3")

    def test_url_falls_back_when_primary_is_unavailable(self):
        self.storage.primary.exists.side_effect = OSError("R2 unavailable")
        self.storage.fallback.exists.return_value = True
        self.storage.fallback.url.return_value = "https://fallback.example/object"

        self.assertEqual(
            self.storage.url("legacy/object.mp3"),
            "https://fallback.example/object",
        )
        self.storage.fallback.url.assert_called_once_with("legacy/object.mp3")

    def test_exists_checks_fallback_when_primary_is_unavailable(self):
        self.storage.primary.exists.side_effect = OSError("R2 unavailable")
        self.storage.fallback.exists.return_value = True

        self.assertTrue(self.storage.exists("legacy/object.mp3"))

    def test_exists_preserves_provider_error_when_all_backends_fail(self):
        self.storage.primary.exists.side_effect = OSError("R2 unavailable")
        self.storage.fallback.exists.side_effect = OSError("Supabase unavailable")

        with self.assertRaisesRegex(OSError, "R2 unavailable"):
            self.storage.exists("legacy/object.mp3")


class MalformedUploadRegressionTests(TestCase):
    def test_photo_with_jpeg_extension_but_invalid_contents_is_rejected(self):
        upload = SimpleUploadedFile(
            "not-an-image.jpg",
            b"this is not a jpeg image",
            content_type="image/jpeg",
        )
        form = MemoryForm(data={"kind": "photo"}, files={"file": upload})
        self.assertFalse(form.is_valid())
        self.assertIn("file", form.errors)

    def test_audio_with_mp3_extension_but_invalid_contents_is_rejected(self):
        upload = SimpleUploadedFile(
            "not-audio.mp3",
            b"plain text pretending to be audio",
            content_type="audio/mpeg",
        )
        form = MemoryForm(data={"kind": "audio"}, files={"file": upload})
        self.assertFalse(form.is_valid())
        self.assertIn("file", form.errors)

    def test_video_with_mp4_extension_but_invalid_contents_is_rejected(self):
        upload = SimpleUploadedFile(
            "not-video.mp4",
            b"plain text pretending to be video",
            content_type="video/mp4",
        )
        form = MemoryForm(data={"kind": "video"}, files={"file": upload})
        self.assertFalse(form.is_valid())
        self.assertIn("file", form.errors)




class DurableNotificationOutboxTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="outbox-owner",
            email="outbox@example.com",
            password="Strong-pass-123",
        )

    def test_duplicate_runs_keep_one_event_per_capsule_and_type(self):
        capsule = Capsule.objects.create(
            owner=self.user, title="One event", status=Capsule.Status.SEALED,
            opens_at=timezone.now() - timedelta(minutes=1),
        )
        call_command("send_capsule_notifications", stdout=None)
        call_command("send_capsule_notifications", stdout=None)
        self.assertEqual(
            CapsuleNotification.objects.filter(
                capsule=capsule,
                notification_type=CapsuleNotification.Type.CAPSULE_READY,
            ).count(), 1,
        )

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_failed_delivery_waits_for_backoff_before_retry(self):
        capsule = Capsule.objects.create(
            owner=self.user, title="Backoff", status=Capsule.Status.SEALED,
            opens_at=timezone.now() - timedelta(minutes=1),
        )
        with patch(
            "capsules.management.commands.send_capsule_notifications.send_mail",
            side_effect=OSError("provider unavailable"),
        ):
            from django.core.management.base import CommandError
            with self.assertRaises(CommandError):
                call_command("send_capsule_notifications")
        call_command("send_capsule_notifications")
        item = CapsuleNotification.objects.get(capsule=capsule)
        self.assertEqual(item.attempts, 1)
        self.assertEqual(item.status, CapsuleNotification.Status.PENDING)
        self.assertEqual(mail.outbox, [])

    def test_stale_sending_event_is_reclaimed_after_worker_crash(self):
        capsule = Capsule.objects.create(
            owner=self.user, title="Worker restart", status=Capsule.Status.SEALED,
            opens_at=timezone.now() - timedelta(minutes=1),
        )
        item = CapsuleNotification.objects.create(
            capsule=capsule,
            notification_type=CapsuleNotification.Type.CAPSULE_READY,
            status=CapsuleNotification.Status.SENDING,
            locked_at=timezone.now() - timedelta(minutes=20),
            attempts=1,
        )
        call_command("send_capsule_notifications", stdout=None)
        item.refresh_from_db()
        self.assertEqual(item.status, CapsuleNotification.Status.SENT)
        self.assertEqual(item.attempts, 2)

    def test_inactive_owner_cancels_pending_event(self):
        capsule = Capsule.objects.create(
            owner=self.user, title="Inactive owner", status=Capsule.Status.SEALED,
            opens_at=timezone.now() - timedelta(minutes=1),
        )
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        item = CapsuleNotification.objects.create(
            capsule=capsule,
            notification_type=CapsuleNotification.Type.CAPSULE_READY,
        )
        call_command("send_capsule_notifications", stdout=None)
        item.refresh_from_db()
        self.assertEqual(item.status, CapsuleNotification.Status.CANCELLED)


class MediaDeletionClaimTests(TestCase):
    def test_active_claim_prevents_a_second_worker_from_deleting_same_object(self):
        from capsules.media_cleanup import attempt_media_deletion
        item = PendingMediaDeletion.objects.create(
            file_name="claims/active.jpg",
            status=PendingMediaDeletion.Status.PROCESSING,
            locked_at=timezone.now(),
        )
        with patch("capsules.media_cleanup.default_storage.delete") as delete_mock:
            self.assertIsNone(attempt_media_deletion(item.pk))
        delete_mock.assert_not_called()
        item.refresh_from_db()
        self.assertEqual(item.status, PendingMediaDeletion.Status.PROCESSING)
        self.assertEqual(item.attempts, 0)

    def test_stale_claim_is_recovered_after_worker_crash(self):
        from capsules.media_cleanup import attempt_media_deletion
        item = PendingMediaDeletion.objects.create(
            file_name="claims/stale.jpg",
            status=PendingMediaDeletion.Status.PROCESSING,
            locked_at=timezone.now() - timedelta(minutes=20),
            attempts=1,
        )
        with patch("capsules.media_cleanup.default_storage.delete") as delete_mock:
            self.assertTrue(attempt_media_deletion(item.pk))
        delete_mock.assert_called_once_with(item.file_name)
        self.assertFalse(PendingMediaDeletion.objects.filter(pk=item.pk).exists())
        delete_mock.assert_called_once_with("claims/stale.jpg")

    def test_storage_failure_releases_claim_and_records_failure(self):
        from capsules.media_cleanup import attempt_media_deletion
        item = PendingMediaDeletion.objects.create(file_name="claims/retry.jpg")
        with patch(
            "capsules.media_cleanup.default_storage.delete",
            side_effect=OSError("storage unavailable"),
        ):
            self.assertFalse(attempt_media_deletion(item.pk))
        item.refresh_from_db()
        self.assertEqual(item.status, PendingMediaDeletion.Status.PENDING)
        self.assertIsNone(item.locked_at)
        self.assertEqual(item.attempts, 1)
        self.assertEqual(item.last_error, "OSError")


class AccountDeletionConsistencyTests(TestCase):
    def test_account_deletion_queues_media_before_cascading_user_records(self):
        from django.test import override_settings

        user = User.objects.create_user(
            username="delete-with-media",
            password="Strong-pass-123",
        )
        capsule = Capsule.objects.create(
            owner=user,
            title="Delete me",
            status=Capsule.Status.DRAFT,
            opens_at=timezone.now() + timedelta(days=2),
        )
        Memory.objects.create(
            capsule=capsule,
            kind=Memory.Kind.PHOTO,
            file="private/delete-me/photo.jpg",
        )
        self.client.force_login(user)

        with patch("capsules.views.schedule_media_deletion") as schedule:
            response = self.client.post(
                reverse("account_delete"),
                {"password": "Strong-pass-123"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(pk=user.pk).exists())
        schedule.assert_called_once_with("private/delete-me/photo.jpg")
        self.assertNotIn("_auth_user_id", self.client.session)


class CapsuleLifecycleDeletionRaceTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="lifecycle-delete-race",
            password="Strong-pass-123",
        )
        self.capsule = Capsule.objects.create(
            owner=self.owner,
            title="Lifecycle race",
            opens_at=timezone.now() + timedelta(days=2),
            status=Capsule.Status.DRAFT,
        )
        self.client.force_login(self.owner)

    def test_memory_delete_rechecks_capsule_state_under_lock(self):
        memory = Memory.objects.create(
            capsule=self.capsule,
            kind=Memory.Kind.NOTE,
            body="Keep after sealing",
        )
        Capsule.objects.filter(pk=self.capsule.pk).update(status=Capsule.Status.SEALED)
        response = self.client.post(
            reverse("memory_delete", args=[self.capsule.pk, memory.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Memory.objects.filter(pk=memory.pk).exists())

    def test_capsule_delete_rechecks_capsule_state_under_lock(self):
        Capsule.objects.filter(pk=self.capsule.pk).update(status=Capsule.Status.SEALED)
        response = self.client.post(reverse("capsule_delete", args=[self.capsule.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Capsule.objects.filter(pk=self.capsule.pk).exists())


class DatabaseRateLimitTests(TestCase):
    def test_counter_persists_and_enforces_limit(self):
        from capsules.models import RateLimitBucket
        from capsules.rate_limits import is_rate_limited

        self.assertFalse(is_rate_limited("test-scope", "same-client", 2, 60))
        self.assertFalse(is_rate_limited("test-scope", "same-client", 2, 60))
        self.assertTrue(is_rate_limited("test-scope", "same-client", 2, 60))
        bucket = RateLimitBucket.objects.get(scope="test-scope")
        self.assertEqual(bucket.count, 3)
        self.assertEqual(len(bucket.identity_hash), 64)

    def test_rate_limit_identities_and_scopes_are_isolated(self):
        from capsules.rate_limits import is_rate_limited

        # Each identity and scope gets its own independent counter.
        self.assertFalse(is_rate_limited("login", "client-a", 1, 60))
        self.assertFalse(is_rate_limited("login", "client-b", 1, 60))
        self.assertFalse(is_rate_limited("signup", "client-a", 1, 60))
        self.assertTrue(is_rate_limited("login", "client-a", 1, 60))
        self.assertTrue(is_rate_limited("login", "client-b", 1, 60))

    def test_expired_bucket_starts_a_new_window(self):
        from capsules.models import RateLimitBucket
        from capsules.rate_limits import is_rate_limited

        self.assertFalse(is_rate_limited("login", "client-a", 1, 60))
        bucket = RateLimitBucket.objects.get(scope="login")
        bucket.expires_at = timezone.now() - timedelta(seconds=1)
        bucket.save(update_fields=["expires_at"])
        self.assertFalse(is_rate_limited("login", "client-a", 1, 60))
        bucket.refresh_from_db()
        self.assertEqual(bucket.count, 1)
        self.assertGreater(bucket.expires_at, timezone.now())

    def test_invalid_rate_limit_configuration_is_rejected(self):
        from capsules.rate_limits import is_rate_limited

        with self.assertRaises(ValueError):
            is_rate_limited("login", "client-a", 0, 60)
class CapsuleTimezoneSchedulingTests(TestCase):
    def test_opening_datetime_is_interpreted_in_submitted_iana_timezone(self):
        form = CapsuleForm(data={
            "title": "Timezone test",
            "recipient": "",
            "message": "",
            "opens_at": "2030-06-15T12:00",
            "timezone_name": "America/Los_Angeles",
        })
        self.assertTrue(form.is_valid(), form.errors)
        value = form.cleaned_data["opens_at"]
        self.assertEqual(value.utcoffset(), timedelta(hours=-7))
        self.assertEqual(value.astimezone(__import__("datetime").timezone.utc).hour, 19)

    def test_invalid_timezone_is_rejected(self):
        form = CapsuleForm(data={
            "title": "Invalid timezone",
            "recipient": "",
            "message": "",
            "opens_at": "2030-06-15T12:00",
            "timezone_name": "Not/A_Real_Zone",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("opens_at", form.errors)

    def test_missing_timezone_falls_back_to_ist_for_no_javascript_clients(self):
        form = CapsuleForm(data={
            "title": "Fallback timezone",
            "recipient": "",
            "message": "",
            "opens_at": "2030-06-15T12:00",
        })
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["opens_at"].utcoffset(), timedelta(hours=5, minutes=30))


class SecurityHeaderTests(TestCase):
    def test_public_pages_receive_content_security_and_permissions_policies(self):
        response = self.client.get(reverse("home"))
        self.assertIn("default-src 'self'", response["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", response["Content-Security-Policy"])
        self.assertEqual(
            response["Permissions-Policy"],
            "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
        )

    def test_expired_rate_limit_cleanup_removes_only_expired_buckets(self):
        from capsules.models import RateLimitBucket

        expired = RateLimitBucket.objects.create(
            scope="login",
            identity_hash="a" * 64,
            count=4,
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        active = RateLimitBucket.objects.create(
            scope="login",
            identity_hash="b" * 64,
            count=1,
            expires_at=timezone.now() + timedelta(minutes=1),
        )
        call_command("prune_rate_limits")
        self.assertFalse(RateLimitBucket.objects.filter(pk=expired.pk).exists())
        self.assertTrue(RateLimitBucket.objects.filter(pk=active.pk).exists())


class CapsuleEndToEndJourneyTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="journey-owner",
            password="Strong-pass-123",
        )
        self.client.force_login(self.owner)

    def test_capsule_creation_memory_sealing_and_reveal_journey(self):
        opens_at = (timezone.localtime(timezone.now()) + timedelta(days=2)).strftime(
            "%Y-%m-%dT%H:%M"
        )
        response = self.client.post(
            reverse("capsule_create"),
            {
                "title": "A note to my future self",
                "recipient": "Future me",
                "message": "Read this when the time is right.",
                "opens_at": opens_at,
                "timezone_name": "Asia/Kolkata",
            },
        )
        self.assertEqual(response.status_code, 302)
        capsule = Capsule.objects.get(owner=self.owner, title="A note to my future self")

        response = self.client.post(
            reverse("memory_create", args=[capsule.pk]),
            {
                "kind": Memory.Kind.LETTER,
                "title": "A reminder",
                "body": "Keep going. You made it here.",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(capsule.memories.filter(body="Keep going. You made it here.").exists())

        response = self.client.post(reverse("capsule_seal", args=[capsule.pk]))
        self.assertEqual(response.status_code, 302)
        capsule.refresh_from_db()
        self.assertEqual(capsule.status, Capsule.Status.SEALED)
        self.assertIsNotNone(capsule.sealed_at)

        response = self.client.get(reverse("capsule_detail", args=[capsule.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Keep going. You made it here.")

        Capsule.objects.filter(pk=capsule.pk).update(
            opens_at=timezone.now() - timedelta(minutes=1)
        )
        response = self.client.get(reverse("capsule_detail", args=[capsule.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Keep going. You made it here.")
        capsule.refresh_from_db()
        self.assertTrue(capsule.is_open)


class BrevoEmailSmokeCommandTests(TestCase):
    @override_settings(
        EMAIL_BACKEND="anymail.backends.brevo.EmailBackend",
        ANYMAIL={"BREVO_API_KEY": "test-key"},
        DEFAULT_FROM_EMAIL="no-reply@example.com",
    )
    @patch("capsules.management.commands.send_email_smoke.send_mail", return_value=1)
    def test_sends_one_explicit_message_and_reports_provider_acceptance(self, send_mail_mock):
        from io import StringIO

        output = StringIO()
        call_command("send_email_smoke", "--to", "operator@example.com", stdout=output)

        send_mail_mock.assert_called_once()
        self.assertEqual(
            send_mail_mock.call_args.kwargs["recipient_list"], ["operator@example.com"]
        )
        self.assertEqual(send_mail_mock.call_args.kwargs["fail_silently"], False)
        self.assertIn("Brevo accepted one test message", output.getvalue())
        self.assertNotIn("operator@example.com", output.getvalue())
        self.assertIn("does not prove inbox delivery", output.getvalue())

    @override_settings(
        EMAIL_BACKEND="anymail.backends.brevo.EmailBackend",
        ANYMAIL={"BREVO_API_KEY": "test-key"},
        DEFAULT_FROM_EMAIL="no-reply@example.com",
    )
    @patch("capsules.management.commands.send_email_smoke.send_mail")
    def test_rejects_invalid_recipient_without_sending(self, send_mail_mock):
        from django.core.management.base import CommandError

        with self.assertRaisesRegex(CommandError, "valid email address"):
            call_command("send_email_smoke", "--to", "not-an-email")
        send_mail_mock.assert_not_called()

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        ANYMAIL={"BREVO_API_KEY": "test-key"},
        DEFAULT_FROM_EMAIL="no-reply@example.com",
    )
    @patch("capsules.management.commands.send_email_smoke.send_mail")
    def test_refuses_non_brevo_backend(self, send_mail_mock):
        from django.core.management.base import CommandError

        with self.assertRaisesRegex(CommandError, "not Brevo"):
            call_command("send_email_smoke", "--to", "operator@example.com")
        send_mail_mock.assert_not_called()

    @override_settings(
        EMAIL_BACKEND="anymail.backends.brevo.EmailBackend",
        ANYMAIL={"BREVO_API_KEY": ""},
        DEFAULT_FROM_EMAIL="no-reply@example.com",
    )
    @patch("capsules.management.commands.send_email_smoke.send_mail")
    def test_refuses_missing_brevo_key(self, send_mail_mock):
        from django.core.management.base import CommandError

        with self.assertRaisesRegex(CommandError, "BREVO_API_KEY"):
            call_command("send_email_smoke", "--to", "operator@example.com")
        send_mail_mock.assert_not_called()

    @override_settings(
        EMAIL_BACKEND="anymail.backends.brevo.EmailBackend",
        ANYMAIL={"BREVO_API_KEY": "test-key"},
        DEFAULT_FROM_EMAIL="no-reply@example.com",
    )
    @patch(
        "capsules.management.commands.send_email_smoke.send_mail",
        side_effect=AnymailError("sensitive provider response"),
    )
    def test_provider_failure_is_reported_without_leaking_provider_response(self, send_mail_mock):
        from django.core.management.base import CommandError

        with self.assertRaisesRegex(
            CommandError, "Brevo did not accept.*AnymailError"
        ) as caught:
            call_command("send_email_smoke", "--to", "operator@example.com")
        self.assertNotIn("sensitive provider response", str(caught.exception))
        send_mail_mock.assert_called_once()

    @override_settings(
        EMAIL_BACKEND="anymail.backends.brevo.EmailBackend",
        ANYMAIL={"BREVO_API_KEY": "test-key"},
        DEFAULT_FROM_EMAIL="no-reply@example.com",
    )
    @patch("capsules.management.commands.send_email_smoke.send_mail")
    def test_provider_failure_reports_http_status_without_response_body(self, send_mail_mock):
        from django.core.management.base import CommandError

        provider_error = AnymailError("sensitive provider response")
        provider_error.status_code = 403
        send_mail_mock.side_effect = provider_error

        with self.assertRaisesRegex(
            CommandError, "HTTP 403.*IP allowlist"
        ) as caught:
            call_command("send_email_smoke", "--to", "operator@example.com")
        self.assertNotIn("sensitive provider response", str(caught.exception))
        send_mail_mock.assert_called_once()
