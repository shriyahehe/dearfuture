from django.core.management.base import BaseCommand, CommandError
from django.db.models import Max
from django.utils import timezone

from capsules.media_cleanup import attempt_media_deletion
from capsules.models import PendingMediaDeletion


class Command(BaseCommand):
    help = "Retry deletion of media objects that could not be removed immediately."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)
        parser.add_argument(
            "--fail-on-errors",
            action="store_true",
            help="Return a failing command status when any deletion remains queued.",
        )

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit < 1:
            raise CommandError("--limit must be at least 1")

        ids = list(
            PendingMediaDeletion.objects.order_by("created_at")
            .values_list("pk", flat=True)[:limit]
        )
        deleted = failed = skipped = 0
        for item_id in ids:
            result = attempt_media_deletion(item_id)
            if result is True:
                deleted += 1
            elif result is False:
                failed += 1
            else:
                skipped += 1

        pending_count = PendingMediaDeletion.objects.count()
        remaining = PendingMediaDeletion.objects.aggregate(
            max_attempts=Max("attempts")
        )["max_attempts"] or 0
        oldest = PendingMediaDeletion.objects.order_by("created_at").values_list(
            "created_at", flat=True
        ).first()
        oldest_age = (
            max(0, int((timezone.now() - oldest).total_seconds()))
            if oldest else 0
        )

        self.stdout.write(f"Queue items processed: {len(ids)}")
        self.stdout.write(f"Objects deleted or already absent: {deleted}")
        self.stdout.write(f"Failures retained for retry: {failed}")
        self.stdout.write(f"Already claimed by another worker: {skipped}")
        self.stdout.write(
            f"Pending queue: {pending_count} "
            f"(oldest age: {oldest_age}s, max attempts: {remaining})"
        )

        if pending_count and options["fail_on_errors"]:
            raise CommandError(f"{pending_count} media deletion(s) remain queued.")
