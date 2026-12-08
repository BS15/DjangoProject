"""Namespace de contratos pagos em parcelas (painel e ações)."""

from .actions import *
from .panels import *

__all__ = [
    "add_contrato_action",
    "add_contrato_view",
    "contrato_detail_view",
    "contratos_list_view",
    "edit_contrato_action",
]
