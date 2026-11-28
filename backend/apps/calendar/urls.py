"""Адреса встреч (PLAN-016, T-16001). Все страницы среза — под `/meetings/`."""
from django.urls import path

from .views import events, grid, invitations, planner

app_name = "calendar"

urlpatterns = [
    path("meetings/", grid.index, name="index"),
    path("meetings/events/new/", events.event_new, name="event_new"),
    path("meetings/events/<int:pk>/", events.event_card, name="event"),
    path("meetings/events/<int:pk>/edit/", events.event_edit, name="event_edit"),
    path("meetings/events/<int:pk>/cancel/", events.event_cancel, name="event_cancel"),
    path("meetings/invitations/", invitations.invitations, name="invitations"),
    path("meetings/planner/", planner.planner, name="planner"),
    path("meetings/participants/<int:pk>/answer/", invitations.answer, name="answer"),
]
