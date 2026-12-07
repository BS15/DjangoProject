"""Jornada: cadastro de processo (pagamentos/add_process.html) com o backend real.

"Extraorçamentário" e "enviar para A Empenhar" são mutuamente exclusivos; com qualquer um deles
marcado, os campos de empenho ficam desabilitados e vazios. Sem nenhum, o empenho informado na
capa leva o processo direto para A Pagar.
"""

from datetime import date

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso, Processo
from tests.conftest import status_de
from tests.e2e.navegador_django import navegador

pytestmark = pytest.mark.django_db

CAMPOS_EMPENHO = ("#id_processo-n_nota_empenho", "#id_processo-data_empenho", "#id_processo-ano_exercicio")
EXTRA = "#id_processo-extraorcamentario"
A_EMPENHAR = "#id_trigger_a_empenhar"


@pytest.fixture
def catalogos(builder):
    return {
        "credor": builder.credor(nome="Fornecedor Novo Processo"),
        "tipo": builder.tipo_pagamento("CONTAS FIXAS"),
        "forma": builder.forma_pagamento("PIX"),
    }


@pytest.fixture
def pagina(personas, catalogos):
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("pagamentos:processo_create"))
        yield pagina
        pagina.assert_sem_problemas()


def _desabilitados(page):
    return [page.is_disabled(c) for c in CAMPOS_EMPENHO]


def _preencher_capa(pagina, catalogos):
    page = pagina.page
    page.select_option("#id_processo-credor", str(catalogos["credor"].pk))
    page.select_option("#id_processo-tipo_pagamento", str(catalogos["tipo"].pk))
    page.select_option("#id_processo-forma_pagamento", str(catalogos["forma"].pk))
    page.fill("#id_processo-data_vencimento", "2026-03-10")
    page.fill("#id_processo-detalhamento", "Conta de luz da sede")


def _salvar(pagina):
    pagina.agir("salva processo", pagina.page.click, "#mainForm button[type=submit]")


def test_extraorcamentario_e_a_empenhar_sao_exclusivos_e_bloqueiam_empenho(pagina):
    page = pagina.page
    if page.is_checked(A_EMPENHAR):
        pagina.agir("desmarca A Empenhar", page.uncheck, A_EMPENHAR)
    assert _desabilitados(page) == [False, False, False]
    page.fill("#id_processo-n_nota_empenho", "2026NE000001")

    pagina.agir("marca extraorçamentário", page.check, EXTRA)
    assert _desabilitados(page) == [True, True, True]
    assert page.input_value("#id_processo-n_nota_empenho") == ""

    pagina.agir("marca A Empenhar", page.check, A_EMPENHAR)
    assert not page.is_checked(EXTRA)
    assert _desabilitados(page) == [True, True, True]

    pagina.agir("desmarca A Empenhar", page.uncheck, A_EMPENHAR)
    assert _desabilitados(page) == [False, False, False]


def test_enviar_para_a_empenhar_cria_processo_em_a_empenhar(pagina, catalogos):
    _preencher_capa(pagina, catalogos)
    pagina.page.check(A_EMPENHAR)
    antes = Processo.objects.count()

    _salvar(pagina)

    assert Processo.objects.count() == antes + 1, pagina.page.inner_text("body")[:500]
    processo = Processo.objects.latest("id")
    assert processo.credor_id == catalogos["credor"].pk
    assert status_de(processo) == EstadoProcesso.A_EMPENHAR


@pytest.mark.known_bug("BUG-062")
def test_empenho_na_capa_leva_processo_para_a_pagar(pagina, catalogos):
    page = pagina.page
    _preencher_capa(pagina, catalogos)
    if page.is_checked(A_EMPENHAR):
        page.uncheck(A_EMPENHAR)
    page.fill("#id_processo-n_nota_empenho", "2026NE000321")
    page.fill("#id_processo-data_empenho", "2026-02-01")
    page.select_option("#id_processo-ano_exercicio", "2026")
    antes = Processo.objects.count()

    _salvar(pagina)

    assert Processo.objects.count() == antes + 1, page.inner_text("body")[:500]
    processo = Processo.objects.latest("id")
    assert status_de(processo) == EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO
    empenho = processo.documento_orcamentario_principal
    assert empenho is not None, "empenho digitado na capa não foi gravado"
    assert empenho.numero_nota_empenho == "2026NE000321"
    assert empenho.data_empenho == date(2026, 2, 1)
    assert empenho.ano_exercicio == 2026
