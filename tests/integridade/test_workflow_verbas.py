"""Integridade dos workflows ``verba_indenizatoria`` e ``prestacao_contas`` (Fase 3 do plano).

- ``EstadoVerba`` (códigos gravados e usados no código) é igual aos estados do YAML;
- toda transição comum tem uma ação no código que a aciona; as automáticas são disparadas pelo
  efeito ``pagar_verbas_vinculadas`` do processo; ``rejeitar`` ainda não tem tela;
- os quatro modelos de verba e a prestação apontam para o workflow certo.
"""

from __future__ import annotations

import pytest

from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import (
    AuxilioRepresentacao,
    Diaria,
    Jeton,
    PrestacaoContasDiaria,
    ReembolsoCombustivel,
)
from commons.workflow.api import get_workflow
from tests.integridade.test_caracterizacao_workflow_processo import _grafo_acoes

pytestmark = pytest.mark.integridade

# Previstas no grafo, ainda sem tela que as acione.
SEM_TELA = {"rejeitar"}


def test_estado_verba_igual_ao_yaml():
    definicao = get_workflow("verba_indenizatoria").definicao
    assert {e.value: e.label for e in EstadoVerba} == {c: e.rotulo for c, e in definicao.estados.items()}


@pytest.mark.parametrize("modelo", [Diaria, ReembolsoCombustivel, Jeton, AuxilioRepresentacao])
def test_modelos_de_verba_usam_o_workflow_compartilhado(modelo):
    assert get_workflow(modelo).nome == "verba_indenizatoria"
    assert modelo.INICIAR_AO_CRIAR is True


def test_prestacao_usa_o_proprio_workflow():
    definicao = get_workflow(PrestacaoContasDiaria).definicao
    assert definicao.nome == "prestacao_contas"
    assert {PrestacaoContasDiaria.ESTADO_ABERTA, PrestacaoContasDiaria.ESTADO_ENCERRADA,
            PrestacaoContasDiaria.ESTADO_ACEITA} == set(definicao.estados)


@pytest.mark.parametrize("workflow", ["verba_indenizatoria", "prestacao_contas"])
def test_toda_transicao_comum_tem_acao(workflow):
    definicao = get_workflow(workflow).definicao
    usadas = {nome for item in _grafo_acoes() for nome in item["transicoes"]}
    comuns = {n for n, t in definicao.transicoes.items() if not t.automatica}
    assert comuns - usadas - SEM_TELA == set()


def test_transicoes_automaticas_sao_so_as_de_pagamento():
    definicao = get_workflow("verba_indenizatoria").definicao
    assert {n for n, t in definicao.transicoes.items() if t.automatica} == {"pagar", "pagar_vinculo_direto"}


def test_processo_pago_propaga_por_efeito():
    """As transições do processo que entram em PAGO disparam ``pagar_verbas_vinculadas``."""
    from apps.pagamentos.domain_models import Processo

    definicao = get_workflow(Processo).definicao
    pagas = {e.codigo for e in definicao.estados.values() if e.rotulo.upper().startswith("PAGO")}
    for nome, transicao in definicao.transicoes.items():
        entra_em_pago = transicao.destino in pagas and not all(o in pagas for o in transicao.origens)
        if entra_em_pago:
            efeitos = {r.nome for r in transicao.efeitos}
            assert "pagar_verbas_vinculadas" in efeitos, nome
