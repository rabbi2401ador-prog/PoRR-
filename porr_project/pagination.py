"""Server-side pagination for long HTML lists (registers, queues, unique list).

Rendering every row made the admin register a 9 MB page that took 6-15 s at
5,000 documents. Exports (Excel/PDF/PNG) are NOT paginated — they still
contain every row; only the on-screen tables are split into pages.
"""
from django.core.paginator import Paginator

PAGE_SIZE = 100


def paginate(request, items, per_page=PAGE_SIZE):
    """
    Return ``(page_obj, page_query)`` for ``items`` (a list or a queryset).

    ``page_query`` is the current query string without ``page``, so page links
    keep every active filter. Invalid or out-of-range ``?page=`` values fall
    back to a valid page instead of raising an error.
    """
    page_obj = Paginator(items, per_page).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return page_obj, params.urlencode()
