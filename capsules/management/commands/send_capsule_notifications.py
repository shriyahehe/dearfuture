from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from capsules.models import Capsule


class Command(BaseCommand):
    help = "Send due capsule opening reminders and ready notifications."

    def handle(self, *args, **options):
        now = timezone.now()
        reminder_end = now + timedelta(hours=24)
        reminder_ids = Capsule.objects.filter(
            status=Capsule.Status.SEALED,
            opens_at__gt=now,
            opens_at__lte=reminder_end,
            opening_reminder_sent_at__isnull=True,
            owner__is_active=True,
        ).values_list("pk", flat=True)
        opened_ids = Capsule.objects.filter(
            status=Capsule.Status.SEALED,
            opens_at__lte=now,
            opened_notification_sent_at__isnull=True,
            owner__is_active=True,
        ).values_list("pk", flat=True)

        sent = 0
        failed = 0
        for capsule_id in list(reminder_ids) + list(opened_ids):
            try:
                with transaction.atomic():
                    capsule = Capsule.objects.select_for_update().select_related("owner").get(pk=capsule_id)
                    now = timezone.now()
                    if capsule.status != Capsule.Status.SEALED or not capsule.owner.is_active:
                        continue
                    if capsule.opens_at <= now and capsule.opened_notification_sent_at is None:
                        subject = "Your dear, future. capsule is ready"
                        body = f"Your capsule, {capsule.title}, is ready to open. Log in to see what you saved for this moment."
                        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [capsule.owner.email], fail_silently=False)
                        capsule.opened_notification_sent_at = now
                        capsule.save(update_fields=["opened_notification_sent_at"])
                        sent += 1
                    elif now < capsule.opens_at <= now + timedelta(hours=24) and capsule.opening_reminder_sent_at is None:
                        subject = "A dear, future. capsule opens soon"
                        body = f"Your capsule, {capsule.title}, is scheduled to open within the next 24 hours."
                        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [capsule.owner.email], fail_silently=False)
                        capsule.opening_reminder_sent_at = now
                        capsule.save(update_fields=["opening_reminder_sent_at"])
                        sent += 1
            except Exception as exc:
                failed += 1
                self.stderr.write(self.style.ERROR(
                    f"Capsule {capsule_id}: notification failed ({exc.__class__.__name__})."
                ))

        self.stdout.write(f"Notifications sent: {sent}")
        self.stdout.write(f"Notifications failed: {failed}")
        if failed:
            raise CommandError(f"{failed} capsule notification(s) failed; they remain eligible for retry.")
