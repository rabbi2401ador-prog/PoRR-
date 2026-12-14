from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from porr_project.input_validation import clean_date
from porr_project.pagination import paginate

from .models import AuditEvent


@login_required
def audit_log(request):
    """Read-only audit trail for PoRR Desk and Super Admin, with filters."""
    if request.user.role not in ("ADMIN", "SUPER_ADMIN"):
        raise PermissionDenied
    events = AuditEvent.objects.all()

    action = request.GET.get("action", "")
    if action in AuditEvent.Action.values:
        events = events.filter(action=action)
    else:
        action = ""
    actor = request.GET.get("actor", "").strip()[:20]
    if actor:
        events = events.filter(actor_cif=actor)
    object_q = request.GET.get("object", "").strip()[:40]
    if object_q:
        events = events.filter(object_id=object_q)
    date_from = clean_date(request.GET.get("from"))
    date_to = clean_date(request.GET.get("to"))
    if date_from:
        events = events.filter(created_at__date__gte=date_from)
    if date_to:
        events = events.filter(created_at__date__lte=date_to)

    page_obj, page_query = paginate(request, events)
    return render(request, "audit/audit_log.html", {
        "events": page_obj.object_list,
        "page_obj": page_obj,
        "page_query": page_query,
        "action_choices": AuditEvent.Action.choices,
        "selected_action": action,
        "actor": actor,
        "object_q": object_q,
        "date_from": date_from,
        "date_to": date_to,
    })
