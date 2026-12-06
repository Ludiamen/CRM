"""Адреса опросов (SPEC-029)."""
from django.urls import path

from apps.polls import views

app_name = "polls"

urlpatterns = [
    path("polls/", views.list_page, name="list"),
    path("polls/new/", views.new, name="new"),
]
