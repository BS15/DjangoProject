"""Exceções do motor de workflow."""

from django.core.exceptions import ValidationError


class DefinicaoInvalida(Exception):
    """Definição de workflow (ou overlay) estruturalmente inválida. Impede a aplicação de subir."""

    def __init__(self, workflow: str, erros: list[str]):
        self.workflow = workflow
        self.erros = erros
        super().__init__(f"Workflow '{workflow}' inválido:\n- " + "\n- ".join(erros))


class TransicaoBloqueada(ValidationError):
    """Transição recusada: origem, papel, condição, justificativa, formulário ou guarda.

    Subclasse de ``ValidationError`` para que as views existentes (que já tratam
    ``ValidationError`` vindo de ``avancar_status``) continuem funcionando na migração.
    """

    def __init__(self, erros: list[str], *, transicao: str | None = None):
        self.erros = list(erros)
        self.transicao = transicao
        super().__init__(self.erros)


class WorkflowNaoEncontrado(LookupError):
    """Nenhuma definição carregada para o nome/versão pedido."""
