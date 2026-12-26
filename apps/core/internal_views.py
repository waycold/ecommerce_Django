"""
apps/core/internal_views.py

Internal API HTTP controllers for raw read-only SQL execution sandbox and
versioned store business policies.
Secured by InternalSecretMiddleware and consumed by AI Agents.
"""

import json

from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from apps.core.services.sql_sandbox_service import execute_safe_sql_sandbox
from apps.core.services.store_policies_service import etag_matches, get_store_policies_payload


@csrf_exempt
def raw_sql_sandbox_view(request):
    """
    POST /api/v1/internal/query/raw-read/

    Request Body:
        {
            "query": "SELECT category_id, COUNT(*) FROM product_item GROUP BY category_id;"
        }

    Returns:
        JsonResponse: 200 with columns, rows, execution_time_ms; 400 on invalid or unsafe queries; 405 on non-POST.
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
        data = json.loads(body_content) if body_content else {}
    except Exception:
        return JsonResponse(
            {
                'error': 'Bad Request',
                'detail': 'Invalid JSON body in request.',
            },
            status=400,
        )

    query_str = data.get('query') or data.get('sql') or ""
    result, status_code = execute_safe_sql_sandbox(raw_query=query_str)
    return JsonResponse(result, status=status_code)


@require_http_methods(['GET'])
def store_policies_view(request):
    """
    GET /api/v1/internal/store/policies/

    Returns the store's commercial policies Markdown document with a SHA-256 ETag.
    Responds with 304 Not Modified when If-None-Match matches the current ETag.
    """
    payload = get_store_policies_payload()
    quoted_etag = f'"{payload["etag"]}"'

    if etag_matches(request.headers.get('If-None-Match'), payload['etag']):
        response = HttpResponse(status=304)
        response['ETag'] = quoted_etag
        return response

    response = JsonResponse(payload, status=200)
    response['ETag'] = quoted_etag
    return response
