"""Settings somente para validação local sem PostgreSQL (CI/Windows).

NÃO usar em produção: o projeto usa PostgreSQL 18 (constraints/checks e
`sslmode`). A suíte roda aqui para validar regras de domínio quando não há
servidor Postgres disponível.
"""

from .settings import *  # noqa: F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "test-validation.sqlite3",  # noqa: F405
    }
}

# O cliente de teste do Django usa http://testserver. Produção continua com
# redirect HTTPS; aqui desligamos apenas o middleware para não transformar
# POST esperado (201/400/401) em 301.
DEBUG = True
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
SECURE_SSL_REDIRECT = False

# PostgreSQL implementa estas constraints; SQLite não suporta `nulls distinct`
# (django.db.models.W047). Os dois testes que dependem disso são skipados.
SILENCED_SYSTEM_CHECKS = ["models.W047"]
