"""Адреса раздела «Мессенджер» (срез 008).

Каркас T-8001: список пуст, включение адресов не меняет поведения портала; адреса добавляет Этап 3.
T-8203: страница «Написать» (`/messenger/?to=`), поиск людей и создание личного диалога.
Срез 032 (T-32004): страницы «Настройки → Чат-боты» — литеральный `/settings/bots/new/` раньше
путей с номерами ботов (CONTRACT-008, 10.1).
"""
from django.urls import path

from apps.messenger.views import (bots, bot_api, chats, files, mentions, messages, notifications, pages, pins, reactions,
                                  reminders, settings)

app_name = "messenger"

urlpatterns = [
    # Литеральные пути раньше путей с номерами (CONTRACT-008, 10.1)
    path("messenger/", pages.page, name="home"),
    path("messenger/list/", pages.list_fragment, name="list"),
    path("messenger/notifications/", notifications.notifications, name="notifications"),
    path("messenger/people/", chats.people, name="people"),
    path("messenger/mentions/", mentions.suggest, name="mentions"),
    path("messenger/chats/", chats.create, name="chats"),
    path("messenger/chats/<int:chat_id>/", pages.chat, name="chat"),
    path("messenger/chats/<int:chat_id>/messages/", messages.messages_view, name="messages"),
    path("messenger/chats/<int:chat_id>/read/", chats.mark_read, name="read"),
    path("messenger/chats/<int:chat_id>/pin/", pins.toggle_chat, name="pin_chat"),
    path("messenger/chats/<int:chat_id>/pin-message/", pins.pin_message, name="pin_message"),
    path("messenger/chats/<int:chat_id>/unpin-message/", pins.unpin_message, name="unpin_message"),
    path("messenger/chats/<int:chat_id>/search/", messages.chat_search, name="chat_search"),
    path("messenger/files/", files.upload, name="files"),
    path("messenger/files/<int:file_id>/delete/", files.remove, name="file_delete"),
    path("messenger/files/<int:file_id>/", files.download, name="file"),
    path("messenger/files/<int:file_id>/thumb/", files.thumb, name="thumb"),
    path("messenger/messages/<int:message_id>/reaction/", reactions.set_reaction, name="message_react"),
    path("messenger/messages/<int:message_id>/edit/", messages.edit, name="message_edit"),
    path("messenger/messages/<int:message_id>/delete/", messages.delete, name="message_delete"),
    path("messenger/messages/<int:message_id>/remind/", reminders.set_reminder, name="message_remind"),
    path("messenger/messages/<int:message_id>/remind/cancel/", reminders.cancel_reminder,
         name="message_remind_cancel"),
    path("messenger/chats/<int:chat_id>/members/", chats.members_change, name="members"),
    path("messenger/chats/<int:chat_id>/leave/", chats.leave, name="leave"),
    path("messenger/chats/<int:chat_id>/delete/", chats.delete, name="delete"),
    path("settings/messenger/", settings.settings_page, name="settings"),
    # Чат-боты (срез 032, T-32004): литеральный `/new/` раньше путей с номерами
    path("settings/bots/", bots.list_page, name="bots"),
    path("settings/bots/new/", bots.new_page, name="bot_new"),
    path("settings/bots/<int:bot_id>/", bots.detail, name="bot"),
    path("settings/bots/<int:bot_id>/token/", bots.rotate, name="bot_token"),
    path("settings/bots/<int:bot_id>/delete/", bots.delete, name="bot_delete"),
    path("settings/bots/<int:bot_id>/general/", bots.general, name="bot_general"),
    # API бота (срез 032, T-32014/T-32015): `/api/bots/…` входит в префиксы модуля мессенджера,
    # авторизация — Bearer-токен бота, CSRF для этих адресов отключён (план 032, «API бота»)
    path("api/bots/messages/", bot_api.send_message, name="bot_api_message"),
    path("api/bots/commands/", bot_api.register_command, name="bot_api_commands"),
    path("api/bots/commands/<str:name>/", bot_api.remove_command, name="bot_api_command"),
]
