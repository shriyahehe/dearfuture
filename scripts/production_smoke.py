"""Production smoke checks for the deployed dear, future."""

import os
import sys
import time
import uuid
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


HTTP_TIMEOUT_SECONDS = 75
HTTP_MAX_ATTEMPTS = 3


def fail(message):
    print(f"FAIL: {message}")
    raise SystemExit(1)


def check_public_endpoints(base_url):
    for path in ("/health/", "/accounts/login/", "/accounts/signup/", "/accounts/password_reset/", "/"):
        url = f"{base_url.rstrip('/')}{path}"
        request = Request(url, headers={"User-Agent": "dearfuture-production-smoke/1.0"})
        for attempt in range(1, HTTP_MAX_ATTEMPTS + 1):
            try:
                with urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
                    body = response.read(4096)
                    if response.status != 200:
                        fail(f"{path} returned HTTP {response.status}")
                    if path == "/health/" and body.strip() != b"ok":
                        fail("health endpoint did not return the expected response")
                print(f"PASS: public endpoint {path}")
                break
            except HTTPError as exc:
                if exc.code not in (502, 503, 504) or attempt == HTTP_MAX_ATTEMPTS:
                    fail(f"{path} returned HTTP {exc.code}")
                print(f"RETRY: {path} returned HTTP {exc.code} (attempt {attempt}/{HTTP_MAX_ATTEMPTS})")
            except (URLError, TimeoutError, OSError) as exc:
                if attempt == HTTP_MAX_ATTEMPTS:
                    fail(f"{path} request failed after {attempt} attempts: {exc}")
                print(f"RETRY: {path} request failed (attempt {attempt}/{HTTP_MAX_ATTEMPTS}): {exc}")
            time.sleep(10 * attempt)


def check_django():
    # Running a file under scripts/ puts that directory, not the repository
    # root, on sys.path. Django's config package lives at the repository root.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django

    django.setup()

    from django.conf import settings
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    if settings.DEBUG:
        fail("DJANGO_DEBUG must be False")
    if not settings.SECRET_KEY or settings.SECRET_KEY == "dev-only-change-this":
        fail("DJANGO_SECRET_KEY is missing or using the development default")
    if "anymail.backends.brevo.EmailBackend" not in settings.EMAIL_BACKEND:
        fail("Brevo email backend is not configured")
    if not settings.ANYMAIL.get("BREVO_API_KEY"):
        fail("BREVO_API_KEY is missing")
    if not settings.DEFAULT_FROM_EMAIL or settings.DEFAULT_FROM_EMAIL.endswith(".local"):
        fail("DEFAULT_FROM_EMAIL is missing or still using the local default")
    if not settings.USE_R2_STORAGE:
        fail("Cloudflare R2 is not configured as the primary production media storage")

    connection.ensure_connection()
    executor = MigrationExecutor(connection)
    pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
    if pending:
        fail(f"database has {len(pending)} unapplied migration(s)")
    print("PASS: database connection and migration state")
    print("PASS: Django production and email configuration")

    from django.core.files.base import ContentFile
    from django.core.files.storage import storages

    storage = storages["default"]
    primary = getattr(storage, "primary", None)
    if primary is None:
        fail("configured default storage does not expose the expected R2 primary backend")

    try:
        primary.connection.meta.client.head_bucket(Bucket=primary.bucket_name)
    except Exception as exc:
        fail(f"Cloudflare R2 bucket access failed: {exc.__class__.__name__}")
    print("PASS: Cloudflare R2 bucket access")

    # Use a unique temporary key and always attempt cleanup. This verifies
    # real object permissions without touching capsule/user objects.
    key = f".production-smoke/{uuid.uuid4().hex}.txt"
    payload = b"dearfuture-r2-production-smoke-v1"
    saved_name = None
    try:
        saved_name = primary.save(key, ContentFile(payload))
        with primary.open(saved_name, "rb") as uploaded:
            if uploaded.read() != payload:
                fail("Cloudflare R2 read-back did not match the uploaded payload")
        print("PASS: Cloudflare R2 temporary upload and read-back")
    except SystemExit:
        raise
    except Exception as exc:
        fail(f"Cloudflare R2 upload/read verification failed: {exc.__class__.__name__}")
    finally:
        if saved_name:
            try:
                primary.delete(saved_name)
                print("PASS: Cloudflare R2 temporary object cleanup")
            except Exception as exc:
                fail(f"Cloudflare R2 temporary object cleanup failed: {exc.__class__.__name__}")


if __name__ == "__main__":
    base_url = os.environ.get("PRODUCTION_BASE_URL", "").strip()
    if not base_url.startswith("https://"):
        fail("PRODUCTION_BASE_URL must be an HTTPS URL")
    check_public_endpoints(base_url)
    check_django()
    print(
        "SKIP: Brevo API authentication from GitHub Actions. "
        "The API IP allowlist is restricted to Render egress; "
        "this workflow verifies key presence and email backend configuration only."
    )
    print("Production smoke checks completed. No application data was created or changed.")
