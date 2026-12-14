"""Limits on Excel / PDF / PNG exports (SEC-11).

Exports are built inside the web request. Measured at 5,000 documents a single
export took 10-21 seconds and PNG export renders every PDF page into memory, so
a few repeated requests could tie up every server thread. Each export is checked
here first:

* row caps per format (PNG is far more expensive than Excel);
* a per-user rate limit (exports per minute).

When refused, the user is sent back to the on-screen page with a message
explaining how to narrow the filters.
"""
from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.shortcuts import redirect

_DEFAULT_LIMITS = {"xlsx": 20000, "pdf": 3000, "png": 200}


def row_limit(export_format):
    limits = {**_DEFAULT_LIMITS, **getattr(settings, "PORR_EXPORT_MAX_ROWS", {})}
    return limits.get(export_format, limits["pdf"])


def _back(request, target_path=None):
    params = request.GET.copy()
    params.pop("format", None)
    path = target_path or request.path
    return redirect(f"{path}?{params.urlencode()}" if params else path)


def export_refusal(request, export_format, row_count, *, back_to=None):
    """Return a redirect response if this export must be refused, else None."""
    limit = row_limit(export_format)
    if row_count > limit:
        messages.error(
            request,
            f"This {export_format.upper()} export would contain {row_count:,} rows, above the limit of "
            f"{limit:,}. Please narrow the filters (company, department, document type, status or dates) "
            "or choose Excel, which allows more rows.",
        )
        return _back(request, back_to)
    per_minute = getattr(settings, "PORR_EXPORTS_PER_MINUTE", 10)
    key = f"porr-export-rate:{request.user.pk}:{request.user.cif_number}"
    cache.add(key, 0, timeout=60)
    try:
        used = cache.incr(key)
    except ValueError:  # key expired between add and incr
        cache.set(key, 1, timeout=60)
        used = 1
    if used > per_minute:
        messages.error(request, "Too many exports in the last minute. Please wait a moment and try again.")
        return _back(request, back_to)
    return None
