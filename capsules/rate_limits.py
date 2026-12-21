import hashlib
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import RateLimitBucket


def is_rate_limited(scope, identity, limit, window_seconds):
    if limit < 1 or window_seconds < 1:
        raise ValueError("Rate limit and window must be positive.")

    normalized = str(identity or "").strip().lower() or "unknown"
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    now = timezone.now()

    with transaction.atomic():
        bucket, created = RateLimitBucket.objects.get_or_create(
            scope=scope,
            identity_hash=digest,
            defaults={
                "count": 1,
                "expires_at": now + timedelta(seconds=window_seconds),
            },
        )
        if created:
            return False

        bucket = RateLimitBucket.objects.select_for_update().get(pk=bucket.pk)
        if bucket.expires_at <= now:
            bucket.count = 1
            bucket.expires_at = now + timedelta(seconds=window_seconds)
        else:
            bucket.count += 1
        bucket.save(update_fields=["count", "expires_at"])
        return bucket.count > limit
