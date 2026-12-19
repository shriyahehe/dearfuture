"""Settings overrides for automated tests.

Production keeps WhiteNoise's hashed manifest storage. Tests use Django's
non-manifest static storage so template rendering does not require collectstatic.
"""
from .settings import *

STORAGES = {
    **STORAGES,
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}
