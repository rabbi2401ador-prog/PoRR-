from django.contrib import admin

from .models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    """Read-only view: audit events can never be added, changed or deleted."""
    list_display = ("created_at", "actor_cif", "actor_role", "action", "object_type", "object_id", "object_repr", "ip_address")
    list_filter = ("action", "actor_role", "object_type")
    search_fields = ("actor_cif", "object_id", "object_repr", "description")
    date_hierarchy = "created_at"
    readonly_fields = [f.name for f in AuditEvent._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
