import logging

from django.conf import settings
from django.core.files.storage import Storage
from storages.backends.s3 import S3Storage


logger = logging.getLogger(__name__)


class R2PrimarySupabaseFallbackStorage(Storage):
    """Write new objects to R2 and read legacy objects from Supabase when needed."""

    def __init__(self, *args, **kwargs):
        self.primary = S3Storage(
            access_key=settings.R2_ACCESS_KEY_ID,
            secret_key=settings.R2_SECRET_ACCESS_KEY,
            bucket_name=settings.R2_BUCKET_NAME,
            endpoint_url=f"https://{settings.R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
            region_name="auto",
            default_acl=None,
            querystring_auth=True,
            file_overwrite=False,
            addressing_style="path",
            signature_version="s3v4",
        )
        self.fallback = None
        if settings.SUPABASE_S3_ACCESS_KEY_ID and settings.SUPABASE_S3_SECRET_ACCESS_KEY:
            self.fallback = S3Storage(
                access_key=settings.SUPABASE_S3_ACCESS_KEY_ID,
                secret_key=settings.SUPABASE_S3_SECRET_ACCESS_KEY,
                bucket_name=settings.SUPABASE_STORAGE_BUCKET,
                endpoint_url=settings.SUPABASE_STORAGE_ENDPOINT,
                region_name=settings.SUPABASE_STORAGE_REGION,
                default_acl=None,
                querystring_auth=True,
                file_overwrite=False,
                addressing_style="path",
                signature_version="s3v4",
            )

    def _read_from_available_storage(self, name, operation):
        errors = []
        for backend in (self.primary, self.fallback):
            if backend is None:
                continue
            try:
                if backend.exists(name):
                    return operation(backend)
            except Exception as exc:
                errors.append(exc)
                logger.warning(
                    "Media read failed; trying the next storage backend for key=%s",
                    name,
                )
        if errors:
            raise errors[0]
        raise FileNotFoundError(name)

    def _open(self, name, mode="rb"):
        return self._read_from_available_storage(
            name, lambda backend: backend.open(name, mode)
        )

    def _save(self, name, content):
        return self.primary.save(name, content)

    def delete(self, name):
        # A key may exist in both buckets during/after migration. Attempt both
        # deletions even if one provider is unavailable, then report failure so
        # the durable deletion queue can retry the object.
        errors = []
        for storage in (self.primary, self.fallback):
            if storage is None:
                continue
            try:
                storage.delete(name)
            except Exception as exc:
                errors.append(exc)
        if errors:
            raise errors[0]

    def exists(self, name):
        errors = []
        for backend in (self.primary, self.fallback):
            if backend is None:
                continue
            try:
                if backend.exists(name):
                    return True
            except Exception as exc:
                errors.append(exc)
        if errors:
            raise errors[0]
        return False

    def size(self, name):
        return self._read_from_available_storage(
            name, lambda backend: backend.size(name)
        )

    def url(self, name):
        return self._read_from_available_storage(
            name, lambda backend: backend.url(name)
        )
