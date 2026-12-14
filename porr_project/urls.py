from django.contrib import admin
from django.urls import path
from accounts import views as account_views
from dashboard import views as dashboard_views
from dashboard import reporting as reporting_views
from documents import views as document_views
from organization import views as organization_views
from audit import views as audit_views
from accounts import mfa as mfa_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", account_views.login_view, name="login"),
    path("logout/", account_views.logout_view, name="logout"),
    path("account/change-password/", account_views.change_password_view, name="change_password"),
    path("account/mfa/setup/", mfa_views.mfa_setup, name="mfa_setup"),
    path("account/mfa/verify/", mfa_views.mfa_verify, name="mfa_verify"),
    path("dashboard/", dashboard_views.dashboard, name="dashboard"),
    path("reports/", dashboard_views.report_download, name="report_download"),
    path("documents/unique/", reporting_views.unique_document_list, name="unique_document_list"),
    path("notifications/<int:pk>/dismiss/", dashboard_views.dismiss_expiry_notification, name="dismiss_expiry_notification"),
    path("documents/", document_views.document_list, name="document_list"),
    path("documents/export/pdf/", document_views.document_register_export_pdf, name="document_register_export_pdf"),
    path("documents/export/excel/", document_views.document_register_export_excel, name="document_register_export_excel"),
    path("documents/new/", document_views.document_create, name="document_create"),
    path("documents/discontinued/", document_views.discontinue_list, name="discontinue_list"),
    path("documents/<int:pk>/toggle-discontinue/", document_views.toggle_discontinue, name="toggle_discontinue"),
    path("documents/<int:pk>/edit/", document_views.document_edit, name="document_edit"),
    path("documents/<int:pk>/review/", document_views.document_review, name="document_review"),
    path("documents/<int:pk>/approve/", document_views.document_approve, name="document_approve"),
    path("documents/<int:pk>/reject/", document_views.document_reject, name="document_reject"),
    path("attachments/<int:pk>/download/", document_views.attachment_download, name="attachment_download"),
    path("attachments/<int:pk>/view/", document_views.attachment_view, name="attachment_view"),
    path("approvals/", document_views.approval_queue, name="approval_queue"),
    path("documents/rejected/", document_views.rejected_documents, name="rejected_documents"),
    path("users/new/", account_views.create_user_view, name="create_user"),
    path("users/", account_views.user_list_view, name="user_list"),
    path("audit/", audit_views.audit_log, name="audit_log"),
    path("users/role-permissions/", account_views.role_permission_settings_view, name="role_permission_settings"),
    path("users/<int:pk>/assign-division/", account_views.assign_division_view, name="assign_division"),
    path("users/<int:pk>/toggle-status/", account_views.toggle_user_status, name="toggle_user_status"),
    path("users/departments/", account_views.departments_for_company, name="departments_for_company"),
    path("organization/divisions/", organization_views.division_list, name="division_list"),
    path("organization/divisions/new/", organization_views.division_create, name="division_create"),
    path("organization/divisions/<int:pk>/edit/", organization_views.division_edit, name="division_edit"),
    path("organization/divisions/<int:pk>/toggle-status/", organization_views.division_toggle_status, name="division_toggle_status"),
]
