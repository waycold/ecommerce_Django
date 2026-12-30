from whitenoise.storage import CompressedManifestStaticFilesStorage


class NonStrictCompressedManifestStaticFilesStorage(CompressedManifestStaticFilesStorage):
    """
    Custom WhiteNoise storage with `manifest_strict = False`.

    Prevents ValueError on runtime manifest lookups for unhashed or missing
    static entries. Note: `manifest_strict = False` does NOT suppress
    MissingFileError during `collectstatic` post-processing when a CSS/JS file
    references a missing asset or source map.
    """
    manifest_strict = False
