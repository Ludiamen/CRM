"""Адреса раздела «Обратная связь» (SPEC-045)."""
from django.urls import path

from apps.feedback import views

app_name = "feedback"

urlpatterns = [
    path("feedback/", views.list_page, name="list"),
    path("feedback/new/", views.new_item, name="new"),
    path("feedback/backlog/", views.backlog, name="backlog"),
    path("feedback/polls/new/", views.new_poll, name="new_poll"),
    path("feedback/<int:item_id>/", views.card, name="card"),
    path("feedback/<int:item_id>/edit/", views.edit_item, name="edit"),
    path("feedback/<int:item_id>/support/", views.support_item, name="support"),
    path("feedback/<int:item_id>/comments/", views.comment_add, name="comment_add"),
    path("feedback/comments/<int:comment_id>/edit/", views.comment_edit, name="comment_edit"),
    path("feedback/comments/<int:comment_id>/delete/", views.comment_delete, name="comment_delete"),
    path("feedback/<int:item_id>/moderate/", views.moderate_item, name="moderate"),
    path("feedback/<int:item_id>/move/", views.move_item, name="move"),
    path("feedback/<int:item_id>/files/<int:attachment_id>/", views.file_download, name="file"),
    path("feedback/<int:item_id>/files/<int:attachment_id>/thumb/", views.file_thumb, name="thumb"),
]
