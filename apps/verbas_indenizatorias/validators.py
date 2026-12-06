"""Validadores de domínio para verbas indenizatórias."""

from django.core.exceptions import ValidationError as DjangoValidationError

from apps.verbas_indenizatorias.constants import (
    STATUS_VERBA_APROVADA,
    STATUS_VERBA_CANCELADA,
    STATUS_VERBA_PAGA,
    STATUS_VERBA_RASCUNHO,
    STATUS_VERBA_REJEITADA,
    STATUS_VERBA_REVISADA,
    STATUS_VERBA_SOLICITADA,
)
from commons.shared.processo_guards import is_processo_selado

STATUS_VERBA_ENVIADA_PAGAMENTO = "ENVIADA PARA PAGAMENTO"


def validar_vinculo_inicial_em_processo_selado(processo, entidade_label):
    """Bloqueia criação de verba já vinculada a processo pós-pagamento."""
    if is_processo_selado(processo):
        raise DjangoValidationError(
            {
                "processo": (
                    f"Cadastro bloqueado: não é permitido vincular {entidade_label} "
                    "a processo em estágio pós-pagamento. "
                    "Use fluxo de contingência aprovado para ajustes."
                )
            }
        )


# Grafo canônico de status da diária (docs/fluxos/diarias.md, diagrama de estados).
# Chave = status atual ('' = diária recém-criada, sem status); valor = destinos permitidos.
TRANSICOES_DIARIA = {
    '': [STATUS_VERBA_RASCUNHO, STATUS_VERBA_SOLICITADA, STATUS_VERBA_APROVADA],
    STATUS_VERBA_RASCUNHO: [STATUS_VERBA_SOLICITADA, STATUS_VERBA_CANCELADA],
    STATUS_VERBA_SOLICITADA: [STATUS_VERBA_APROVADA, STATUS_VERBA_REJEITADA, STATUS_VERBA_CANCELADA],
    STATUS_VERBA_APROVADA: [STATUS_VERBA_REVISADA, STATUS_VERBA_SOLICITADA, STATUS_VERBA_CANCELADA],
    STATUS_VERBA_REVISADA: [STATUS_VERBA_ENVIADA_PAGAMENTO, STATUS_VERBA_CANCELADA],
    STATUS_VERBA_ENVIADA_PAGAMENTO: [STATUS_VERBA_PAGA, STATUS_VERBA_REVISADA, STATUS_VERBA_APROVADA, STATUS_VERBA_CANCELADA],
    STATUS_VERBA_PAGA: [STATUS_VERBA_CANCELADA],
    STATUS_VERBA_REJEITADA: [],
    STATUS_VERBA_CANCELADA: [],
}


def verificar_turnpike_diaria(diaria, status_anterior, novo_status_str):
    """Valida transições de status permitidas para diárias.

    A função retorna lista de erros; quando vazia, a transição está autorizada.
    Status de origem fora do grafo canônico é recusado (não há transição
    implícita a partir de um estado desconhecido).
    """
    novo_status_upper = (novo_status_str or '').strip().upper()
    status_anterior_upper = (status_anterior or '').strip().upper()

    if status_anterior_upper not in TRANSICOES_DIARIA:
        mensagem = (
            f"Status atual '{status_anterior_upper}' desconhecido no fluxo de diárias; "
            "transição não permitida."
        )
        return [mensagem]

    permitidas = TRANSICOES_DIARIA[status_anterior_upper]
    if novo_status_upper not in permitidas:
        mensagem = (
            f"Transição inválida de '{status_anterior_upper or 'NOVA'}' para '{novo_status_upper}'. "
            f"Transições permitidas: {', '.join(permitidas) or 'nenhuma'}."
        )
        return [mensagem]
    return []


__all__ = [
    "TRANSICOES_DIARIA",
    "validar_vinculo_inicial_em_processo_selado",
    "verificar_turnpike_diaria",
]