"""
apps/core/authentication/views.py

Internal API HTTP controllers for staff JWT token issuance and validation.
Secured by InternalSecretMiddleware.
"""

import json

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.core.authentication.services import (
    DEFAULT_STAFF_LOGIN_JWT_EXP_MINUTES,
    authenticate_staff_and_issue_jwt,
    validate_staff_jwt_token,
)


@csrf_exempt
def validate_token_view(request):
    """
    POST /api/v1/internal/auth/validate-token/

    Request Body:
        {
            "token": "<jwt_token_string>"
        }

    Returns:
        - 200: Valid staff/admin user
        - 400: Missing/malformed token payload or invalid JSON
        - 401: Expired, invalid token, or inactive user
        - 403: Valid user but lacks staff permissions
        - 405: Method not allowed (non-POST)
    """
    if request.method != 'POST':
        return JsonResponse(
            {
                'error': 'Method Not Allowed',
                'detail': f'Method {request.method} not allowed. Must be POST.',
            },
            status=405,
        )

    try:
        body_content = request.body.decode('utf-8') if isinstance(request.body, bytes) else str(request.body)
        data = json.loads(body_content)
    except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
        return JsonResponse(
            {
                'error': 'Bad Request',
                'detail': 'Missing or invalid token parameter.',
            },
            status=400,
        )

    if not isinstance(data, dict):
        return JsonResponse(
            {
                'error': 'Bad Request',
                'detail': 'Missing or invalid token parameter.',
            },
            status=400,
        )

    token = data.get('token')
    if not token or not isinstance(token, str) or not token.strip():
        return JsonResponse(
            {
                'error': 'Bad Request',
                'detail': 'Missing or invalid token parameter.',
            },
            status=400,
        )

    response_data, status_code = validate_staff_jwt_token(token.strip())
    return JsonResponse(response_data, status=status_code)


@csrf_exempt
def staff_login_token_view(request):
    """
    POST /api/v1/internal/auth/login/

    Authenticates an active staff account and mints a short-lived HS256 JWT.
    Protected by InternalSecretMiddleware (`X-Internal-Secret`).

    Request Body:
        {
            "username": "<staff_username>",
            "password": "<staff_password>",
            "exp_minutes": 30  # optional, clamped to [1, 60]
        }

    Returns:
        - 200: Short-lived JWT (`access`, `token`, `token_type`, `expires_in`, `user`)
        - 400: Malformed JSON or missing/invalid credentials payload
        - 401: Invalid credentials or inactive user
        - 403: Authenticated user lacks staff permissions
        - 405: Method not allowed (non-POST)
    """
    if request.method != 'POST':
        return JsonResponse(
            {
                'error': 'Method Not Allowed',
                'detail': f'Method {request.method} not allowed. Must be POST.',
            },
            status=405,
        )

    try:
        body_content = request.body.decode('utf-8') if isinstance(request.body, bytes) else str(request.body)
        data = json.loads(body_content)
    except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
        return JsonResponse(
            {
                'error': 'Bad Request',
                'detail': 'Invalid JSON payload.',
            },
            status=400,
        )

    if not isinstance(data, dict):
        return JsonResponse(
            {
                'error': 'Bad Request',
                'detail': 'Expected a JSON object with username and password.',
            },
            status=400,
        )

    username = data.get('username')
    password = data.get('password')
    if (
        not isinstance(username, str)
        or not username.strip()
        or not isinstance(password, str)
        or not password
    ):
        return JsonResponse(
            {
                'error': 'Bad Request',
                'detail': 'Both username and password are required.',
            },
            status=400,
        )

    raw_exp = data.get('exp_minutes', DEFAULT_STAFF_LOGIN_JWT_EXP_MINUTES)
    if isinstance(raw_exp, bool) or not isinstance(raw_exp, int):
        return JsonResponse(
            {
                'error': 'Bad Request',
                'detail': 'exp_minutes must be an integer.',
            },
            status=400,
        )

    response_data, status_code = authenticate_staff_and_issue_jwt(
        username=username.strip(),
        password=password,
        exp_minutes=raw_exp,
    )
    return JsonResponse(response_data, status=status_code)
