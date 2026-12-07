"""Маршруты коллаб: список, приглашение, вход гостя, чат, задачи и диск (SPEC-033, срез 033).

Литеральные пути (`/collab/new/`, `/collab/join/…`, `/collab/login/`) стоят
раньше путей с номерами, чтобы `new` не читался как номер коллабы.
"""
from django.urls import path

from . import views

urlpatterns = [
    path("collab/", views.index, name="collab-index"),
    path("collab/new/", views.new_collab, name="collab-new"),
    path("collab/join/", views.join_start, name="collab-join"),
    path("collab/join/exchange/", views.join_exchange, name="collab-join-exchange"),
    path("collab/join/password/", views.join_password, name="collab-join-password"),
    path("collab/login/", views.guest_login, name="collab-login"),
    path("collab/logout/", views.guest_logout, name="collab-logout"),
    path("collab/<int:collab_id>/", views.collab_page, name="collab-page"),
    path("collab/<int:collab_id>/rename/", views.rename_collab, name="collab-rename"),
    path("collab/<int:collab_id>/delete/", views.delete_collab, name="collab-delete"),
    path("collab/<int:collab_id>/members/", views.members_page, name="collab-members"),
    path("collab/<int:collab_id>/members/<int:user_id>/role/", views.member_role, name="collab-member-role"),
    path("collab/<int:collab_id>/members/<int:user_id>/remove/", views.member_remove,
         name="collab-member-remove"),
    path("collab/<int:collab_id>/leave/", views.leave_collab, name="collab-leave"),
    path("collab/<int:collab_id>/invites/", views.invites_page, name="collab-invites"),
    path("collab/<int:collab_id>/invites/<int:invite_id>/reissue/", views.invite_reissue,
         name="collab-invite-reissue"),
    path("collab/<int:collab_id>/invites/<int:invite_id>/revoke/", views.invite_revoke,
         name="collab-invite-revoke"),
    path("collab/<int:collab_id>/chat/", views.chat_page, name="collab-chat"),
    path("collab/<int:collab_id>/messages/", views.message_send, name="collab-message-send"),
    path("collab/<int:collab_id>/messages/<int:message_id>/delete/", views.message_delete,
         name="collab-message-delete"),
    path("collab/<int:collab_id>/tasks/", views.task_create, name="collab-task-create"),
    path("collab/<int:collab_id>/tasks/<int:task_id>/", views.task_page, name="collab-task"),
    path("collab/<int:collab_id>/tasks/<int:task_id>/status/", views.task_status,
         name="collab-task-status"),
    path("collab/<int:collab_id>/disk/", views.disk_page, name="collab-disk"),
    path("collab/<int:collab_id>/disk/upload/", views.disk_upload, name="collab-disk-upload"),
    path("collab/<int:collab_id>/disk/file/<int:file_id>/download/", views.disk_download,
         name="collab-disk-download"),
]