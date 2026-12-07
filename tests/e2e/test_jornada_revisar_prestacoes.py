"""Jornada: painel de revisão de prestações de diárias (verbas/painel_revisar_prestacoes.html).

A seleção alimenta os ``prestacao_ids`` ocultos e habilita "Iniciar"; o envio guarda a fila na
sessão e abre a revisão da primeira prestação.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import Diaria, PrestacaoContasDiaria
from commons.workflow.carga import posicionar
from tests.e2e.navegador_django import navegador

pytestmark = pytest.mark.django_db


@pytest.fixture
def prestacoes(builder):
    resultado = []
    for i in range(3):
        saida = date(2026, 8, 1) + timedelta(days=10 * i)
        diaria = Diaria(
            beneficiario=builder.credor(tipo="PF"), tipo_solicitacao="INICIAL", data_saida=saida,
            data_retorno=saida + timedelta(days=1), cidade_origem="FLORIANOPOLIS", cidade_destino="BLUMENAU",
            objetivo="Fiscalização", quantidade_diarias=Decimal("1.5"), valor_total=Decimal("450.00"),
        )
        diaria._bypass_domain_seal = True
        posicionar(diaria, EstadoVerba.PAGA)
        resultado.append(PrestacaoContasDiaria.objects.get_or_create(diaria=diaria)[0])
    return resultado


def test_selecao_habilita_inicio_e_monta_fila(personas, prestacoes):
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("verbas_indenizatorias:revisar_prestacoes_list"))
        page = pagina.page
        assert page.is_disabled("#prestacoes-start-btn")

        pagina.agir("seleciona todas", page.check, "#prestacoes-select-all")
        assert page.inner_text("#prestacoes-selected-count") == "3"
        assert page.locator("#prestacoes-hidden-ids input[name=prestacao_ids]").count() == 3
        assert page.is_enabled("#prestacoes-start-btn")

        page.uncheck(f".prestacao-row-check[value='{prestacoes[0].pk}']")
        assert not page.is_checked("#prestacoes-select-all")
        assert page.inner_text("#prestacoes-selected-count") == "2"

        pagina.agir("inicia revisão", page.click, "#prestacoes-start-btn")

        fila = nav.client.session["prestacoes_review_queue"]
        assert sorted(fila) == sorted([prestacoes[1].pk, prestacoes[2].pk])
        pagina.assert_sem_problemas()
