import hashlib

from django.core.cache import cache


def is_rate_limited(scope, identity, limit, window_seconds):
    normalized = str(identity or "").strip().lower() or "unknown"
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    key = "dearfuture:rate:{}:{}".format(scope, digest)
    if cache.add(key, 1, timeout=window_seconds):
        return False
    try:
        return cache.incr(key) > limit
    except ValueError:
        return not cache.add(key, 1, timeout=window_seconds)
