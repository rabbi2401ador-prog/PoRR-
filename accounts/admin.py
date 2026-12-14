from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ("cif_number",)
    list_display = ("cif_number", "first_name", "last_name", "email", "company", "department", "borg_sorg", "role", "is_active")
    search_fields = ("cif_number", "first_name", "last_name", "email")

    @admin.display(description="BORG/SORG")
    def borg_sorg(self, obj):
        return obj.division
    fieldsets = (
        (None, {"fields": ("cif_number", "password")}),
        ("Personal information", {"fields": ("first_name", "last_name", "email")}),
        ("Organisation & access", {"fields": ("company", "department", "division", "role")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("cif_number", "email", "first_name", "last_name", "company", "department", "division", "role", "password1", "password2")}),
    )
