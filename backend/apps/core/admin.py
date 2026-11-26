"""Admin somente leitura da trilha de auditoria (resumo fica no Admin)."""

from django.contrib import admin

from .models import AuditLog, CertificateDelivery


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "action",
        "actor",
        "actor_team",
        "target_type",
        "target_id",
    )
    list_filter = ("action", "target_type")
    search_fields = ("action", "target_id")
    readonly_fields = (
        "actor",
        "actor_team",
        "action",
        "target_type",
        "target_id",
        "meta",
        "ip_hash",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(CertificateDelivery)
class CertificateDeliveryAdmin(admin.ModelAdmin):
    """Somente leitura: evita reenvio manual e mantém a trilha opaca."""

    list_display = ("sent_at", "status", "member_ref", "session_ref", "error_code")
    list_filter = ("status", "session")
    readonly_fields = (
        "member_ref",
        "session_ref",
        "status",
        "error_code",
        "sent_at",
        "updated_at",
    )

    @admin.display(description="membro (id)")
    def member_ref(self, obj):
        return obj.member_id

    @admin.display(description="sessão (id)")
    def session_ref(self, obj):
        return obj.session_id

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
