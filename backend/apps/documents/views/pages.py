"""Страницы генератора документов (SPEC-031)."""
from django.apps import apps as django_apps
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.models import User
from apps.core.services import file_response, permissions
from apps.core.services.permissions import require_permission
from apps.core.views.common import flash, render_page

from ..models import DocumentTemplate, GeneratedDocument
from ..services import documents as service, templates
from ..services.templates import DocumentsError


@require_GET
@require_permission("documents.use")
def index(request):
    available = DocumentTemplate.objects.filter(active=True, file__status="clean").select_related("created_by")
    rows = service.list_for(request.user)
    return render_page(request, "documents/index.html", {
        "templates": available, "rows": rows,
        "can_manage": permissions.has_permission(request.user, "documents.manage")})


@require_http_methods(["GET", "POST"])
@require_permission("documents.manage")
def template_list(request):
    errors = {}
    if request.method == "POST":
        try:
            templates.create(request.user, request.FILES.get("file"), title=request.POST.get("title", ""),
                             ip=request.client_ip)
        except DocumentsError as error:
            errors[error.field or "form"] = error.message
        else:
            flash(request, "Шаблон загружен.")
            return redirect(reverse("documents:templates"))
    rows = DocumentTemplate.objects.select_related("created_by", "file").order_by("title")
    return render_page(request, "documents/templates.html", {"rows": rows, "errors": errors})


@require_POST
@require_permission("documents.manage")
def template_active(request, template_id):
    row = DocumentTemplate.objects.filter(pk=template_id).first()
    if row is None:
        raise Http404
    templates.set_active(request.user, row, request.POST.get("active") == "1", ip=request.client_ip)
    return redirect(reverse("documents:templates"))


@require_POST
@require_permission("documents.manage")
def template_delete(request, template_id):
    row = DocumentTemplate.objects.filter(pk=template_id).first()
    if row is None:
        raise Http404
    try:
        templates.delete(request.user, row, ip=request.client_ip)
        flash(request, "Шаблон удалён.")
    except DocumentsError as error:
        flash(request, error.message, error=True)
    return redirect(reverse("documents:templates"))


@require_POST
@require_permission("documents.use")
def generate(request, template_id):
    template = DocumentTemplate.objects.filter(pk=template_id).first()
    if template is None:
        raise Http404
    employee_id = request.POST.get("employee") or request.user.pk
    employee = User.objects.filter(pk=employee_id).first()
    if employee is None:
        raise Http404
    try:
        row = service.generate(request.user, template, employee, ip=request.client_ip)
    except DocumentsError as error:
        flash(request, error.message, error=True)
        return redirect(reverse("documents:index"))
    return redirect(reverse("documents:mine"))


@require_GET
@require_permission("documents.use")
def mine(request):
    rows = service.list_for(request.user)
    return render_page(request, "documents/mine.html", {"rows": rows})


@require_GET
@require_permission("documents.use")
def download(request, document_id):
    row = GeneratedDocument.objects.select_related("file").filter(pk=document_id).first()
    if row is None:
        raise Http404
    path = service.download_path(request.user, row)
    if path is None:
        raise Http404
    return file_response.download(row.file, row.name)


@require_POST
@require_permission("documents.use")
def to_disk(request, document_id):
    row = GeneratedDocument.objects.filter(pk=document_id).first()
    if row is None:
        raise Http404
    try:
        service.to_disk(request.user, row, request.POST.get("folder"))
    except DocumentsError as error:
        flash(request, error.message, error=True)
    else:
        flash(request, "Копия сохранена на Диск.")
    return redirect(reverse("documents:mine"))