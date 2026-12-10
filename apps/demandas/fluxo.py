"""Consultas da caixa de entrada à definição de workflow (``workflows/demanda_entrada.yaml``).

O código pergunta à definição em vez de fixar códigos de estado: chama as transições pela ``acao`` e
agrupa estados por ``etiquetas``. Mesmo padrão de ``apps/valores_receber/fluxo.py``.
"""

from __future__ import annotations

from apps.suprimentos.fluxo import (  # consultas genéricas, parametrizadas pelo workflow
    acao_disponivel,
    escolhas_de_estado,
    estado_final,
    estados_com_etiqueta,
    tem_etiqueta,
    usuario_pode,
    usuario_tem_papel_da_acao,
)

DEMANDA_ENTRADA = "demanda_entrada"

# Etiquetas de estado que o código consulta (documentadas no YAML).
NA_CAIXA = "na_caixa"
EDITAVEL = "editavel"

# Ações chamadas pelas telas e serviços (o system check avisa se faltarem na definição).
ACAO_ASSUMIR = "assumir"
ACAO_ACEITAR = "aceitar"
ACAO_DEVOLVER = "devolver"
ACAO_REGISTRAR_REENVIO = "registrar_reenvio"
ACAO_DESCARTAR = "descartar"
ACAO_RECEBER_REENVIO = "receber_reenvio"  # automática: correção chegou pelo sistema de processos
ACOES_DEMANDA = {ACAO_ASSUMIR, ACAO_ACEITAR, ACAO_DEVOLVER, ACAO_REGISTRAR_REENVIO, ACAO_DESCARTAR,
                 ACAO_RECEBER_REENVIO}
ROTA_CAIXA = "demandas:caixa_entrada"

__all__ = [
    "ACAO_ACEITAR", "ACAO_ASSUMIR", "ACAO_DESCARTAR", "ACAO_DEVOLVER", "ACAO_RECEBER_REENVIO", "ACAO_REGISTRAR_REENVIO", "ACOES_DEMANDA",
    "DEMANDA_ENTRADA", "EDITAVEL", "NA_CAIXA", "ROTA_CAIXA", "acao_disponivel", "escolhas_de_estado",
    "estado_final", "estados_com_etiqueta", "tem_etiqueta", "usuario_pode", "usuario_tem_papel_da_acao",
]
