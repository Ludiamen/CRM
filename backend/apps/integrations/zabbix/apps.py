from django.apps import AppConfig


class ZabbixConfig(AppConfig):
    name = "apps.integrations.zabbix"
    label = "zabbix"
    verbose_name = "Zabbix"

    def ready(self):
        from apps.integrations.zabbix.extensions import register_all

        register_all()