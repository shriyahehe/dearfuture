"""Settings overrides for automated tests."""
import os

os.environ["DJANGO_SECRET_KEY"] = "test-only-secret-key-not-used-in-production"
os.environ["DJANGO_DEBUG"] = "True"

from .settings import *

STORAGES = {
    **STORAGES,
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}
