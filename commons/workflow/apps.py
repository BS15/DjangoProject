"""Configuração do app do motor de workflow."""

from django.apps import AppConfig


class WorkflowConfig(AppConfig):
    """Motor de workflow configurável (ver docs/arquitetura/plano_reestruturacao_workflow.md)."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "commons.workflow"
    label = "workflow"
    verbose_name = "Motor de Workflow"

    def ready(self):
        """Registra guardas/condições nativas, descobre as dos apps e liga os system checks."""
        from django.utils.module_loading import autodiscover_modules

        from . import checks, guardas  # noqa: F401  (registro por efeito colateral)

        # Cada app de domínio pode ter um módulo ``workflow_regras.py`` com guardas, efeitos,
        # condições, guardas obrigatórias e precedência de marcos.
        autodiscover_modules("workflow_regras")
