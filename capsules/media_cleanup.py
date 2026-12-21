import logging
from datetime import timedelta

from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone

from .models import PendingMediaDeletion

logger = logging.getLogger(__name__)
CLAIM_TIMEOUT = timedelta(minutes=15)


def _claim_media_deletion(item_id, now=None):
    now = now or timezone.now()
    stale_before = now - CLAIM_TIMEOUT
    with transaction.atomic():
        item = (
            PendingMediaDeletion.objects.select_for_update()
            .filter(pk=item_id)
            .first()
        )
        if item is None:
            return None
        if (
            item.status == PendingMediaDeletion.Status.PROCESSING
            and item.locked_at
            and item.locked_at > stale_before
        ):
            return None
        item.status = PendingMediaDeletion.Status.PROCESSING
        item.locked_at = now
        item.attempts += 1
        item.save(update_fields=["status", "locked_at", "attempts", "updated_at"])
        return item.file_name, now


def attempt_media_deletion(item_id):
    claim = _claim_media_deletion(item_id)
    if claim is None:
        if not PendingMediaDeletion.objects.filter(pk=item_id).exists():
            return True
        return None
    file_name, claimed_at = claim

    try:
        default_storage.delete(file_name)
    except Exception as exc:
        PendingMediaDeletion.objects.filter(
            pk=item_id,
            status=PendingMediaDeletion.Status.PROCESSING,
            locked_at=claimed_at,
        ).update(
            status=PendingMediaDeletion.Status.PENDING,
            locked_at=None,
            last_error=exc.__class__.__name__[:255],
            updated_at=timezone.now(),
        )
        logger.exception("Queued media deletion failed for queue_id=%s", item_id)
        return False

    PendingMediaDeletion.objects.filter(
        pk=item_id,
        status=PendingMediaDeletion.Status.PROCESSING,
        locked_at=claimed_at,
    ).delete()
    return True


def schedule_media_deletion(file_name):
    if not file_name:
        return
    item, _ = PendingMediaDeletion.objects.get_or_create(file_name=file_name)
    transaction.on_commit(lambda item_id=item.pk: attempt_media_deletion(item_id))
