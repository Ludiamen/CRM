"""Адреса генератора документов (SPEC-031)."""
from django.urls import path

from .views import pages

app_name = "documents"

urlpatterns = [
    path("documents/", pages.index, name="index"),
    path("documents/templates/", pages.template_list, name="templates"),
    path("documents/templates/<int:template_id>/active/", pages.template_active, name="template_active"),
    path("documents/templates/<int:template_id>/delete/", pages.template_delete, name="template_delete"),
    path("documents/templates/<int:template_id>/generate/", pages.generate, name="generate"),
    path("documents/mine/", pages.mine, name="mine"),
    path("documents/<int:document_id>/download/", pages.download, name="download"),
    path("documents/<int:document_id>/to-disk/", pages.to_disk, name="to_disk"),
]