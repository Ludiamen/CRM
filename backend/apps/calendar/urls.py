"""Адреса встреч (PLAN-016, T-16001). Все страницы среза — под `/meetings/`."""
from django.urls import path

from .views import grid

app_name = "calendar"

urlpatterns = [
    path("meetings/", grid.index, name="index"),
]
