"""Contas a pagar (base_batch + componente de listagem): seleção em lote e ordenação."""

import os

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse

from apps.pagamentos.domain_models import ESTADOS_PROCESSO_CONTAS_A_PAGAR
from tests.e2e.conftest import abrir_pagina

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _sem_redirect_https(settings):
    settings.SECURE_SSL_REDIRECT = False


@pytest.fixture
def pagina(client, user_factory, processo_factory):
    status = next(iter(ESTADOS_PROCESSO_CONTAS_A_PAGAR))
    for _ in range(3):
        processo_factory(status=status)
    user = user_factory("operador")
    user.user_permissions.add(
        Permission.objects.get(codename="operador_contas_a_pagar", content_type__app_label="pagamentos")
    )
    client.force_login(user)
    resposta = client.get(reverse("pagamentos:contas_a_pagar_list"))
    assert resposta.status_code == 200
    with abrir_pagina(resposta.content.decode(), {}, estaticos=True) as estado:
        yield estado
        assert estado.erros_js == [], estado.erros_js


def test_botoes_de_lote_so_com_selecao_e_mestre_da_barra(pagina):
    page = pagina.page
    acoes = page.locator("[data-lote-acao='lote']")
    assert acoes.count() == 3
    page.wait_for_function("document.querySelector(\"[data-lote-acao='lote']\").disabled === true")

    page.locator("[data-lote-item='lote']").first.check()
    assert all(acoes.nth(i).is_enabled() for i in range(3))
    assert page.inner_text("[data-lote-contador='lote']") == "1"

    page.check("#lote-mestre-barra")
    assert page.locator("[data-lote-item='lote']:checked").count() == 3
    # Os dois mestres (cabeçalho e barra) ficam sincronizados.
    assert page.is_checked("th [data-lote-mestre='lote']")
    if os.environ.get("E2E_SCREENSHOT"):
        page.set_viewport_size({"width": 1400, "height": 900})
        page.screenshot(path=os.environ["E2E_SCREENSHOT"], full_page=True)


def test_cabecalhos_ordenaveis_viram_links_de_ordem(pagina):
    page = pagina.page
    page.wait_for_selector("th[data-campo='credor'] .sort-indicator", state="attached")
    with page.expect_request(lambda r: "ordem=credor" in r.url):
        page.click("th[data-campo='credor']")
