from django.apps import AppConfig


class InventarioConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "inventario"
    verbose_name = "Inventario El Gran Poeta"

    def ready(self):
        from . import auditoria  # noqa: F401  (registra las señales de login/logout)
