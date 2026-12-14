"""Force users whose password was set by an administrator to choose their own (SEC-18)."""
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse


class ForcePasswordChangeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and getattr(user, "must_change_password", False):
            # MFA pages stay reachable so the two checks never redirect to each other in a loop.
            allowed = {reverse("change_password"), reverse("logout"), reverse("mfa_setup"), reverse("mfa_verify")}
            if request.path not in allowed and not request.path.startswith("/static/"):
                messages.warning(request, "Please choose a new password before continuing. "
                                          "Your current password was set by an administrator.")
                return redirect("change_password")
        return self.get_response(request)


class RequestCacheMiddleware:
    """Gives each request its own small memo (see RolePermissionSettings.current)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from .models import _REQUEST_CACHE
        token = _REQUEST_CACHE.set({})
        try:
            return self.get_response(request)
        finally:
            _REQUEST_CACHE.reset(token)
