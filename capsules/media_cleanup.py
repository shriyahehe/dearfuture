import logging

from django.core.files.storage import default_storage
from django.db import models, transaction

from .models import PendingMediaDeletion

logger = logging.getLogger(__name__)


def attempt_media_deletion(item_id):
    """Delete one queued object after its owning database transaction commits."""
    try:
        with transaction.atomic():
            item = PendingMediaDeletion.objects.select_for_update().get(pk=item_id)
            default_storage.delete(item.file_name)
            item.delete()
        return True
    except PendingMediaDeletion.DoesNotExist:
        return True
    except Exception as exc:
        PendingMediaDeletion.objects.filter(pk=item_id).update(
            attempts=models.F("attempts") + 1,
            last_error=exc.__class__.__name__[:255],
        )
        logger.exception("Queued media deletion failed for queue_id=%s", item_id)
        return False


def schedule_media_deletion(file_name):
    """Persist a deletion request and try it only after the caller commits."""
    if not file_name:
        return
    item, _ = PendingMediaDeletion.objects.get_or_create(file_name=file_name)
    transaction.on_commit(lambda item_id=item.pk: attempt_media_deletion(item_id))
