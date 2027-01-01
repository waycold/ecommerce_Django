import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from django.conf import settings
from django.contrib.auth.models import User
from django.test import override_settings

from apps.core.authentication.services import generate_user_jwt_token, validate_staff_jwt_token


@pytest.fixture
def staff_user(db):
    """Creates an active staff member."""
    return User.objects.create_user(
        username="staff_member",
        email="staff@example.com",
        password="securepassword123",
        is_staff=True,
        is_active=True,
    )


@pytest.fixture
def superuser(db):
    """Creates an active superuser / administrator."""
    return User.objects.create_superuser(
        username="admin_superuser",
        email="admin@example.com",
        password="supersecretpassword123",
    )


@pytest.fixture
def regular_user(db):
    """Creates a regular non-staff customer."""
    return User.objects.create_user(
        username="regular_customer",
        email="customer@example.com",
        password="customerpassword123",
        is_staff=False,
        is_superuser=False,
        is_active=True,
    )


@pytest.fixture
def inactive_staff_user(db):
    """Creates an inactive staff user."""
    return User.objects.create_user(
        username="inactive_staff",
        email="inactivestaff@example.com",
        password="password123",
        is_staff=True,
        is_active=False,
    )


@pytest.mark.django_db
class TestStaffAuthContract:
    """
    Test suite for Contract 2: Staff Token Validation API (POST /api/v1/internal/auth/validate-token/).
    """

    AUTH_URL = '/api/v1/internal/auth/validate-token/'

    def test_validate_token_unauthorized_missing_internal_secret(self, client, staff_user):
        """
        Requesting validate-token without X-Internal-Secret returns 401 Unauthorized.
        """
        token = generate_user_jwt_token(staff_user)
        response = client.post(
            self.AUTH_URL,
            data=json.dumps({'token': token}),
            content_type='application/json',
        )
        assert response.status_code == 401
        data = response.json()
        assert data.get('error') == 'Unauthorized'

    def test_validate_token_unauthorized_wrong_internal_secret(self, client, staff_user):
        """
        Requesting validate-token with an invalid X-Internal-Secret returns 401 Unauthorized.
        """
        token = generate_user_jwt_token(staff_user)
        response = client.post(
            self.AUTH_URL,
            data=json.dumps({'token': token}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET='wrong-microservice-secret'
        )
        assert response.status_code == 401
        data = response.json()
        assert data.get('error') == 'Unauthorized'

    def test_validate_token_disallowed_methods(self, client):
        """
        GET, PUT, DELETE methods on /api/v1/internal/auth/validate-token/ return 405 Method Not Allowed.
        """
        secret = settings.INTERNAL_API_SECRET

        response_get = client.get(self.AUTH_URL, HTTP_X_INTERNAL_SECRET=secret)
        assert response_get.status_code == 405

        response_put = client.put(
            self.AUTH_URL,
            data=json.dumps({'token': 'sample'}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret
        )
        assert response_put.status_code == 405

        response_delete = client.delete(self.AUTH_URL, HTTP_X_INTERNAL_SECRET=secret)
        assert response_delete.status_code == 405

    def test_validate_token_malformed_json_body(self, client):
        """
        Non-JSON body returns 400 Bad Request.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.post(
            self.AUTH_URL,
            data="not a valid json payload",
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret
        )
        assert response.status_code == 400
        data = response.json()
        assert data.get('error') == 'Bad Request'

    def test_validate_token_missing_token_field(self, client):
        """
        JSON body without 'token' field returns 400 Bad Request.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.post(
            self.AUTH_URL,
            data=json.dumps({'unrelated_field': 'value'}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret
        )
        assert response.status_code == 400
        data = response.json()
        assert data.get('error') == 'Bad Request'

    def test_validate_token_empty_token_field(self, client):
        """
        JSON body with empty or whitespace token returns 400 Bad Request.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.post(
            self.AUTH_URL,
            data=json.dumps({'token': '   '}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret
        )
        assert response.status_code == 400
        data = response.json()
        assert data.get('error') == 'Bad Request'

    def test_validate_token_success_staff_user(self, client, staff_user):
        """
        Valid JWT for an active staff member returns 200 OK and valid: True with user metadata.
        """
        secret = settings.INTERNAL_API_SECRET
        token = generate_user_jwt_token(staff_user)

        response = client.post(
            self.AUTH_URL,
            data=json.dumps({'token': token}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret
        )
        assert response.status_code == 200
        data = response.json()
        assert data.get('valid') is True
        user_info = data.get('user', {})
        assert user_info.get('id') == staff_user.id
        assert user_info.get('username') == staff_user.username
        assert user_info.get('email') == staff_user.email
        assert user_info.get('is_staff') is True

    def test_validate_token_success_superuser(self, client, superuser):
        """
        Valid JWT for an active superuser returns 200 OK and valid: True with superuser flag.
        """
        secret = settings.INTERNAL_API_SECRET
        token = generate_user_jwt_token(superuser)

        response = client.post(
            self.AUTH_URL,
            data=json.dumps({'token': token}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret
        )
        assert response.status_code == 200
        data = response.json()
        assert data.get('valid') is True
        user_info = data.get('user', {})
        assert user_info.get('id') == superuser.id
        assert user_info.get('is_superuser') is True

    def test_validate_token_forbidden_regular_user(self, client, regular_user):
        """
        Valid JWT for a non-staff user returns 403 Forbidden and valid: False.
        """
        secret = settings.INTERNAL_API_SECRET
        token = generate_user_jwt_token(regular_user)

        response = client.post(
            self.AUTH_URL,
            data=json.dumps({'token': token}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret
        )
        assert response.status_code == 403
        data = response.json()
        assert data.get('valid') is False
        assert 'staff' in data.get('error', '').lower()

    def test_validate_token_expired(self, client, staff_user):
        """
        Expired JWT token returns 401 Unauthorized and valid: False.
        """
        secret = settings.INTERNAL_API_SECRET
        expired_token = generate_user_jwt_token(staff_user, exp_minutes=-60)

        response = client.post(
            self.AUTH_URL,
            data=json.dumps({'token': expired_token}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret
        )
        assert response.status_code == 401
        data = response.json()
        assert data.get('valid') is False
        assert 'expired' in data.get('error', '').lower()

    def test_validate_token_forged_signature(self, client, staff_user):
        """
        JWT signed with a different secret key returns 401 Unauthorized and valid: False.
        """
        secret = settings.INTERNAL_API_SECRET
        forged_token = generate_user_jwt_token(
            staff_user,
            secret='malicious_forged_secret_key_for_hs256_testing_32b',
        )

        response = client.post(
            self.AUTH_URL,
            data=json.dumps({'token': forged_token}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret
        )
        assert response.status_code == 401
        data = response.json()
        assert data.get('valid') is False
        assert 'invalid' in data.get('error', '').lower()

    def test_validate_token_inactive_user(self, client, inactive_staff_user):
        """
        JWT for an inactive user (is_active=False) returns 401 Unauthorized and valid: False.
        """
        secret = settings.INTERNAL_API_SECRET
        token = generate_user_jwt_token(inactive_staff_user)

        response = client.post(
            self.AUTH_URL,
            data=json.dumps({'token': token}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret
        )
        assert response.status_code == 401
        data = response.json()
        assert data.get('valid') is False
        assert 'inactive' in data.get('error', '').lower() or 'not found' in data.get('error', '').lower()

    def test_validate_token_nonexistent_user_id(self, client):
        """
        JWT referencing a user ID that does not exist in the database returns 401 Unauthorized.
        """
        secret = settings.INTERNAL_API_SECRET
        now = datetime.now(UTC)
        payload = {
            'user_id': 9999999,
            'username': 'ghost_user',
            'iat': int(now.timestamp()),
            'exp': int((now + timedelta(hours=1)).timestamp()),
        }
        token = jwt.encode(payload, settings.SECRET_KEY, algorithm='HS256')

        response = client.post(
            self.AUTH_URL,
            data=json.dumps({'token': token}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret
        )
        assert response.status_code == 401
        data = response.json()
        assert data.get('valid') is False

    @override_settings(JWT_SECRET_KEY='a-jwt-secret-distinct-from-django-secret-key')
    def test_validate_token_uses_jwt_secret_key_for_verification(self, staff_user):
        """
        Regression test for Phase 0 / Task 6: signing and verification must share the
        same secret. With JWT_SECRET_KEY overridden to a value distinct from
        SECRET_KEY, a token generated by generate_user_jwt_token (which signs with
        JWT_SECRET_KEY) must still validate successfully via
        validate_staff_jwt_token (which must decode with JWT_SECRET_KEY too, not
        SECRET_KEY). Before the fix, validate_staff_jwt_token decoded with
        settings.SECRET_KEY only, so this would fail with an invalid-signature error.
        """
        token = generate_user_jwt_token(staff_user)

        data, status_code = validate_staff_jwt_token(token)

        assert status_code == 200
        assert data.get('valid') is True
        assert data.get('user', {}).get('id') == staff_user.id

    def test_validate_token_corrupted_garbage_string(self, client):
        """
        Completely corrupted / non-JWT string returns 401 Unauthorized and valid: False.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.post(
            self.AUTH_URL,
            data=json.dumps({'token': 'header.payload.not-a-valid-signature-12345'}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret
        )
        assert response.status_code == 401
        data = response.json()
        assert data.get('valid') is False


@pytest.mark.django_db
class TestStaffLoginTokenContract:
    """
    Test suite for P2 #6: Internal Staff JWT Login API (POST /api/v1/internal/auth/login/)
    supporting automated Gateway live evaluations (`evals/run_live_evals.py`).
    """

    LOGIN_URL = '/api/v1/internal/auth/login/'
    VALIDATE_URL = '/api/v1/internal/auth/validate-token/'

    def test_login_requires_valid_internal_secret(self, client, staff_user):
        payload = json.dumps({'username': staff_user.username, 'password': 'securepassword123'})
        res_missing = client.post(self.LOGIN_URL, data=payload, content_type='application/json')
        assert res_missing.status_code == 401

        res_wrong = client.post(
            self.LOGIN_URL,
            data=payload,
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET='wrong-secret',
        )
        assert res_wrong.status_code == 401

    def test_login_disallowed_methods(self, client):
        secret = settings.INTERNAL_API_SECRET
        assert client.get(self.LOGIN_URL, HTTP_X_INTERNAL_SECRET=secret).status_code == 405
        assert client.put(
            self.LOGIN_URL,
            data=json.dumps({'username': 'a', 'password': 'b'}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret,
        ).status_code == 405
        assert client.delete(self.LOGIN_URL, HTTP_X_INTERNAL_SECRET=secret).status_code == 405

    def test_login_malformed_or_missing_payload_returns_400(self, client):
        secret = settings.INTERNAL_API_SECRET
        for body in (
            'not-json',
            json.dumps(['list-not-dict']),
            json.dumps({'username': 'only_user'}),
            json.dumps({'username': '   ', 'password': 'secret'}),
            json.dumps({'username': 'staff_member', 'password': 'securepassword123', 'exp_minutes': '30'}),
            json.dumps({'username': 'staff_member', 'password': 'securepassword123', 'exp_minutes': True}),
        ):
            res = client.post(
                self.LOGIN_URL,
                data=body,
                content_type='application/json',
                HTTP_X_INTERNAL_SECRET=secret,
            )
            assert res.status_code == 400

    def test_login_invalid_credentials_and_inactive_staff_return_401(
        self, client, staff_user, inactive_staff_user
    ):
        secret = settings.INTERNAL_API_SECRET
        res_bad_pw = client.post(
            self.LOGIN_URL,
            data=json.dumps({'username': staff_user.username, 'password': 'wrong-password'}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert res_bad_pw.status_code == 401

        res_inactive = client.post(
            self.LOGIN_URL,
            data=json.dumps({'username': inactive_staff_user.username, 'password': 'password123'}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert res_inactive.status_code == 401

    def test_login_regular_non_staff_user_returns_403(self, client, regular_user):
        secret = settings.INTERNAL_API_SECRET
        res = client.post(
            self.LOGIN_URL,
            data=json.dumps({'username': regular_user.username, 'password': 'customerpassword123'}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert res.status_code == 403
        assert res.json().get('is_staff') is False

    def test_login_staff_user_mints_jwt_and_roundtrips_validate_token(self, client, staff_user):
        secret = settings.INTERNAL_API_SECRET
        res = client.post(
            self.LOGIN_URL,
            data=json.dumps({'username': staff_user.username, 'password': 'securepassword123'}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert res.status_code == 200
        data = res.json()
        assert data['access'] == data['token']
        assert data['token_type'] == 'Bearer'
        assert data['expires_in'] == 1800
        assert data['user'] == {
            'id': staff_user.id,
            'username': staff_user.username,
            'email': staff_user.email,
            'is_staff': True,
            'is_superuser': False,
        }

        # Round-trip verification against /api/v1/internal/auth/validate-token/
        res_val = client.post(
            self.VALIDATE_URL,
            data=json.dumps({'token': data['access']}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert res_val.status_code == 200
        assert res_val.json()['valid'] is True
        assert res_val.json()['user']['username'] == staff_user.username

    def test_login_clamps_exp_minutes_to_safe_bounds(self, client, staff_user):
        secret = settings.INTERNAL_API_SECRET
        res_high = client.post(
            self.LOGIN_URL,
            data=json.dumps({
                'username': staff_user.username,
                'password': 'securepassword123',
                'exp_minutes': 999,
            }),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert res_high.status_code == 200
        assert res_high.json()['expires_in'] == 3600

        res_low = client.post(
            self.LOGIN_URL,
            data=json.dumps({
                'username': staff_user.username,
                'password': 'securepassword123',
                'exp_minutes': 0,
            }),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert res_low.status_code == 200
        assert res_low.json()['expires_in'] == 60


@pytest.mark.django_db
class TestEnsureEvalStaffUserCommand:
    """Tests for `python manage.py ensure_eval_staff_user`."""

    def test_fails_when_env_vars_missing(self, monkeypatch):
        from django.core.management import call_command
        from django.core.management.base import CommandError

        monkeypatch.delenv('EVAL_STAFF_USERNAME', raising=False)
        monkeypatch.delenv('EVAL_STAFF_PASSWORD', raising=False)

        with pytest.raises(CommandError, match='EVAL_STAFF_USERNAME'):
            call_command('ensure_eval_staff_user')

        monkeypatch.setenv('EVAL_STAFF_USERNAME', 'eval_bot')
        with pytest.raises(CommandError, match='EVAL_STAFF_PASSWORD'):
            call_command('ensure_eval_staff_user')

    def test_creates_and_updates_low_privilege_eval_account(self, monkeypatch, client):
        from django.core.management import call_command

        monkeypatch.setenv('EVAL_STAFF_USERNAME', 'eval_staff_ci')
        monkeypatch.setenv('EVAL_STAFF_PASSWORD', 'InitialEvalPass!2027')
        monkeypatch.setenv('EVAL_STAFF_EMAIL', 'eval_ci@example.com')

        call_command('ensure_eval_staff_user')

        account = User.objects.get(username='eval_staff_ci')
        assert account.is_staff is True
        assert account.is_superuser is False
        assert account.is_active is True
        assert account.email == 'eval_ci@example.com'

        # Verify the newly provisioned account can mint a JWT immediately
        res = client.post(
            '/api/v1/internal/auth/login/',
            data=json.dumps({'username': 'eval_staff_ci', 'password': 'InitialEvalPass!2027'}),
            content_type='application/json',
            HTTP_X_INTERNAL_SECRET=settings.INTERNAL_API_SECRET,
        )
        assert res.status_code == 200
        assert res.json()['user']['is_superuser'] is False

        # Re-run idempotently with rotated password
        monkeypatch.setenv('EVAL_STAFF_PASSWORD', 'RotatedEvalPass!2027')
        call_command('ensure_eval_staff_user')
        assert User.objects.filter(username='eval_staff_ci').count() == 1
        account.refresh_from_db()
        assert account.check_password('RotatedEvalPass!2027')
        assert account.is_superuser is False

    def test_refuses_to_modify_existing_superuser(self, monkeypatch, superuser):
        from django.core.management import call_command
        from django.core.management.base import CommandError

        monkeypatch.setenv('EVAL_STAFF_USERNAME', superuser.username)
        monkeypatch.setenv('EVAL_STAFF_PASSWORD', 'AttemptedOverwrite!2027')

        with pytest.raises(CommandError, match='superuser'):
            call_command('ensure_eval_staff_user')

        superuser.refresh_from_db()
        assert superuser.is_superuser is True
        assert superuser.check_password('supersecretpassword123')
