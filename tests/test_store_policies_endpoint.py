"""Tests for GET /api/v1/internal/store/policies/."""

import hashlib
from datetime import datetime

import pytest

from apps.core.services.store_policies_service import etag_matches, get_store_policies_payload

POLICIES_URL = '/api/v1/internal/store/policies/'
POLICIES_URL_NO_SLASH = '/api/v1/internal/store/policies'


@pytest.mark.django_db
class TestStorePoliciesEndpoint:
    """Contract, security, and conditional-GET tests for store policies."""

    def test_missing_secret_returns_401(self, client):
        response = client.get(POLICIES_URL)
        assert response.status_code == 401
        assert response.json().get('error') == 'Unauthorized'

    def test_invalid_secret_returns_401(self, client):
        response = client.get(
            POLICIES_URL,
            HTTP_X_INTERNAL_SECRET='wrong-secret',
        )
        assert response.status_code == 401
        assert response.json().get('error') == 'Unauthorized'

    def test_empty_secret_returns_401(self, client):
        response = client.get(
            POLICIES_URL,
            HTTP_X_INTERNAL_SECRET='',
        )
        assert response.status_code == 401
        assert response.json().get('error') == 'Unauthorized'

    def test_valid_secret_returns_200_with_expected_schema_and_etag(self, client, internal_headers):
        response = client.get(POLICIES_URL, **internal_headers)
        assert response.status_code == 200

        data = response.json()
        assert set(data.keys()) == {'content', 'updated_at', 'etag'}
        assert isinstance(data['content'], str)
        assert len(data['content']) > 0
        assert 'PayPal' in data['content']
        assert '$500' in data['content']
        assert '$2,500' in data['content']

        parsed_dt = datetime.fromisoformat(data['updated_at'])
        assert parsed_dt.tzinfo is not None

        expected_etag = hashlib.sha256(data['content'].encode('utf-8')).hexdigest()
        assert data['etag'] == expected_etag
        assert response['ETag'] == f'"{expected_etag}"'

    def test_trailing_slash_optional(self, client, internal_headers):
        response = client.get(POLICIES_URL_NO_SLASH, **internal_headers)
        assert response.status_code == 200
        assert set(response.json().keys()) == {'content', 'updated_at', 'etag'}

    def test_if_none_match_quoted_etag_returns_304(self, client, internal_headers):
        initial = client.get(POLICIES_URL, **internal_headers)
        etag_header = initial['ETag']

        not_modified = client.get(
            POLICIES_URL,
            HTTP_IF_NONE_MATCH=etag_header,
            **internal_headers,
        )
        assert not_modified.status_code == 304
        assert not_modified.content == b''
        assert not_modified['ETag'] == etag_header

    def test_if_none_match_unquoted_etag_returns_304(self, client, internal_headers):
        etag = get_store_policies_payload()['etag']

        not_modified = client.get(
            POLICIES_URL,
            HTTP_IF_NONE_MATCH=etag,
            **internal_headers,
        )
        assert not_modified.status_code == 304
        assert not_modified.content == b''
        assert not_modified['ETag'] == f'"{etag}"'

    def test_if_none_match_weak_and_list_etags_return_304(self, client, internal_headers):
        etag = get_store_policies_payload()['etag']

        weak_response = client.get(
            POLICIES_URL,
            HTTP_IF_NONE_MATCH=f'W/"{etag}"',
            **internal_headers,
        )
        assert weak_response.status_code == 304

        list_response = client.get(
            POLICIES_URL,
            HTTP_IF_NONE_MATCH=f'"stale-etag", "{etag}"',
            **internal_headers,
        )
        assert list_response.status_code == 304

    def test_if_none_match_stale_etag_returns_200(self, client, internal_headers):
        response = client.get(
            POLICIES_URL,
            HTTP_IF_NONE_MATCH='"0000000000000000000000000000000000000000000000000000000000000000"',
            **internal_headers,
        )
        assert response.status_code == 200
        assert set(response.json().keys()) == {'content', 'updated_at', 'etag'}

    def test_disallowed_methods_return_405(self, client, internal_headers):
        assert client.post(POLICIES_URL, **internal_headers).status_code == 405
        assert client.put(POLICIES_URL, **internal_headers).status_code == 405
        assert client.delete(POLICIES_URL, **internal_headers).status_code == 405

    def test_etag_matches_helper_edge_cases(self):
        current = 'abc123'
        assert etag_matches(None, current) is False
        assert etag_matches('', current) is False
        assert etag_matches('*', current) is True
        assert etag_matches('"abc123"', current) is True
        assert etag_matches('W/"abc123"', current) is True
        assert etag_matches('other, "abc123"', current) is True
        assert etag_matches('"different"', current) is False
