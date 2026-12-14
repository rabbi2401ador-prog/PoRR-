def porr_notifications(request):
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {"porr_notifications": [], "porr_notification_count": 0}
    if request.user.role not in {"UORM", "DIVISION_HEAD"}:
        return {"porr_notifications": [], "porr_notification_count": 0}
    from .models import ExpiryNotification
    items = ExpiryNotification.objects.filter(recipient=request.user, is_dismissed=False).select_related("document").order_by("-created_at")[:20]
    return {"porr_notifications": items, "porr_notification_count": items.count()}


def approval_queue_count(request):
    """Pending approval count for the PoRR Desk and Super Admin navigation."""
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {"approval_queue_count": 0}
    if request.user.role not in {"ADMIN", "SUPER_ADMIN"}:
        return {"approval_queue_count": 0}
    from documents.models import Document
    count = Document.objects.filter(
        workflow_status=Document.WorkflowStatus.PENDING,
        is_deleted=False,
        is_discontinued=False,
    ).count()
    return {"approval_queue_count": count}
