"""Regression tests for production staticfiles post-processing (WhiteNoise)."""

import pytest
from django.core.management import call_command


@pytest.mark.django_db
def test_collectstatic_succeeds_with_production_whitenoise_storage(settings, tmp_path):
    """
    Reproduces Render's `./build.sh` collectstatic step.

    WhiteNoise's CompressedManifestStaticFilesStorage post-processes JS/CSS
    files and raises MissingFileError when a file references a missing source
    map (e.g. `//# sourceMappingURL=purify.min.js.map`), even when
    `manifest_strict = False`.
    """
    settings.STATIC_ROOT = str(tmp_path / "staticfiles")
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {
            "BACKEND": "apps.core.storage.NonStrictCompressedManifestStaticFilesStorage",
        },
    }

    call_command("collectstatic", "--no-input", "--clear", verbosity=0)

    assert (tmp_path / "staticfiles" / "js" / "vendor" / "purify.min.js").exists()
    assert (tmp_path / "staticfiles" / "staticfiles.json").exists()
