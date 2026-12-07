"""Guardiões compartilhados de regras de processo."""


def is_processo_selado(processo):
    """Retorna True quando o processo está em estágio pós-pagamento selado."""
    if not processo or processo.em_contingencia:
        return False

    from apps.pagamentos.domain_models.processos import (
        ESTADOS_PROCESSO_PAGOS_E_POSTERIORES,
    )

    return processo.estado in ESTADOS_PROCESSO_PAGOS_E_POSTERIORES


__all__ = ["is_processo_selado"]