"""Адреса групп (срез 021)."""
from django.urls import path

from apps.groups import views

app_name = "groups"

urlpatterns = [
    path("groups/", views.group_list, name="list"),
    path("groups/new/", views.group_new, name="new"),
    path("groups/<int:group_id>/", views.group_card, name="card"),
    path("groups/<int:group_id>/edit/", views.group_edit, name="edit"),
    path("groups/<int:group_id>/action/", views.group_action, name="action"),
    path("groups/<int:group_id>/flow/", views.group_flow, name="flow"),
]
