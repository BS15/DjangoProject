"""Testes para verbas_indenizatorias/validators.py (validar_vinculo_inicial_em_processo_selado)."""

import pytest
from django.core.exceptions import ValidationError

from apps.pagamentos.domain_models import ProcessoStatus
from apps.verbas_indenizatorias.validators import (
    validar_vinculo_inicial_em_processo_selado,
)


@pytest.mark.django_db
def test_processo_none_nao_bloqueia():
    """Processo None não deve bloquear o vínculo inicial."""
    validar_vinculo_inicial_em_processo_selado(None, "diária")


@pytest.mark.django_db
def test_processo_pre_pagamento_nao_bloqueia(processo_factory):
    processo = processo_factory(status=ProcessoStatus.AGUARDANDO_LIQUIDACAO)
    validar_vinculo_inicial_em_processo_selado(processo, "diária")


@pytest.mark.django_db
def test_processo_pago_bloqueia_vinculo(processo_factory):
    processo = processo_factory(status=ProcessoStatus.PAGO_EM_CONFERENCIA)
    with pytest.raises(ValidationError, match="pós-pagamento"):
        validar_vinculo_inicial_em_processo_selado(processo, "diária")


@pytest.mark.django_db
def test_processo_pago_em_contingencia_nao_bloqueia(processo_factory):
    processo = processo_factory(status=ProcessoStatus.PAGO_EM_CONFERENCIA)
    processo.em_contingencia = True
    processo.save(update_fields=["em_contingencia"])
    validar_vinculo_inicial_em_processo_selado(processo, "diária")


@pytest.mark.django_db
def test_label_aparece_na_mensagem_de_erro(processo_factory):
    processo = processo_factory(status=ProcessoStatus.PAGO_EM_CONFERENCIA)
    with pytest.raises(ValidationError) as exc_info:
        validar_vinculo_inicial_em_processo_selado(processo, "reembolso")
    assert "reembolso" in str(exc_info.value)


# ---------------------------------------------------------------- verificar_turnpike_diaria

from apps.verbas_indenizatorias.validators import (
    TRANSICOES_DIARIA,
    verificar_turnpike_diaria,
)


@pytest.mark.parametrize(
    ("origem", "destino"),
    [
        ("", "RASCUNHO"),
        ("", "SOLICITADA"),
        ("", "APROVADA"),
        ("RASCUNHO", "SOLICITADA"),
        ("SOLICITADA", "APROVADA"),
        ("APROVADA", "REVISADA"),
        ("REVISADA", "ENVIADA PARA PAGAMENTO"),
        ("ENVIADA PARA PAGAMENTO", "PAGA"),
        ("rascunho", "solicitada"),
    ],
)
def test_turnpike_aceita_caminho_canonico(origem, destino):
    assert verificar_turnpike_diaria(None, origem, destino) == []


@pytest.mark.parametrize(
    ("origem", "destino"),
    [
        ("RASCUNHO", "APROVADA"),
        ("APROVADA", "ENVIADA PARA PAGAMENTO"),
        ("REVISADA", "PAGA"),
        ("PAGA", "APROVADA"),
        ("CANCELADO / ANULADO", "RASCUNHO"),
        ("REJEITADA", "SOLICITADA"),
    ],
)
def test_turnpike_recusa_saltos(origem, destino):
    erros = verificar_turnpike_diaria(None, origem, destino)
    assert erros and "Transição inválida" in erros[0]


def test_turnpike_recusa_status_de_origem_desconhecido():
    erros = verificar_turnpike_diaria(None, "EM ANÁLISE", "APROVADA")
    assert erros and "desconhecido" in erros[0]


def test_todo_destino_do_grafo_tambem_e_origem():
    """Nenhum status alcançável fica sem entrada própria no grafo (evita turnpike 'cego')."""
    destinos = {d for alvos in TRANSICOES_DIARIA.values() for d in alvos}
    assert destinos <= set(TRANSICOES_DIARIA)
