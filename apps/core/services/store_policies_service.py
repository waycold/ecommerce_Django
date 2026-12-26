"""
apps/core/services/store_policies_service.py

Read-only service for serving the versioned store business policies Markdown
document with a deterministic SHA-256 ETag and UTC ISO-8601 updated_at.
"""

import hashlib
import hmac
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_STORE_POLICIES_PATH = Path(__file__).resolve().parent.parent / 'data' / 'store_policies.md'


def _normalize_etag(tag: str) -> str:
    """Strip whitespace, optional weak prefix (W/), and surrounding quotes."""
    cleaned = tag.strip()
    if cleaned.startswith(('W/', 'w/')):
        cleaned = cleaned[2:].strip()
    if len(cleaned) >= 2 and cleaned[0] == '"' and cleaned[-1] == '"':
        cleaned = cleaned[1:-1]
    return cleaned


def etag_matches(if_none_match_header: str | None, current_etag: str) -> bool:
    """Return True if the HTTP If-None-Match header matches current_etag."""
    if not if_none_match_header:
        return False

    expected = _normalize_etag(current_etag)
    for raw_tag in if_none_match_header.split(','):
        candidate = raw_tag.strip()
        if not candidate:
            continue
        if candidate == '*':
            return True
        if hmac.compare_digest(_normalize_etag(candidate), expected):
            return True
    return False


def get_store_policies_payload(policies_path: Path | None = None) -> dict[str, str]:
    """
    Load the store policies Markdown file and return the internal API payload.

    Returns:
        dict with keys:
            - content: UTF-8 Markdown string
            - updated_at: UTC ISO-8601 timestamp derived from the file mtime
            - etag: lowercase hex SHA-256 digest of the UTF-8 content bytes
    """
    target_path = Path(policies_path) if policies_path is not None else DEFAULT_STORE_POLICIES_PATH
    content_bytes = target_path.read_bytes()
    content = content_bytes.decode('utf-8')
    etag = hashlib.sha256(content_bytes).hexdigest()
    updated_at = datetime.fromtimestamp(
        target_path.stat().st_mtime,
        tz=UTC,
    ).isoformat()

    return {
        'content': content,
        'updated_at': updated_at,
        'etag': etag,
    }
