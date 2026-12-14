"""Content Security Policy and Permissions-Policy headers (SEC-23 / CSP).

Scripts, styles, fonts and images may only come from the PoRR server itself;
inline <script> and on*= handlers are refused by the browser, so even if a bug
let an attacker inject markup, injected JavaScript would not run.

``style-src 'unsafe-inline'`` is kept because the templates use many inline
style attributes; inline styles cannot run code. Tighten later by moving them
into static CSS.
"""
from django.conf import settings

DEFAULT_CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        policy = getattr(settings, "PORR_CONTENT_SECURITY_POLICY", DEFAULT_CSP)
        if response.get("Content-Type", "").startswith("application/pdf"):
            # The HTML page policy can stop the browser's built-in PDF reader from
            # working, so PDFs are served without it. PDF content is protected
            # separately: uploads containing JavaScript or other active content are
            # rejected (documents/pdf_safety.py), and nosniff is always sent.
            policy = None
        header = ("Content-Security-Policy-Report-Only"
                  if getattr(settings, "PORR_CSP_REPORT_ONLY", False) else "Content-Security-Policy")
        if policy:
            response.headers.setdefault(header, policy)
        response.headers.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        return response
