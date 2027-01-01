"""
apps.core.authentication.services

Service layer for staff authentication, JWT token validation, and token issuance.
Decoupled from HTTP transport to support internal microservices and testing.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.models import User

DEFAULT_STAFF_LOGIN_JWT_EXP_MINUTES = 30
MIN_STAFF_LOGIN_JWT_EXP_MINUTES = 1
MAX_STAFF_LOGIN_JWT_EXP_MINUTES = 60


def validate_staff_jwt_token(token: str) -> tuple[dict[str, Any], int]:
    """
    Validates a JWT token and verifies that the associated user exists,
    is active, and possesses staff (is_staff or is_superuser) permissions.

    Args:
        token (str): The JWT string to validate.

    Returns:
        tuple (dict, int): Response payload dictionary and HTTP status code.
    """
    if not token or not isinstance(token, str):
        return {'valid': False, 'error': 'Invalid token'}, 401

    try:
        payload = jwt.decode(
            token,
            getattr(settings, 'JWT_SECRET_KEY', settings.SECRET_KEY),
            algorithms=['HS256'],
        )
    except jwt.ExpiredSignatureError:
        return {'valid': False, 'error': 'Token has expired'}, 401
    except (jwt.InvalidTokenError, jwt.DecodeError):
        return {'valid': False, 'error': 'Invalid token'}, 401
    except Exception:
        return {'valid': False, 'error': 'Invalid token'}, 401

    # Extract user identity from payload
    user_id = payload.get('user_id') or payload.get('id') or payload.get('sub')
    username = payload.get('username')

    user = None
    if user_id is not None:
        try:
            if str(user_id).isdigit():
                user = User.objects.filter(id=int(user_id), is_active=True).first()
            else:
                user = User.objects.filter(username=str(user_id), is_active=True).first()
        except Exception:
            user = None

    if not user and username:
        user = User.objects.filter(username=str(username), is_active=True).first()

    if not user:
        return {'valid': False, 'error': 'User not found or inactive'}, 401

    # Check staff permissions
    if not (user.is_staff or user.is_superuser):
        return {
            'valid': False,
            'error': 'Forbidden: User does not have staff permissions',
            'is_staff': False,
        }, 403

    return {
        'valid': True,
        'user': {
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'is_staff': user.is_staff,
            'is_superuser': user.is_superuser,
        },
    }, 200


def generate_user_jwt_token(
    user: User,
    exp_minutes: int = 60,
    secret: str | None = None,
) -> str:
    """
    Helper to generate an HS256 JWT token for testing and internal service authentication.

    Args:
        user (User): Django User instance.
        exp_minutes (int): Expiration time in minutes from issuance (default 60).
        secret (str, optional): Custom secret key. Defaults to settings.SECRET_KEY.

    Returns:
        str: Encoded JWT string.
    """
    now = datetime.now(UTC)
    payload = {
        'user_id': user.id,
        'username': user.username,
        'email': user.email,
        'is_staff': bool(user.is_staff or user.is_superuser),
        'is_superuser': bool(user.is_superuser),
        'iat': int(now.timestamp()),
        'exp': int((now + timedelta(minutes=exp_minutes)).timestamp()),
    }
    signing_key = secret or getattr(settings, 'JWT_SECRET_KEY', settings.SECRET_KEY)
    return jwt.encode(payload, signing_key, algorithm='HS256')


def authenticate_staff_and_issue_jwt(
    username: str,
    password: str,
    exp_minutes: int = DEFAULT_STAFF_LOGIN_JWT_EXP_MINUTES,
) -> tuple[dict[str, Any], int]:
    """
    Authenticates Django credentials and mints a short-lived HS256 JWT for active
    staff accounts. Used by automated Gateway live evaluations (`evals/run_live_evals.py`).

    Returns:
        - 200: Valid active staff/superuser with `access` & `token` JWT fields.
        - 401: Invalid credentials or inactive user.
        - 403: Valid non-staff user.
    """
    if not username or not password:
        return {
            'error': 'Unauthorized',
            'detail': 'Invalid credentials or inactive account.',
        }, 401

    user = authenticate(username=username, password=password)
    if user is None or not user.is_active:
        return {
            'error': 'Unauthorized',
            'detail': 'Invalid credentials or inactive account.',
        }, 401

    if not (user.is_staff or user.is_superuser):
        return {
            'error': 'Forbidden',
            'detail': 'User does not have staff permissions.',
            'is_staff': False,
        }, 403

    effective_exp = max(
        MIN_STAFF_LOGIN_JWT_EXP_MINUTES,
        min(int(exp_minutes), MAX_STAFF_LOGIN_JWT_EXP_MINUTES),
    )
    token = generate_user_jwt_token(user, exp_minutes=effective_exp)
    return {
        'access': token,
        'token': token,
        'token_type': 'Bearer',
        'expires_in': effective_exp * 60,
        'user': {
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'is_staff': bool(user.is_staff),
            'is_superuser': bool(user.is_superuser),
        },
    }, 200
