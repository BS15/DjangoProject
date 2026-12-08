"""Valores a receber: todo dinheiro que volta ao conselho (devolução de credor, ressarcimento de servidor)."""

from django.apps import AppConfig


class ValoresReceberConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.valores_receber"
    verbose_name = "Valores a Receber"

    def ready(self):
        from . import receptores  # noqa: F401  (conecta sinais de outros fluxos)
