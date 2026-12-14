import contextvars

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.db import models
from organization.models import Company, Department, Division


# Per-request memo (set up by accounts.middleware.RequestCacheMiddleware).
_REQUEST_CACHE = contextvars.ContextVar("porr_request_cache", default=None)


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, cif_number, password=None, **extra_fields):
        if not cif_number:
            raise ValueError("CIF Number is required.")
        user = self.model(cif_number=str(cif_number).strip(), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, cif_number, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", User.Role.SUPER_ADMIN)
        extra_fields.setdefault("is_active", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self.create_user(cif_number, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        UORM = "UORM", "User - UORM"
        HOD = "HOD", "Team ERM"
        DIVISION_HEAD = "DIVISION_HEAD", "BORG/SORG"
        ADMIN = "ADMIN", "PoRR Desk"
        SUPER_ADMIN = "SUPER_ADMIN", "Super Admin"

    username = None
    cif_number = models.CharField(max_length=20, unique=True)
    email = models.EmailField(unique=True)
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="users", null=True, blank=True)
    department = models.ForeignKey(
        Department, on_delete=models.PROTECT, related_name="users", null=True, blank=True
    )
    division = models.ForeignKey(
        Division, on_delete=models.PROTECT, related_name="head_users", null=True, blank=True
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.UORM)
    # Set when an administrator chooses the password (new accounts); the user
    # must pick their own password before using the system (SEC-18).
    must_change_password = models.BooleanField(default=False)

    USERNAME_FIELD = "cif_number"
    REQUIRED_FIELDS = ["email", "first_name", "last_name"]

    objects = UserManager()

    def __str__(self):
        return f"{self.cif_number} - {self.get_full_name() or self.email}"

    def save(self, *args, **kwargs):
        if self.role in [self.Role.UORM, self.Role.HOD] and (not self.company_id or not self.department_id):
            raise ValueError("UORM and HoD users must have a company and department assignment.")
        if self.role == self.Role.DIVISION_HEAD:
            # Division Head accounts may be created before their Division is assigned.
            # The Admin assigns exactly one active Division from User Management.
            if self.division_id:
                if not self.division.is_active:
                    raise ValueError("Division Head users must be assigned to an active Division.")
                self.company_id = self.division.company_id
            self.department_id = None
        elif self.division_id:
            raise ValueError("Only Division Head users may have a Division assignment.")
        if self.department_id and self.company_id:
            if self.department.company_id != self.company_id:
                raise ValueError("Selected department does not belong to the selected company.")
        super().save(*args, **kwargs)


class RolePermissionSettings(models.Model):
    """System-wide read-only visibility controls for Team ERM and BORG/SORG."""
    team_erm_global_read = models.BooleanField(default=True)
    team_erm_report_download = models.BooleanField(default=True)
    borg_sorg_global_read = models.BooleanField(default=False)
    borg_sorg_report_download = models.BooleanField(default=True)
    updated_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="role_permission_updates"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Role Permission Setting"
        verbose_name_plural = "Role Permission Settings"

    @classmethod
    def current(cls):
        # O8: looked up at most once per request (several views/helpers ask for it);
        # changes still apply from the very next request.
        cache = _REQUEST_CACHE.get()
        if cache is not None and "role_permissions" in cache:
            return cache["role_permissions"]
        obj, _ = cls.objects.get_or_create(pk=1)
        if cache is not None:
            cache["role_permissions"] = obj
        return obj

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        cache = _REQUEST_CACHE.get()
        if cache is not None:
            cache["role_permissions"] = self
