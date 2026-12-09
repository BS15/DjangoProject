"""Blocos de domínio do workflow ``demanda_entrada``.

Carregado por ``autodiscover_modules``. Quais blocos valem em cada transição está em
``workflows/demanda_entrada.yaml``; aqui só a regra.
"""

from __future__ import annotations

from apps.demandas.fluxo import ACOES_DEMANDA, DEMANDA_ENTRADA, ROTA_CAIXA
from commons.workflow.registro import guarda, registrar_uso

registrar_uso(DEMANDA_ENTRADA, acoes=ACOES_DEMANDA, rotas={ROTA_CAIXA})


@guarda("demanda_com_processo", "A demanda está ligada ao processo que a atende (criado ou já existente).")
def demanda_com_processo(obj):
    if obj.processo_id:
        return []
    return ["Crie o processo a partir da demanda ou escolha o processo existente ao qual ela será juntada."]
