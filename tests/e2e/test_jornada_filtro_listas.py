"""Jornada: filtros das listas (layouts/base_list.html) com o backend real.

O layout guarda um catálogo oculto com todos os campos do filtro, de onde o JS copia os
"Filtros Avançados". Esse catálogo não pode ir junto no GET: um ``estado=`` vazio vindo dele
chegava depois do escolhido e anulava o filtro (BUG-063).
"""

from datetime import date
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

import pytest
from django.urls import reverse

from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import Diaria
from commons.workflow.carga import posicionar
from tests.e2e.navegador_django import navegador

pytestmark = pytest.mark.django_db


def _diaria(builder, personas, estado, destino):
    d = Diaria(
        beneficiario=builder.credor(tipo="PF"), proponente=personas["admin"].user, tipo_solicitacao="INICIAL",
        data_saida=date(2026, 7, 1), data_retorno=date(2026, 7, 2), cidade_origem="FLORIANOPOLIS",
        cidade_destino=destino, objetivo="Fiscalização", quantidade_diarias=Decimal("1.5"),
        valor_total=Decimal("450.00"),
    )
    d._bypass_domain_seal = True
    posicionar(d, estado)
    return d


@pytest.fixture
def diarias(builder, personas):
    return {
        "revisada": _diaria(builder, personas, EstadoVerba.REVISADA, "LAGES"),
        "rascunho": _diaria(builder, personas, EstadoVerba.RASCUNHO, "CHAPECO"),
    }


def _buscar(pagina):
    page = pagina.page
    with page.expect_navigation():
        pagina.agir("busca", page.click, "form[method=get] button[type=submit]")
    pagina.esperar_rede()
    return page


def test_filtro_status_das_diarias_mostra_so_revisadas(personas, diarias):
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("verbas_indenizatorias:diarias_list"))
        page = pagina.page
        pagina.agir("escolhe status", page.select_option, "#basic-filter-fields select[name=estado]", "revisada")
        page = _buscar(pagina)

        assert parse_qs(urlparse(page.url).query).get("estado") == ["revisada"]
        corpo = page.inner_text("table tbody")
        assert "LAGES" in corpo
        assert "CHAPECO" not in corpo
        assert page.input_value("#basic-filter-fields select[name=estado]") == "revisada"
        pagina.assert_sem_problemas()


def test_filtro_avancado_vai_uma_vez_no_get(personas, diarias):
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("verbas_indenizatorias:diarias_list"))
        page = pagina.page
        pagina.agir("abre filtros avançados", page.click, "#advanced-filters-toggle")
        page.wait_for_selector("#advanced-filters-collapse.show", timeout=3000)
        assert page.locator("#advanced-filter-fields [name=data_saida_min]").count() == 1
        pagina.agir("preenche data", page.fill, "#advanced-filter-fields [name=data_saida_min]", "2026-08-01")
        page = _buscar(pagina)

        assert parse_qs(urlparse(page.url).query).get("data_saida_min") == ["2026-08-01"]
        corpo = page.inner_text("table tbody")
        assert "LAGES" not in corpo and "CHAPECO" not in corpo
        pagina.assert_sem_problemas()
