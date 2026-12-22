"""
config/settings/local.py

Development environment settings with debug enabled and SQLite fallback.
"""

from config.settings.base import *

DEBUG = True

ALLOWED_HOSTS = ['*']

# Serve freshly edited static assets directly in local development without stale
# WhiteNoise manifest hashes or long-lived browser cache headers.
STORAGES = {
    **STORAGES,
    'staticfiles': {
        'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
    },
}
WHITENOISE_AUTOREFRESH = True
WHITENOISE_MAX_AGE = 0

# Optional developer tooling or debug toolbar configuration can be appended here
