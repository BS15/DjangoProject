"""Tax retention management views."""

from .actions import (
    agrupar_retencoes_action,
    confirmar_recolhimento_action,
    preparar_revisao_agrupamento_action,
)
from .panels import painel_impostos_view, revisar_agrupamento_retencoes_view

__all__ = [
    "agrupar_retencoes_action",
    "confirmar_recolhimento_action",
    "painel_impostos_view",
    "preparar_revisao_agrupamento_action",
    "revisar_agrupamento_retencoes_view",
]
