"""Blocos de domínio dos workflows ``verba_indenizatoria`` e ``prestacao_contas``.

Carregado por ``autodiscover_modules``. Quais blocos valem em cada transição está em
``workflows/verba_indenizatoria.yaml``; aqui só a regra.
"""

from __future__ import annotations

from commons.workflow.registro import condicao, efeito


def _e_diaria(obj) -> bool:
    return obj._meta.model_name == "diaria"


@condicao("verba_e_diaria", "A verba é uma diária.")
def verba_e_diaria(obj):
    return _e_diaria(obj)


@condicao("verba_nao_e_diaria", "A verba não é diária (jeton, reembolso ou auxílio).")
def verba_nao_e_diaria(obj):
    return not _e_diaria(obj)


@efeito("definir_autorizada", "Grava o indicador 'autorizada' da verba, quando o modelo o tem.")
def definir_autorizada(obj, *, contexto, valor):
    if hasattr(obj, "autorizada") and obj.autorizada != bool(valor):
        obj.autorizada = bool(valor)
        obj.save(update_fields=["autorizada"])


@efeito(
    "pagar_verbas_vinculadas",
    "Processo pago: as verbas indenizatórias vinculadas passam a PAGA (transição automática).",
)
def pagar_verbas_vinculadas(obj, *, contexto):
    from apps.verbas_indenizatorias.services.processo_integration import (
        pagar_verbas_do_processo,
    )

    pagar_verbas_do_processo(obj, contexto.usuario)
