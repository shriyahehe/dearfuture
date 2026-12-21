import uuid
from pathlib import Path
from django.conf import settings
from django.db import models
from django.utils import timezone

def private_upload_path(instance, filename):
    suffix = Path(filename).suffix.lower()
    return f"{instance.capsule.owner_id}/{instance.capsule_id}/{uuid.uuid4().hex}{suffix}"

class Capsule(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SEALED = "sealed", "Sealed"
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="capsules")
    title = models.CharField(max_length=120)
    recipient = models.CharField(max_length=120, blank=True)
    message = models.TextField(blank=True)
    opens_at = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    sealed_at = models.DateTimeField(null=True, blank=True)
    opening_reminder_sent_at = models.DateTimeField(null=True, blank=True)
    opened_notification_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["opens_at", "-created_at"]
    @property
    def is_open(self):
        return self.status == self.Status.SEALED and timezone.now() >= self.opens_at
    @property
    def days_until_open(self):
        return max(0, (self.opens_at.date() - timezone.localdate()).days)

class Memory(models.Model):
    class Kind(models.TextChoices):
        LETTER = "letter", "Letter"
        NOTE = "note", "Note"
        LINK = "link", "Link"
        PHOTO = "photo", "Photo"
        AUDIO = "audio", "Audio"
        VIDEO = "video", "Video"
    capsule = models.ForeignKey(Capsule, on_delete=models.CASCADE, related_name="memories")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.NOTE)
    title = models.CharField(max_length=120, blank=True)
    body = models.TextField(blank=True)
    url = models.URLField(blank=True)
    file = models.FileField(upload_to=private_upload_path, blank=True)
    file_size = models.PositiveBigIntegerField(default=0, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["-created_at"]

class UploadPolicy(models.Model):
    uploads_enabled = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "file upload settings"
        verbose_name_plural = "file upload settings"

    def __str__(self):
        return "File uploads enabled" if self.uploads_enabled else "File uploads paused"


class PendingMediaDeletion(models.Model):
    """Durable retry queue for remote objects whose owning records were deleted."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"

    file_name = models.CharField(max_length=1024, unique=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Pending media deletion: {self.file_name}"


class CapsuleNotification(models.Model):
    class Type(models.TextChoices):
        OPENING_REMINDER = "opening_reminder", "Opening reminder"
        CAPSULE_READY = "capsule_ready", "Capsule ready"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        CANCELLED = "cancelled", "Cancelled"

    capsule = models.ForeignKey(Capsule, on_delete=models.CASCADE, related_name="notifications")
    notification_type = models.CharField(max_length=32, choices=Type.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now, db_index=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [models.UniqueConstraint(fields=["capsule", "notification_type"], name="unique_capsule_notification_type")]
        indexes = [models.Index(fields=["status", "next_attempt_at"], name="caps_notif_status_next_idx")]

    def __str__(self):
        return f"{self.get_notification_type_display()} for capsule {self.capsule_id} ({self.status})"


class SharedCacheEntry(models.Model):
    """Database table consumed by Django's DatabaseCache backend."""

    cache_key = models.CharField(max_length=255, primary_key=True)
    value = models.TextField()
    expires = models.DateTimeField(db_index=True)

    class Meta:
        db_table = "django_cache"
        verbose_name = "shared cache entry"
        verbose_name_plural = "shared cache entries"


class RateLimitBucket(models.Model):
    scope = models.CharField(max_length=64)
    identity_hash = models.CharField(max_length=64)
    count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["scope", "identity_hash"],
                name="unique_rate_limit_scope_identity",
            ),
        ]
        indexes = [
            models.Index(fields=["expires_at"], name="rate_limit_expiry_idx"),
        ]
