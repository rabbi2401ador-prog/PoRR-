import os
from datetime import timedelta
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# Debug is OFF unless .env explicitly says DJANGO_DEBUG=True (fail closed).
DEBUG = os.getenv("DJANGO_DEBUG", "False").strip().lower() == "true"

# The secret key must come from the environment; there is no built-in fallback.
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "").strip()
_PLACEHOLDER_KEY_MARKERS = ("replace-with", "change-this", "change-before", "development-only")
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY is not set. Add it to .env. Generate one with: "
        'python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"'
    )
if not DEBUG and (
    len(SECRET_KEY) < 50 or any(marker in SECRET_KEY.lower() for marker in _PLACEHOLDER_KEY_MARKERS)
):
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY is too weak or is still the example placeholder. "
        "Use a random key of at least 50 characters when DJANGO_DEBUG is False."
    )

# Fernet key (or comma-separated keys, newest first) used to encrypt uploaded PDFs at rest.
PORR_ATTACHMENT_ENCRYPTION_KEY = os.getenv("PORR_ATTACHMENT_ENCRYPTION_KEY", "").strip()
if not DEBUG and not PORR_ATTACHMENT_ENCRYPTION_KEY:
    raise ImproperlyConfigured(
        "PORR_ATTACHMENT_ENCRYPTION_KEY must be set when DJANGO_DEBUG is False, so uploaded PDFs "
        "are encrypted at rest. Generate one with: python manage.py generate_attachment_key"
    )
ALLOWED_HOSTS = [x.strip() for x in os.getenv("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",") if x.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "organization",
    "dashboard",
    "documents",
    "audit",  # append-only audit trail
    "django_otp",  # two-factor sign-in (authenticator app codes)
    "django_otp.plugins.otp_totp",
    "axes",  # login brute-force protection (django-axes)
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Content-Security-Policy + Permissions-Policy headers on every response.
    "porr_project.security_headers.SecurityHeadersMiddleware",
    "accounts.middleware.RequestCacheMiddleware",  # per-request memo
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",  # adds request.user.is_verified()
    # Refuse oversized uploads (HTTP 413) before the request body is read.
    "porr_project.upload_limits.UploadSizeLimitMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    # Two-factor sign-in for privileged roles (before the password check to avoid redirect loops).
    "accounts.mfa.MfaEnforcementMiddleware",
    # New accounts must replace the administrator-set password (needs messages, so after it).
    "accounts.middleware.ForcePasswordChangeMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Must stay last: renders the lockout response.
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "porr_project.urls"

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {
        "context_processors": [
            "django.template.context_processors.request",
            "django.contrib.auth.context_processors.auth",
            "django.contrib.messages.context_processors.messages",
            "dashboard.context_processors.porr_notifications",
            "dashboard.context_processors.approval_queue_count",
        ],
    },
}]

WSGI_APPLICATION = "porr_project.wsgi.application"

if os.getenv("DB_ENGINE", "sqlite").lower() == "mysql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.getenv("DB_NAME", "porr_db"),
            "USER": os.getenv("DB_USER", "porr_app"),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "127.0.0.1"),
            "PORT": os.getenv("DB_PORT", "3306"),
            "OPTIONS": {
                "charset": "utf8mb4",
                # Reject invalid data instead of silently truncating it.
                "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
                "isolation_level": "read committed",
            },
            "CONN_MAX_AGE": 60,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    # Same 12-character minimum for account creation, password change and Django admin (SEC-18).
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = [
    # Must be first: refuses authentication while an account/IP is locked out.
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

# --- Login brute-force protection (django-axes) ---
# 5 failed attempts for the same CIF from the same IP address locks that
# combination for 15 minutes. A successful login clears the counter.
# Unlock early with:  python manage.py axes_reset_username <CIF>
AXES_FAILURE_LIMIT = int(os.getenv("AXES_FAILURE_LIMIT", "5"))
AXES_COOLOFF_TIME = timedelta(minutes=int(os.getenv("AXES_COOLOFF_MINUTES", "15")))
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_USERNAME_FORM_FIELD = "cif_number"
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_TEMPLATE = "accounts/locked_out.html"

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Asia/Dhaka"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "storage"

# --- Upload limits (SEC-09) ---
# A document has at most 2 PDFs totalling 25 MB; allow ~1 MB for form fields.
PORR_MAX_UPLOAD_REQUEST_BYTES = 26 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FILES = 2
# --- Export limits (SEC-11) ---
# Maximum rows per export format, and exports per user per minute.
PORR_EXPORT_MAX_ROWS = {
    "xlsx": int(os.getenv("PORR_EXPORT_MAX_ROWS_XLSX", "20000")),
    "pdf": int(os.getenv("PORR_EXPORT_MAX_ROWS_PDF", "3000")),
    "png": int(os.getenv("PORR_EXPORT_MAX_ROWS_PNG", "200")),
}
PORR_EXPORTS_PER_MINUTE = int(os.getenv("PORR_EXPORTS_PER_MINUTE", "10"))
FILE_UPLOAD_HANDLERS = [
    "porr_project.upload_limits.MaxUploadSizeHandler",  # aborts once the limit is passed
    "django.core.files.uploadhandler.MemoryFileUploadHandler",
    "django.core.files.uploadhandler.TemporaryFileUploadHandler",
]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"

# Secure defaults for deployment. HTTPS enforcement should be enabled
# only after the internal HTTPS endpoint and certificate are configured.
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
# Set PORR_CSP_REPORT_ONLY=True to test a policy change without enforcing it.
PORR_CSP_REPORT_ONLY = os.getenv("PORR_CSP_REPORT_ONLY", "False").strip().lower() == "true"

# --- Email (optional; expiry notifications are emailed when EMAIL_HOST is set) ---
EMAIL_HOST = os.getenv("EMAIL_HOST", "").strip()
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "True").strip().lower() == "true"
EMAIL_TIMEOUT = 20
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "") or "porr-noreply@localhost"
PORR_SEND_EMAIL = bool(EMAIL_HOST)
PORR_SITE_URL = os.getenv("PORR_SITE_URL", "").rstrip("/")  # used for links in emails
# "Expired" reminders cover documents that expired within this many days.
PORR_EXPIRED_LOOKBACK_DAYS = int(os.getenv("PORR_EXPIRED_LOOKBACK_DAYS", "30"))

