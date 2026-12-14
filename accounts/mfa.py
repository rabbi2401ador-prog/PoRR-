"""Two-factor sign-in with an authenticator app (TOTP) for privileged roles.

Roles listed in settings.PORR_MFA_REQUIRED_ROLES (default: PoRR Desk and Super
Admin) must, after their password:
  * the first time - scan a QR code into an authenticator app (Microsoft /
    Google Authenticator, etc.) and confirm one 6-digit code (setup page);
  * every sign-in  - enter the current 6-digit code (verify page).
Until then every other page redirects to these pages. Wrong codes are
throttled by django-otp (increasing delay) and audited.
Lost phone: python manage.py reset_mfa <CIF>  (then the user sets up again).
"""
import base64
import io

import qrcode
import qrcode.image.svg
from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django_otp import login as otp_login
from django_otp.plugins.otp_totp.models import TOTPDevice

from audit.models import AuditEvent
from audit.services import record


def mfa_required_for(user):
    return bool(user and user.is_authenticated and user.role in getattr(settings, "PORR_MFA_REQUIRED_ROLES", []))


def confirmed_device(user):
    return TOTPDevice.objects.filter(user=user, confirmed=True).first()


class MfaEnforcementMiddleware:
    """Send privileged users to set up / enter their code before anything else."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if mfa_required_for(user) and not user.is_verified():
            setup_url, verify_url = reverse("mfa_setup"), reverse("mfa_verify")
            allowed = {setup_url, verify_url, reverse("logout")}
            if request.path not in allowed and not request.path.startswith("/static/"):
                return redirect(verify_url if confirmed_device(user) else setup_url)
        return self.get_response(request)


class TokenForm(forms.Form):
    token = forms.RegexField(
        regex=r"^\d{6}$", max_length=6, label="6-digit code",
        error_messages={"invalid": "Enter the 6-digit code shown in your authenticator app."},
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric",
                                      "class": "form-control form-control-lg text-center", "autofocus": True}),
    )


def _qr_svg_data_uri(text):
    image = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=2)
    buffer = io.BytesIO()
    image.save(buffer)
    return "data:image/svg+xml;base64," + base64.b64encode(buffer.getvalue()).decode()


def _manual_key(device):
    return " ".join(base64.b32encode(device.bin_key).decode().rstrip("=")[i:i + 4]
                    for i in range(0, 32, 4))


@login_required
def mfa_setup(request):
    if not mfa_required_for(request.user):
        return redirect("dashboard")
    if confirmed_device(request.user):
        return redirect("mfa_verify" if not request.user.is_verified() else "dashboard")
    device, _ = TOTPDevice.objects.get_or_create(
        user=request.user, confirmed=False, defaults={"name": "Authenticator app"},
    )
    form = TokenForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        allowed, _info = device.verify_is_allowed()
        if allowed and device.verify_token(form.cleaned_data["token"]):
            device.confirmed = True
            device.save(update_fields=["confirmed"])
            otp_login(request, device)
            record(request, AuditEvent.Action.MFA_ENROLLED, request.user)
            messages.success(request, "Two-factor sign-in is now active for your account.")
            return redirect("dashboard")
        record(request, AuditEvent.Action.MFA_FAILED, request.user,
               description="Wrong code during setup" if allowed else "Too many wrong codes during setup (throttled)")
        form.add_error("token", "That code is not correct. Check the time on your phone and try the newest code."
                       if allowed else "Too many wrong codes. Wait a little and try again with the newest code.")
    return render(request, "accounts/mfa_setup.html", {
        "form": form, "qr_data_uri": _qr_svg_data_uri(device.config_url), "manual_key": _manual_key(device),
    })


@login_required
def mfa_verify(request):
    if not mfa_required_for(request.user) or request.user.is_verified():
        return redirect("dashboard")
    device = confirmed_device(request.user)
    if device is None:
        return redirect("mfa_setup")
    form = TokenForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        allowed, _info = device.verify_is_allowed()
        if allowed and device.verify_token(form.cleaned_data["token"]):
            otp_login(request, device)
            record(request, AuditEvent.Action.MFA_VERIFIED, request.user)
            return redirect("dashboard")
        record(request, AuditEvent.Action.MFA_FAILED, request.user,
               description="Wrong code" if allowed else "Too many wrong codes (throttled)")
        form.add_error("token", "That code is not correct." if allowed else
                       "Too many wrong codes. Wait a little and try again with the newest code.")
    return render(request, "accounts/mfa_verify.html", {"form": form})
