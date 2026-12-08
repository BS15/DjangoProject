"""Consultas dos valores a receber à definição de workflow (``workflows/valor_a_receber.yaml``).

O código pergunta à definição em vez de fixar códigos de estado: chama as transições pela ``acao`` e
agrupa estados por ``etiquetas``. Mesmo padrão de ``apps/suprimentos/fluxo.py``.
"""

from __future__ import annotations

from apps.suprimentos.fluxo import (  # mesmas consultas genéricas, parametrizadas pelo workflow
    acao_disponivel,
    escolhas_de_estado,
    estado_final,
    estados_com_etiqueta,
    tem_etiqueta,
    usuario_pode,
    usuario_tem_papel_da_acao,
)

VALOR_A_RECEBER = "valor_a_receber"

# Etiquetas de estado que o código consulta (documentadas no YAML).
EDITAVEL = "editavel"
ACEITA_RECEBIMENTO = "aceita_recebimento"
EM_ABERTO = "em_aberto"
CONTRADITORIO = "contraditorio"

# Ações chamadas pelas telas e serviços (o system check avisa se faltarem na definição).
ACAO_NOTIFICAR = "notificar"
ACAO_REGISTRAR_DEFESA = "registrar_defesa"
ACAO_REJEITAR_DEFESA = "rejeitar_defesa"
ACAO_ACOLHER_DEFESA = "acolher_defesa"
ACAO_DISPENSAR_CONTRADITORIO = "dispensar_contraditorio"
ACAO_QUITAR = "quitar"
ACAO_CANCELAR = "cancelar"
ACAO_DESCARTAR = "descartar"  # automática: o fluxo de origem desfaz o que ele mesmo gerou
ACOES_VALOR_A_RECEBER = {
    ACAO_NOTIFICAR, ACAO_REGISTRAR_DEFESA, ACAO_REJEITAR_DEFESA, ACAO_ACOLHER_DEFESA, ACAO_QUITAR, ACAO_CANCELAR,
    ACAO_DESCARTAR, ACAO_DISPENSAR_CONTRADITORIO,
}
ROTA_LISTA = "valores_receber:lista"

# Estado de entrada do acerto regular (A RECEBER): o primeiro estado de entrada com a etiqueta.


def estado_de_entrada_cobranca() -> str:
    from commons.workflow.carregador import repositorio

    defn = repositorio().obter(VALOR_A_RECEBER)
    for estado in defn.estados_de_entrada:
        if ACEITA_RECEBIMENTO in estado.etiquetas:
            return estado.codigo
    raise LookupError("Nenhum estado de entrada com a etiqueta 'aceita_recebimento' em valor_a_receber.")


__all__ = [
    "ACAO_ACOLHER_DEFESA", "ACAO_CANCELAR", "ACAO_DESCARTAR", "ACAO_DISPENSAR_CONTRADITORIO", "ACAO_NOTIFICAR", "ACAO_QUITAR", "ACAO_REGISTRAR_DEFESA",
    "ACAO_REJEITAR_DEFESA", "ACEITA_RECEBIMENTO", "ACOES_VALOR_A_RECEBER", "CONTRADITORIO", "EDITAVEL",
    "EM_ABERTO", "ROTA_LISTA", "VALOR_A_RECEBER", "acao_disponivel", "escolhas_de_estado", "estado_de_entrada_cobranca",
    "estado_final", "estados_com_etiqueta", "tem_etiqueta", "usuario_pode", "usuario_tem_papel_da_acao",
]