# --- Cache (shared by all server processes on this machine) ---
# Used for the export rate limit. A file-based cache works across several
# waitress processes; use Redis/Memcached if the app runs on several servers.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": os.getenv("PORR_CACHE_DIR", str(BASE_DIR / ".cache")),
        "TIMEOUT": 300,
    }
}

# --- Two-factor sign-in (Phase 3) ---
# Roles that must use an authenticator app code after the password. Comma-separated;
# set to an empty value to switch off (e.g. on a developer machine).
PORR_MFA_REQUIRED_ROLES = [
    role.strip() for role in os.getenv("PORR_MFA_REQUIRED_ROLES", "ADMIN,SUPER_ADMIN").split(",") if role.strip()
]
OTP_TOTP_ISSUER = "IDLC PoRR"
# Tests switch MFA off by default; the MFA tests enable it explicitly.
TEST_RUNNER = "porr_project.test_runner.PorrTestRunner"

# --- Sessions (SEC-10) ---
# Signed-in sessions end after SESSION_IDLE_TIMEOUT_MINUTES of inactivity (each
# request extends it) and when the browser is closed.
SESSION_COOKIE_AGE = int(os.getenv("SESSION_IDLE_TIMEOUT_MINUTES", "30")) * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_SAMESITE = "Lax"

# --- HTTPS (SEC-10) ---
# Turn on with DJANGO_HTTPS=True once the server has a TLS certificate. Behind IIS
# or another reverse proxy that terminates TLS, also set DJANGO_BEHIND_PROXY=True
# (the proxy must set X-Forwarded-Proto) and list the public URL(s) in
# DJANGO_CSRF_TRUSTED_ORIGINS, e.g. https://porr.idlc.local
if os.getenv("DJANGO_HTTPS", "False").strip().lower() == "true":
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.getenv("DJANGO_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = os.getenv("DJANGO_HSTS_INCLUDE_SUBDOMAINS", "False").strip().lower() == "true"
    if os.getenv("DJANGO_BEHIND_PROXY", "False").strip().lower() == "true":
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
CSRF_TRUSTED_ORIGINS = [
    origin.strip() for origin in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if origin.strip()
]

# --- Logging (SEC-10) ---
# Security-relevant events go to the console and to logs/porr.log (rotated,
# 5 x 5 MB). Ship this file to the central log system in production.
LOG_DIR = Path(os.getenv("PORR_LOG_DIR", str(BASE_DIR / "logs")))
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"},
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(LOG_DIR / "porr.log"),
            "maxBytes": 5 * 1024 * 1024,
            "backupCount": 5,
            "encoding": "utf-8",
            "formatter": "standard",
            "delay": True,
        },
    },
    "loggers": {
        # Errors (HTTP 500), CSRF failures, disallowed hosts, suspicious operations.
        "django.request": {"handlers": ["console", "file"], "level": "ERROR", "propagate": False},
        "django.security": {"handlers": ["console", "file"], "level": "WARNING", "propagate": False},
        # Login lockouts and failed attempts (usernames/IPs are masked by axes).
        "axes": {"handlers": ["console", "file"], "level": "WARNING", "propagate": False},
        # Application security events (decryption failures, audit write failures).
        "porr.security": {"handlers": ["console", "file"], "level": "INFO", "propagate": False},
        "porr.audit": {"handlers": ["console", "file"], "level": "WARNING", "propagate": False},
    },
}
