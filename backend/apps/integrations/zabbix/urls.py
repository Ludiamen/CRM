"""Адреса интеграции Zabbix (PLAN-034, T-34004; FR-1201, FR-1203).

Маршрут приёма событий подключается в `config/urls.py` безусловно, как почтовый
адаптер: без интеграции заявки из Zabbix просто не принимаются.
"""
from django.urls import path

from apps.integrations.zabbix import views

app_name = "zabbix"

urlpatterns = [
    path("api/zabbix/events/", views.events, name="events"),
    # Страница настроек (T-34011): адрес постоянный, доступ — по праву `settings.portal`.
    path("settings/zabbix/", views.settings_page, name="settings"),
]
