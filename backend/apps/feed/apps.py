from django.apps import AppConfig


class FeedConfig(AppConfig):
    name = "apps.feed"
    label = "feed"
    verbose_name = "Лента"

    def ready(self):
        from apps.core import events
        from apps.feed.extensions import register_all
        from apps.feed.services import task_source

        register_all()
        task_source.register()
        events.subscribe("tasks.task_source_created", task_source.mark)
