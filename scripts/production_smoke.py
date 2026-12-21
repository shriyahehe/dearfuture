"""Read-only production checks for the deployed dear, future."""

import os
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def fail(message):
    print(f"FAIL: {message}")
    raise SystemExit(1)


def check_public_endpoints(base_url):
    for path in ("/health/", "/accounts/login/", "/accounts/signup/", "/accounts/password_reset/", "/"):
        url = f"{base_url.rstrip('/')}{path}"
        try:
            with urlopen(Request(url, headers={"User-Agent": "dearfuture-production-smoke/1.0"}), timeout=20) as response:
                body = response.read(4096)
                if response.status != 200:
                    fail(f"{path} returned HTTP {response.status}")
                if path == "/health/" and body.strip() != b"ok":
                    fail("health endpoint did not return the expected response")
        except (HTTPError, URLError, TimeoutError) as exc:
            fail(f"{path} request failed: {exc}")
        print(f"PASS: public endpoint {path}")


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

    connection.ensure_connection()
    executor = MigrationExecutor(connection)
    pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
    if pending:
        fail(f"database has {len(pending)} unapplied migration(s)")
    print("PASS: database connection and migration state")
    print("PASS: Django production and email configuration")

    from django.core.files.storage import storages

    storage = storages["default"]
    providers = []
    if hasattr(storage, "primary"):
        providers.append(("Cloudflare R2", storage.primary))
        if storage.fallback is not None:
            providers.append(("Supabase fallback", storage.fallback))
    else:
        providers.append(("Configured media storage", storage))

    for label, provider in providers:
        try:
            provider.connection.meta.client.head_bucket(Bucket=provider.bucket_name)
        except Exception as exc:
            fail(f"{label} bucket access failed: {exc.__class__.__name__}")
        print(f"PASS: {label} bucket access")


def check_brevo():
    from django.conf import settings

    request = Request(
        "https://api.brevo.com/v3/account",
        headers={"api-key": settings.ANYMAIL["BREVO_API_KEY"], "accept": "application/json"},
    )
    try:
        with urlopen(request, timeout=20) as response:
            if response.status != 200:
                fail(f"Brevo account API returned HTTP {response.status}")
    except (HTTPError, URLError, TimeoutError) as exc:
        fail(f"Brevo API authentication failed: {exc}")
    print("PASS: Brevo API authentication")


if __name__ == "__main__":
    base_url = os.environ.get("PRODUCTION_BASE_URL", "").strip()
    if not base_url.startswith("https://"):
        fail("PRODUCTION_BASE_URL must be an HTTPS URL")
    check_public_endpoints(base_url)
    check_django()
    check_brevo()
    print("Production smoke checks passed. No application data was created or changed.")
