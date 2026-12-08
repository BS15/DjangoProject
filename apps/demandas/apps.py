"""Caixa de entrada de demandas: pedidos de pagamento que chegam ao setor antes de virar processo."""

from django.apps import AppConfig


class DemandasConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.demandas"
    verbose_name = "Caixa de Entrada de Demandas"
