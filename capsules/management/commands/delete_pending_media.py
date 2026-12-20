import logging

from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand
from django.db import models, transaction

from capsules.models import PendingMediaDeletion

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Retry deletion of remote media objects queued during account deletion."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit < 1:
            self.stderr.write(self.style.ERROR("--limit must be at least 1"))
            return

        processed = deleted = failed = 0
        ids = list(
            PendingMediaDeletion.objects.order_by("created_at")
            .values_list("pk", flat=True)[:limit]
        )
        for item_id in ids:
            try:
                with transaction.atomic():
                    item = PendingMediaDeletion.objects.select_for_update().get(pk=item_id)
                    default_storage.delete(item.file_name)
                    item.delete()
                deleted += 1
            except PendingMediaDeletion.DoesNotExist:
                continue
            except Exception as exc:
                failed += 1
                PendingMediaDeletion.objects.filter(pk=item_id).update(
                    attempts=models.F("attempts") + 1,
                    last_error=exc.__class__.__name__[:255],
                )
                logger.exception("Queued media deletion failed for queue_id=%s", item_id)
            processed += 1

        self.stdout.write(f"Queue items processed: {processed}")
        self.stdout.write(f"Objects deleted or already absent: {deleted}")
        self.stdout.write(f"Failures retained for retry: {failed}")
