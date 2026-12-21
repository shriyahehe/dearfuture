import logging

import logging

from django.core.management.base import BaseCommand

from capsules.media_cleanup import attempt_media_deletion
from capsules.models import PendingMediaDeletion

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Retry deletion of media objects that could not be removed immediately."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit < 1:
            self.stderr.write(self.style.ERROR("--limit must be at least 1"))
            return

        ids = list(
            PendingMediaDeletion.objects.order_by("created_at")
            .values_list("pk", flat=True)[:limit]
        )
        deleted = failed = 0
        for item_id in ids:
            if attempt_media_deletion(item_id):
                deleted += 1
            else:
                failed += 1

        self.stdout.write(f"Queue items processed: {len(ids)}")
        self.stdout.write(f"Objects deleted or already absent: {deleted}")
        self.stdout.write(f"Failures retained for retry: {failed}")
