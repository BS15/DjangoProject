"""System check: definições e overlays inválidos impedem a aplicação de subir."""

from django.core import checks


@checks.register("workflow")
def verificar_definicoes(app_configs=None, **kwargs):
    from .carregador import carregar

    _, falhas = carregar()
    return [
        checks.Error(
            f"Workflow '{falha.workflow}' inválido.",
            hint="\n".join(falha.erros),
            obj=falha.workflow,
            id="workflow.E001",
        )
        for falha in falhas
    ]
