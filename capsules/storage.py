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

    def _open(self, name, mode="rb"):
        primary_error = None
        try:
            if self.primary.exists(name):
                return self.primary.open(name, mode)
        except Exception as exc:
            primary_error = exc
            logger.warning("Primary media read failed; trying legacy storage for key=%s", name)

        if self.fallback:
            try:
                if self.fallback.exists(name):
                    return self.fallback.open(name, mode)
            except Exception:
                if primary_error:
                    raise primary_error
                raise

        if primary_error:
            raise primary_error
        raise FileNotFoundError(name)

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
        return self.primary.exists(name) or bool(self.fallback and self.fallback.exists(name))

    def size(self, name):
        if self.primary.exists(name):
            return self.primary.size(name)
        if self.fallback:
            return self.fallback.size(name)
        raise FileNotFoundError(name)

    def url(self, name):
        if self.primary.exists(name):
            return self.primary.url(name)
        if self.fallback and self.fallback.exists(name):
            return self.fallback.url(name)
        raise FileNotFoundError(name)
