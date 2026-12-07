"""Blocos de domínio dos workflows ``verba_indenizatoria`` e ``prestacao_contas``.

Carregado por ``autodiscover_modules``. Quais blocos valem em cada transição está em
``workflows/verba_indenizatoria.yaml``; aqui só a regra.
"""

from __future__ import annotations

from commons.workflow.registro import condicao, efeito, guarda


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


@guarda("verba_com_valor", "A verba tem valor maior que zero.")
def verba_com_valor(obj):
    if obj.valor_total and obj.valor_total > 0:
        return []
    if _e_diaria(obj):
        return [(
            "A diária está sem valor: o cargo do beneficiário não tem valor unitário na tabela de verbas "
            "indenizatórias. Cadastre o valor na tabela antes da revisão."
        )]
    return ["A verba está sem valor."]
