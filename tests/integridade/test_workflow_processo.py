"""``workflows/processo_pagamento.yaml`` e ``EstadoProcesso`` descrevem os mesmos estados.

Desde a Fase 2, ``Processo.estado`` guarda o código do estado e só o motor o muda. O enum
``EstadoProcesso`` fica como catálogo tipado desses códigos (para filtros e comparações no código
Python); estes testes impedem que ele e a definição divirjam: códigos, rótulos, estados iniciais e
finais, a fila de contas a pagar e as rotas dos painéis.
"""

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models.processos import (
    ESTADOS_PROCESSO_CONTAS_A_PAGAR,
    ESTADOS_PROCESSO_PAGOS_E_POSTERIORES,
    EstadoProcesso,
    Processo,
)
from commons.ui.fluxo import PROCESSO_PAGAMENTO, definicao, estados_do_painel

pytestmark = pytest.mark.integridade


@pytest.fixture(scope="module")
def defn():
    d = definicao(PROCESSO_PAGAMENTO)
    assert d is not None, "workflows/processo_pagamento.yaml não carregou (rode manage.py workflow_validar)"
    return d


def test_enum_tem_os_codigos_e_rotulos_da_definicao(defn):
    assert {codigo: e.rotulo for codigo, e in defn.estados.items()} == {
        s.value: s.label for s in EstadoProcesso
    }


def test_modelo_usa_a_definicao_do_processo():
    assert Processo.WORKFLOW == PROCESSO_PAGAMENTO


def test_estado_inicial_entradas_e_finais(defn):
    assert defn.estado_inicial.codigo == EstadoProcesso.A_EMPENHAR
    assert {e.codigo for e in defn.estados_de_entrada} == {
        EstadoProcesso.A_EMPENHAR, EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO,
    }
    assert {e.codigo for e in defn.estados.values() if e.final} == {
        EstadoProcesso.ARQUIVADO, EstadoProcesso.CANCELADO_ANULADO,
    }


def test_bloqueio_total_nao_final_esta_sob_o_selo_pos_pagamento(defn):
    """Todo estado não final com bloqueio total no YAML está sob o selo pós-pagamento."""
    total = {c for c, e in defn.estados.items() if e.bloqueio == "total" and not e.final}
    assert total <= set(ESTADOS_PROCESSO_PAGOS_E_POSTERIORES)


def test_painel_contas_a_pagar_e_a_fila_do_modelo(defn):
    assert set(estados_do_painel(PROCESSO_PAGAMENTO, "contas_a_pagar")) == set(ESTADOS_PROCESSO_CONTAS_A_PAGAR)


def test_rotas_dos_paineis_existem(defn):
    for painel in defn.paineis.values():
        if painel.url:
            reverse(painel.url)
    sem_url = [p.codigo for p in defn.paineis.values() if p.menu and not p.url]
    assert not sem_url, f"painéis de menu sem url: {sem_url}"
