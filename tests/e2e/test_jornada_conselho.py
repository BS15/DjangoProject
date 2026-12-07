"""Jornada: conselho fiscal — montar pauta e iniciar análise da reunião, com o backend real.

* montar_pauta_conselho.html: "marcar todos" seleciona os processos elegíveis e o envio os vincula
  à reunião;
* analise_reuniao.html: a seleção alimenta os ``processo_ids`` ocultos do formulário "Iniciar
  Revisão", e a barra só aparece com algo selecionado.
"""

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso, StatusReuniaoConselho
from tests.e2e.navegador_django import navegador

pytestmark = pytest.mark.django_db


@pytest.fixture
def reuniao(builder):
    return builder.reuniao(numero=21)


@pytest.fixture
def nav(personas):
    with navegador(personas["admin"].client) as nav:
        yield nav


def test_montar_pauta_marca_todos_e_vincula_a_reuniao(nav, builder, reuniao):
    elegiveis = [builder.em_status(EstadoProcesso.CONTABILIZADO_CONSELHO, com_lastro=False) for _ in range(2)]
    pagina = nav.abrir(reverse("pagamentos:montar_pauta_reuniao_detail", kwargs={"reuniao_id": reuniao.pk}))
    page = pagina.page

    pagina.agir("marca todos", page.check, "#checkAll")
    assert page.locator(".item-check:checked").count() == 2
    pagina.agir("adiciona à pauta", page.click, "form[action*='montar-pauta/adicionar'] button[type=submit]")

    for processo in elegiveis:
        processo.refresh_from_db()
        assert processo.reuniao_conselho_id == reuniao.pk
    assert "2 processo(s) adicionado(s) à pauta" in page.inner_text("body")
    pagina.assert_sem_problemas()


def test_analise_seleciona_processos_e_inicia_revisao(nav, builder, reuniao):
    em_pauta = [builder.em_status(EstadoProcesso.CONTABILIZADO_CONSELHO, reuniao=reuniao) for _ in range(3)]
    pagina = nav.abrir(reverse("pagamentos:analise_reuniao_detail", kwargs={"reuniao_id": reuniao.pk}))
    page = pagina.page

    assert page.is_hidden("#start-conselho-bar"), "barra de 'Iniciar Revisão' visível sem nada selecionado"
    pagina.agir("seleciona todos", page.check, "#select-all")
    assert page.inner_text("#selected-count") == "3"
    assert page.locator("#hidden-ids-container input[name=processo_ids]").count() == 3

    pagina.agir("limpa seleção", page.click, "#clear-selection")
    assert page.is_hidden("#start-conselho-bar")

    page.check(f".row-check[value='{em_pauta[1].pk}']")
    page.check(f".row-check[value='{em_pauta[2].pk}']")
    assert page.inner_text("#selected-count") == "2"
    pagina.agir("inicia revisão", page.click, "#iniciar-form button[type=submit]")

    # A fila de revisão (só os selecionados, na ordem) fica na sessão.
    sessao = nav.client.session
    assert sessao["conselho_queue"] == [em_pauta[1].pk, em_pauta[2].pk]
    reuniao.refresh_from_db()
    assert reuniao.status == StatusReuniaoConselho.EM_ANALISE
    pagina.assert_sem_problemas()
