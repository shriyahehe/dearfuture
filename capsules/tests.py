from datetime import timedelta
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from .models import Capsule, Memory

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
        self.client.force_login(self.user)
        response = self.client.get(reverse("capsule_detail", args=[self.capsule.pk]))
        self.assertContains(response, '<img class="memory-photo"', html=False)
        self.assertContains(response, '<audio class="memory-audio" controls', html=False)
        self.assertContains(response, "A saved moment")
        self.assertContains(response, "A voice note")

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


class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="reset-user", email="reset@example.com", password="Strong-pass-123")

    def test_password_reset_form_is_available(self):
        response = self.client.get(reverse("password_reset"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Reset password")

    def test_password_reset_email_is_sent(self):
        from django.core import mail
        from django.test import override_settings
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
            response = self.client.post(reverse("password_reset"), {"email": self.user.email})
            self.assertRedirects(response, reverse("password_reset_done"))
            self.assertEqual(len(mail.outbox), 1)
            self.assertIn("/accounts/reset/", mail.outbox[0].body)
