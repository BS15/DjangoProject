"""Guardiões compartilhados de regras de processo."""


def is_processo_selado(processo):
    """True quando o processo está num estado ``selado: true`` do workflow (pós-pagamento)."""
    if not processo or processo.em_contingencia:
        return False

    from apps.pagamentos.fluxo import esta_selado

    return esta_selado(processo)


__all__ = ["is_processo_selado"]
