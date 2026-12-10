"""App das integrações externas: referências 1:1, fila de envios e o adaptador do sistema de processos."""

from django.apps import AppConfig


class IntegracoesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "commons.integracoes"
    label = "integracoes"
    verbose_name = "Integrações"

    def ready(self):
        """Descobre os tratadores de envio (``@tratador``) nos módulos ``integracao_sistema_processos``."""
        from django.utils.module_loading import autodiscover_modules

        autodiscover_modules("integracao_sistema_processos")
