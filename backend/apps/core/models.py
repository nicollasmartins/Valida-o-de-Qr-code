from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    """Trilha de auditoria raspada (LGPD): nunca guarda dados pessoais.

    ``meta`` é um JSON livre, mas por política NÃO pode conter nome, e-mail ou
    RA de participante — apenas ids opacos, UUIDs e flags. O IP do requisitante
    entra apenas como SHA-256 com salt (``ip_hash``).
    """

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="audit_logs",
    )
    actor_team = models.ForeignKey(
        "registry.Team",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="audit_logs",
    )
    action = models.CharField(max_length=64)
    target_type = models.CharField(max_length=40, null=True, blank=True)
    target_id = models.CharField(max_length=40, null=True, blank=True)
    meta = models.JSONField(default=dict, blank=True)
    ip_hash = models.CharField(max_length=64, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["action"]),
            models.Index(fields=["created_at"]),
            models.Index(fields=["target_type", "target_id"]),
        ]

    def __str__(self):
        return f"AuditLog[{self.action} @ {self.created_at.isoformat()}]"


class CertificateDelivery(models.Model):
    """Entrega de certificado por e-mail — registro opaco, sem nome/e-mail.

    A unicidade por (membro, sessão) impede reenvio acidental. O resultado da
    tentativa fica em ``status``/``error_code``; o código de erro é apenas o
    nome da exceção, para não vazar PII em logs ou no Admin.
    """

    STATUS_CHOICES = [("sent", "sent"), ("failed", "failed")]

    member = models.ForeignKey(
        "registry.Member",
        on_delete=models.PROTECT,
        related_name="certificate_deliveries",
    )
    session = models.ForeignKey(
        "registry.EventSession",
        on_delete=models.PROTECT,
        related_name="certificate_deliveries",
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="sent")
    error_code = models.CharField(max_length=64, blank=True, default="")
    sent_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-sent_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["member", "session"],
                name="uniq_certificate_delivery_member_session",
            )
        ]

    def __str__(self):
        return (
            f"CertificateDelivery[member={self.member_id}, session={self.session_id}]"
        )
