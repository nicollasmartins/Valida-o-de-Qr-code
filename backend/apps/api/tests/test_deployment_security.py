"""Testes das configurações de deploy (CORS, security headers, throttles, check)."""

import io
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.throttling import SimpleRateThrottle

from .helpers import api_override_settings


@api_override_settings(
    DEBUG=False,
    ALLOWED_HOSTS=["testserver"],
    SECURE_SSL_REDIRECT=False,
    SECURE_HSTS_SECONDS=31536000,
    SECURE_HSTS_INCLUDE_SUBDOMAINS=True,
    SECURE_HSTS_PRELOAD=True,
    SECURE_CONTENT_TYPE_NOSNIFF=True,
    SECURE_REFERRER_POLICY="no-referrer",
    X_FRAME_OPTIONS="DENY",
)
class SecurityHeadersTests(TestCase):
    def test_django_headers_and_request_id(self):
        response = self.client.get("/api/v1/health", secure=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        self.assertIn("max-age=31536000", response["Strict-Transport-Security"])
        self.assertIn("includeSubDomains", response["Strict-Transport-Security"])
        self.assertIn("preload", response["Strict-Transport-Security"])
        self.assertTrue(response.headers.get("X-Request-ID"))


@api_override_settings(
    DEBUG=False,
    ALLOWED_HOSTS=["testserver"],
    SECURE_SSL_REDIRECT=False,
    CORS_ALLOWED_ORIGINS=["https://pwa.example.com"],
)
class CorsTests(TestCase):
    def test_allowed_origin_receives_header(self):
        response = self.client.get(
            "/api/v1/credentials/public-key",
            HTTP_ORIGIN="https://pwa.example.com",
        )
        self.assertEqual(
            response["Access-Control-Allow-Origin"], "https://pwa.example.com"
        )
        self.assertIn("origin", response["Vary"].lower())

    def test_unknown_origin_is_not_reflected(self):
        response = self.client.get(
            "/api/v1/credentials/public-key",
            HTTP_ORIGIN="https://atacante.example.com",
        )
        self.assertNotIn("Access-Control-Allow-Origin", response)


class ThrottleScopeTests(TestCase):
    def setUp(self):
        # DRF vincula THROTTLE_RATES ao importar; patch no dict garante o escopo.
        patched = patch.dict(
            SimpleRateThrottle.THROTTLE_RATES,
            {"staff_login": "1/minute", "register": "1/minute"},
        )
        patched.start()
        self.addCleanup(patched.stop)
        cache.clear()

    def test_staff_login_scope_throttles_second_attempt(self):
        payload = {"username": "inexistente", "password": "SenhaForte123!"}
        first = self.client.post(
            "/api/v1/auth/staff/login", payload, content_type="application/json"
        )
        self.assertEqual(first.status_code, 401)

        second = self.client.post(
            "/api/v1/auth/staff/login", payload, content_type="application/json"
        )
        self.assertEqual(second.status_code, 429)
        self.assertEqual(second.json()["code"], "throttled")

    def test_scopes_are_independent(self):
        staff = self.client.post(
            "/api/v1/auth/staff/login",
            {"username": "inexistente", "password": "SenhaForte123!"},
            content_type="application/json",
        )
        register = self.client.post(
            "/api/v1/teams/register", {}, content_type="application/json"
        )

        self.assertEqual(staff.status_code, 401)
        self.assertEqual(register.status_code, 400)


@override_settings(
    DEBUG=False,
    SECRET_KEY="deploy-check-secret-key-0123456789-abcdefghijklmnopqrstuvwxyz",
    ALLOWED_HOSTS=["checkin.example.com"],
    SECURE_SSL_REDIRECT=True,
    SECURE_HSTS_SECONDS=31536000,
    SECURE_HSTS_INCLUDE_SUBDOMAINS=True,
    SECURE_HSTS_PRELOAD=True,
    SESSION_COOKIE_SECURE=True,
    CSRF_COOKIE_SECURE=True,
    SECURE_REFERRER_POLICY="no-referrer",
    SECURE_CONTENT_TYPE_NOSNIFF=True,
    X_FRAME_OPTIONS="DENY",
    SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
)
class DeployCheckTests(TestCase):
    def test_check_deploy_without_warnings(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        call_command(
            "check",
            deploy=True,
            fail_level="WARNING",
            stdout=stdout,
            stderr=stderr,
        )
        self.assertIn("no issues", stdout.getvalue())
