from django.contrib.auth.hashers import PBKDF2PasswordHasher, identify_hasher
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class PasswordHashingSecurityTests(TestCase):
    def test_new_passwords_use_argon2id(self):
        user = User.objects.create_user(
            username="argon-user",
            password="Strong-pass-123",
        )

        hasher = identify_hasher(user.password)
        self.assertEqual(hasher.algorithm, "argon2")
        self.assertTrue(user.password.startswith("argon2$"))

    def test_legacy_pbkdf2_password_upgrades_after_successful_login(self):
        password = "Legacy-pass-123"
        legacy_hasher = PBKDF2PasswordHasher()
        legacy_hash = legacy_hasher.encode(password, legacy_hasher.salt())

        user = User.objects.create(
            username="legacy-user",
            password=legacy_hash,
            is_active=True,
        )

        response = self.client.post(
            reverse("login"),
            {"username": user.username, "password": password},
        )

        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertEqual(identify_hasher(user.password).algorithm, "argon2")
        self.assertTrue(user.check_password(password))
