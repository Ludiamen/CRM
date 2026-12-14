from django.urls import path

from . import views

urlpatterns = [
    path("automation/", views.rules_list, name="automation-list"),
    path("automation/new/", views.rule_new, name="automation-new"),
    path("automation/<int:pk>/edit/", views.rule_edit, name="automation-edit"),
    path("automation/<int:pk>/toggle/", views.rule_toggle, name="automation-toggle"),
    path("automation/runs/", views.runs, name="automation-runs"),
    path("automation/robots/", views.robots_list, name="automation-robots"),
    path("automation/robots/new/", views.robot_new, name="automation-robot-new"),
    path("automation/robots/<int:pk>/edit/", views.robot_edit, name="automation-robot-edit"),
    path("automation/robots/<int:pk>/toggle/", views.robot_toggle, name="automation-robot-toggle"),
    path("automation/robots/runs/", views.robot_runs, name="automation-robot-runs"),
]
