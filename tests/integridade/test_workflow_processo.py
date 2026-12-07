"""``workflows/processo_pagamento.yaml`` espelha as regras do modelo durante a fase ponte.

Enquanto ``Processo.status`` continua sendo o FK de catálogo, a definição só governa filas, cores
e navegação. Estes testes impedem que as duas fontes divirjam: rótulos, bloqueios, a fila de
contas a pagar e as rotas dos painéis.
"""

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models.processos import (
    STATUS_PROCESSO_BLOQUEADOS_FORM,
    STATUS_PROCESSO_BLOQUEADOS_TOTAL,
    STATUS_PROCESSO_CONTAS_A_PAGAR,
    STATUS_PROCESSO_SOMENTE_DOCUMENTOS,
    StatusProcesso,
)
from commons.ui.fluxo import PROCESSO_PAGAMENTO, definicao, rotulos_do_painel

pytestmark = pytest.mark.integridade


@pytest.fixture(scope="module")
def defn():
    d = definicao(PROCESSO_PAGAMENTO)
    assert d is not None, "workflows/processo_pagamento.yaml não carregou (rode manage.py workflow_validar)"
    return d


def _rotulos(defn, bloqueio):
    return {e.rotulo for e in defn.estados.values() if e.bloqueio == bloqueio}


def test_cada_status_do_modelo_tem_estado_com_o_mesmo_rotulo(defn):
    assert {e.rotulo for e in defn.estados.values()} == {s.value for s in StatusProcesso}


def test_bloqueios_coincidem_com_as_constantes_do_modelo(defn):
    assert _rotulos(defn, "total") == set(STATUS_PROCESSO_BLOQUEADOS_TOTAL)
    assert _rotulos(defn, "somente_documentos") == set(STATUS_PROCESSO_SOMENTE_DOCUMENTOS)
    assert _rotulos(defn, "total") | _rotulos(defn, "somente_documentos") | _rotulos(defn, "formulario") == set(
        STATUS_PROCESSO_BLOQUEADOS_FORM
    )


def test_estado_inicial_e_finais(defn):
    assert defn.estado_inicial.rotulo == StatusProcesso.A_EMPENHAR
    assert {e.rotulo for e in defn.estados.values() if e.final} == {
        StatusProcesso.ARQUIVADO, StatusProcesso.CANCELADO_ANULADO,
    }


def test_painel_contas_a_pagar_e_a_fila_do_modelo(defn):
    assert set(rotulos_do_painel(PROCESSO_PAGAMENTO, "contas_a_pagar")) == set(STATUS_PROCESSO_CONTAS_A_PAGAR)


def test_rotas_dos_paineis_existem(defn):
    for painel in defn.paineis.values():
        if painel.url:
            reverse(painel.url)
    sem_url = [p.codigo for p in defn.paineis.values() if p.menu and not p.url]
    assert not sem_url, f"painéis de menu sem url: {sem_url}"
