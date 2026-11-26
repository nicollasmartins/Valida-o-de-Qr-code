"""Propaga um X-Request-ID para logs e respostas (R9 sem PII)."""

import uuid

from django.http import HttpResponse


class RequestIdMiddleware:
    """Aceita o header do proxy ou gera um UUID opaco por requisição."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = request.META.get("HTTP_X_REQUEST_ID") or str(uuid.uuid4())
        request.META["HTTP_X_REQUEST_ID"] = request_id
        response: HttpResponse = self.get_response(request)
        response["X-Request-ID"] = request_id
        return response
