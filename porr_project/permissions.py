"""Shared role checks."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

ADMIN_ROLES = frozenset({"ADMIN", "SUPER_ADMIN"})


def is_admin_user(user):
    return bool(user and user.is_authenticated and user.role in ADMIN_ROLES)


def admin_required(view):
    """
    PoRR Desk / Super Admin only. Anonymous users are sent to sign in; signed-in
    users without the role get HTTP 403 (``user_passes_test`` used to bounce them
    back to the login page, which looked like being signed out).
    """
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not is_admin_user(request.user):
            raise PermissionDenied("This page is available to PoRR Desk and Super Admin only.")
        return view(request, *args, **kwargs)

    return wrapper
