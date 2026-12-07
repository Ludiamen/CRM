"""Маршруты коллаб: список, приглашение и вход гостя (SPEC-033, срез 033)."""
from django.urls import path

from . import views

urlpatterns = [
    path("collab/", views.index, name="collab-index"),
    path("collab/join/", views.join_start, name="collab-join"),
    path("collab/join/exchange/", views.join_exchange, name="collab-join-exchange"),
    path("collab/join/password/", views.join_password, name="collab-join-password"),
    path("collab/login/", views.guest_login, name="collab-login"),
    path("collab/logout/", views.guest_logout, name="collab-logout"),
]