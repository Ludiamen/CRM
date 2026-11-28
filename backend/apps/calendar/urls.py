"""Адреса встреч (PLAN-016, T-16001). Все страницы среза — под `/meetings/`."""
from django.urls import path

from .views import events, grid, invitations, meetings, planner

app_name = "calendar"

urlpatterns = [
    path("meetings/", grid.index, name="index"),
    path("meetings/events/new/", events.event_new, name="event_new"),
    path("meetings/events/<int:pk>/", events.event_card, name="event"),
    path("meetings/events/<int:pk>/edit/", events.event_edit, name="event_edit"),
    path("meetings/events/<int:pk>/cancel/", events.event_cancel, name="event_cancel"),
    path("meetings/invitations/", invitations.invitations, name="invitations"),
    path("meetings/planner/", planner.planner, name="planner"),
    path("meetings/events/<int:event_pk>/meeting/", meetings.enable, name="meeting_enable"),
    path("meetings/<int:pk>/", meetings.page, name="meeting"),
    path("meetings/<int:pk>/state/", meetings.state, name="meeting_state"),
    path("meetings/<int:pk>/agenda/", meetings.agenda_save, name="meeting_agenda"),
    path("meetings/<int:pk>/agenda/<int:item>/delete/", meetings.agenda_delete, name="meeting_agenda_delete"),
    path("meetings/<int:pk>/agenda/<int:item>/move/", meetings.agenda_move, name="meeting_agenda_move"),
    path("meetings/<int:pk>/agenda/<int:item>/task/", meetings.agenda_task, name="meeting_agenda_task"),
    path("meetings/<int:pk>/agenda/<int:item>/done/", meetings.agenda_done, name="meeting_agenda_done"),
    path("meetings/<int:pk>/protocol/", meetings.protocol_save, name="meeting_protocol"),
    path("meetings/<int:pk>/protocol/<int:item>/delete/", meetings.protocol_delete,
         name="meeting_protocol_delete"),
    path("meetings/participants/<int:pk>/answer/", invitations.answer, name="answer"),
]
