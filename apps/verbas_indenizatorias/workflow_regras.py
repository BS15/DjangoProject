"""Blocos de domínio dos workflows ``verba_indenizatoria`` e ``prestacao_contas``.

Carregado por ``autodiscover_modules``. Quais blocos valem em cada transição está em
``workflows/verba_indenizatoria.yaml``; aqui só a regra.
"""

from __future__ import annotations

from commons.workflow.registro import condicao, efeito, guarda


def _registrar_contingencia_diaria():
    """Diária é corrigível por contingência (workflows/contingencia.yaml)."""
    from apps.pagamentos import contingencias
    from apps.verbas_indenizatorias.models import Diaria
    from apps.verbas_indenizatorias.services.contingencia import (
        aplicar_contingencia_diaria,
        preparar_contingencia_diaria,
    )

    contingencias.registrar_aplicador(Diaria, preparar=preparar_contingencia_diaria, aplicar=aplicar_contingencia_diaria)


_registrar_contingencia_diaria()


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


@efeito(
    "acompanhar_reembolsos_da_diaria",
    "A diária leva junto o pedido de reembolso de combustível: o reembolso que está em `de` executa a "
    "mesma ação.",
)
def acompanhar_reembolsos_da_diaria(obj, *, contexto, acao, de):
    """O reembolso é pedido junto com a diária (solicitação extra e opcional) e segue a decisão dela."""
    if not _e_diaria(obj):
        return
    for reembolso in obj.reembolsos_combustivel.filter(estado=de):
        reembolso.transicionar(acao, contexto.usuario)


@guarda(
    "documento_fora_da_jurisdicao",
    "Diária fora da jurisdição tem o documento de autorização que a instalação exige "
    "(setting VERBAS_DOCUMENTO_EXIGIDO_FORA_JURISDICAO; vazio = sem exigência).",
)
def documento_fora_da_jurisdicao(obj):
    """Regra de instalação (ex.: CRECI-SC exige a autorização do COFECI para viagem fora de SC)."""
    from django.conf import settings

    if not _e_diaria(obj) or not getattr(obj, "fora_da_jurisdicao", False):
        return []
    nome = (getattr(settings, "VERBAS_DOCUMENTO_EXIGIDO_FORA_JURISDICAO", "") or "").strip()
    if not nome:
        return []
    if obj.documentos.filter(tipo__tipo_documento__iexact=nome).exists():
        return []
    return [f"Diária com destino fora da jurisdição: anexe o documento \"{nome}\" antes de seguir."]


def proponente_e_o_beneficiario(proponente_id, beneficiario) -> bool:
    """O proponente indicado é o próprio usuário do beneficiário (autoaprovação)."""
    usuario_id = getattr(beneficiario, "usuario_id", None)
    return bool(proponente_id and usuario_id and proponente_id == usuario_id)


@guarda("proponente_nao_e_beneficiario", "Quem autoriza a diária não é o próprio beneficiário.")
def proponente_nao_e_beneficiario(obj):
    if not _e_diaria(obj) or not proponente_e_o_beneficiario(obj.proponente_id, obj.beneficiario):
        return []
    return [(
        "O proponente não pode ser o próprio beneficiário: a diária precisa ser autorizada por outra "
        "pessoa. Indique outro proponente."
    )]
