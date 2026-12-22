from datetime import timedelta
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from capsules.models import Capsule, CapsuleNotification


logger = logging.getLogger(__name__)

LOCK_TIMEOUT = timedelta(minutes=15)
MAX_RETRY_DELAY = timedelta(hours=24)


def retry_delay(attempts):
    return min(timedelta(minutes=15 * (2 ** max(0, attempts - 1))), MAX_RETRY_DELAY)


class Command(BaseCommand):
    help = "Queue and deliver due capsule opening reminders and ready notifications."

    def _enqueue_due_notifications(self, now):
        due = Capsule.objects.filter(
            status=Capsule.Status.SEALED,
            owner__is_active=True,
        ).filter(
            Q(opens_at__lte=now, opened_notification_sent_at__isnull=True)
            | Q(opens_at__gt=now, opens_at__lte=now + timedelta(hours=24),
                opening_reminder_sent_at__isnull=True)
        ).only("pk", "opens_at")
        created = 0
        for capsule in due.iterator():
            kind = (
                CapsuleNotification.Type.CAPSULE_READY
                if capsule.opens_at <= now
                else CapsuleNotification.Type.OPENING_REMINDER
            )
            _, was_created = CapsuleNotification.objects.get_or_create(
                capsule_id=capsule.pk,
                notification_type=kind,
            )
            created += int(was_created)
        return created

    def _claim(self, notification_id, now):
        stale_before = now - LOCK_TIMEOUT
        with transaction.atomic():
            item = (
                CapsuleNotification.objects.select_for_update()
                .select_related("capsule__owner")
                .filter(pk=notification_id)
                .first()
            )
            if item is None or item.status in {
                CapsuleNotification.Status.SENT,
                CapsuleNotification.Status.CANCELLED,
            }:
                return None
            if item.status == CapsuleNotification.Status.SENDING and item.locked_at and item.locked_at > stale_before:
                return None
            if item.status == CapsuleNotification.Status.PENDING and item.next_attempt_at > now:
                return None

            capsule = item.capsule
            if capsule.status != Capsule.Status.SEALED or not capsule.owner.is_active:
                item.status = CapsuleNotification.Status.CANCELLED
                item.locked_at = None
                item.save(update_fields=["status", "locked_at", "updated_at"])
                return None

            if item.notification_type == CapsuleNotification.Type.OPENING_REMINDER:
                if capsule.opens_at <= now:
                    item.status = CapsuleNotification.Status.CANCELLED
                    item.locked_at = None
                    item.save(update_fields=["status", "locked_at", "updated_at"])
                    return None
                if capsule.opens_at > now + timedelta(hours=24):
                    return None
            elif capsule.opens_at > now:
                return None

            item.status = CapsuleNotification.Status.SENDING
            item.locked_at = now
            item.attempts += 1
            item.save(update_fields=["status", "locked_at", "attempts", "updated_at"])
            return item.pk, item.attempts, capsule.pk, item.notification_type

    def _deliver(self, notification_id, attempts, capsule_id, notification_type):
        item = CapsuleNotification.objects.select_related("capsule__owner").get(pk=notification_id)
        capsule = item.capsule
        if notification_type == CapsuleNotification.Type.CAPSULE_READY:
            subject = "Your dear, future. capsule is ready"
            body = f"Your capsule, {capsule.title}, is ready to open. Log in to see what you saved for this moment."
            sent_field = "opened_notification_sent_at"
        else:
            subject = "A dear, future. capsule opens soon"
            body = f"Your capsule, {capsule.title}, is scheduled to open within the next 24 hours."
            sent_field = "opening_reminder_sent_at"

        try:
            send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [capsule.owner.email], fail_silently=False)
        except Exception as exc:
            now = timezone.now()
            error_type = exc.__class__.__name__
            provider = getattr(exc, "esp_name", None)
            provider = "".join(char for char in str(provider or "") if char.isalnum() or char in "._-")[:40]
            status_code = getattr(exc, "status_code", None)
            try:
                status_code = int(status_code) if status_code is not None else None
            except (TypeError, ValueError):
                status_code = None

            details = [error_type]
            if provider:
                details.append(provider)
            if status_code is not None:
                details.append(f"HTTP {status_code}")
            safe_error = ": ".join(details)[:255]

            logger.warning(
                "Capsule notification delivery failed: error_type=%s provider=%s provider_status=%s",
                error_type,
                provider or "unknown",
                status_code if status_code is not None else "unknown",
            )
            CapsuleNotification.objects.filter(pk=notification_id).update(
                status=CapsuleNotification.Status.PENDING,
                locked_at=None,
                next_attempt_at=now + retry_delay(attempts),
                last_error=safe_error,
                updated_at=now,
            )
            return False

        now = timezone.now()
        with transaction.atomic():
            CapsuleNotification.objects.filter(pk=notification_id).update(
                status=CapsuleNotification.Status.SENT,
                sent_at=now,
                locked_at=None,
                last_error="",
                updated_at=now,
            )
            Capsule.objects.filter(pk=capsule_id, **{f"{sent_field}__isnull": True}).update(**{sent_field: now})
        return True

    def handle(self, *args, **options):
        created = self._enqueue_due_notifications(timezone.now())
        now = timezone.now()
        stale_before = now - LOCK_TIMEOUT
        ids = CapsuleNotification.objects.filter(
            Q(status=CapsuleNotification.Status.PENDING, next_attempt_at__lte=now)
            | Q(status=CapsuleNotification.Status.SENDING, locked_at__lte=stale_before)
        ).order_by("created_at").values_list("pk", flat=True)

        sent = failed = claimed = 0
        for notification_id in list(ids):
            claim = self._claim(notification_id, timezone.now())
            if claim is None:
                continue
            claimed += 1
            if self._deliver(*claim):
                sent += 1
            else:
                failed += 1

        self.stdout.write(f"Notifications queued: {created}")
        self.stdout.write(f"Notifications claimed: {claimed}")
        self.stdout.write(f"Notifications sent: {sent}")
        self.stdout.write(f"Notifications failed: {failed}")
        if failed:
            raise CommandError(f"{failed} capsule notification(s) failed; they are queued for retry.")
