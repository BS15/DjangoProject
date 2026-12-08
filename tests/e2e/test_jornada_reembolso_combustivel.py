"""Jornada: reembolso de combustível de uma diária com veículo próprio.

1. Quem solicita a diária pede o reembolso junto com ela, informando os trechos feitos de carro
   (a tela já traz ida e volta). O contas a pagar informa depois o preço médio e os km.
2. O backoffice lança o reembolso pela lista: a tela mostra o valor (20% × preço × km) enquanto ele
   digita, e o servidor grava o mesmo valor.
Regressão: o botão "Novo Reembolso" da lista apontava para a action (só POST): 405.
"""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import ReembolsoCombustivel
from tests.e2e.navegador_django import navegador
from tests.fabricas_verbas import diaria_veiculo_proprio

pytestmark = pytest.mark.django_db


@pytest.fixture
def diaria(builder):
    return diaria_veiculo_proprio(builder.credor(tipo="PF", nome="Fiscal da Jornada"), estado=EstadoVerba.APROVADA)


def test_backoffice_lanca_reembolso_da_diaria(personas, diaria):
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("verbas_indenizatorias:reembolso_create") + f"?diaria={diaria.pk}")
        page = pagina.page
        assert page.input_value("#id_diaria") == str(diaria.pk)
        # km consultados pelo operador num serviço de mapas: a tela mostra ida e volta e o link da rota.
        assert page.is_visible("#rota-veiculo-proprio")
        assert page.locator("#rota-trechos li").count() == 2
        assert page.get_attribute("#rota-link", "href").startswith("https://www.google.com/maps/dir/?api=1&")

        pagina.agir("número", page.fill, "#id_numero_sequencial", "RC-10/2026")
        pagina.agir("preço", page.fill, "#id_preco_combustivel", "6.349")
        pagina.agir("km", page.fill, "#id_distancia_km", "1100.50")
        assert page.inner_text("#valor-reembolso-previsto") == "R$ 1.397,41"

        pagina.agir("salva", page.click, "#mainForm button[type=submit]")
        reembolso = ReembolsoCombustivel.objects.get()
        assert reembolso.valor_total == Decimal("1397.41")
        assert reembolso.beneficiario_id == diaria.beneficiario_id
        assert reembolso.trechos.count() == 2
        corpo = page.inner_text("body")
        assert "Reembolso cadastrado com sucesso" in corpo
        assert "R$ 1397,41" in corpo
        pagina.assert_sem_problemas()


def test_botao_novo_reembolso_da_lista(personas, diaria):
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("verbas_indenizatorias:reembolsos_list"))
        pagina.agir("novo reembolso", pagina.page.click, "text=Novo Reembolso")
        assert pagina.page.locator("#id_diaria").count() == 1
        pagina.assert_sem_problemas()


def test_pede_reembolso_junto_com_a_diaria_e_operador_calcula(personas, builder):
    """Ida de carro próprio; a volta foi em veículo do órgão: só o primeiro trecho entra no pedido."""
    diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.RASCUNHO)
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("verbas_indenizatorias:diaria_detail", args=[diaria.pk]))
        page = pagina.page
        pagina.agir("pedir reembolso", page.click, "#btn-pedir-reembolso")
        assert page.input_value("#id_trechos-0-origem") == diaria.cidade_origem
        assert page.input_value("#id_trechos-1-origem") == diaria.cidade_destino
        pagina.agir("volta não foi de carro", page.check, "#id_trechos-1-DELETE")
        pagina.agir("inclui pedido", page.click, "#mainForm button[type=submit]")
        assert "Reembolso de combustível incluído na solicitação" in page.inner_text("body")
        reembolso = diaria.reembolsos_combustivel.get()
        assert [(t.origem, t.destino) for t in reembolso.trechos.all()] == [(diaria.cidade_origem, diaria.cidade_destino)]

        pagina = nav.abrir(reverse("verbas_indenizatorias:reembolso_detail", args=[reembolso.pk]))
        page = pagina.page
        assert page.is_visible("#calculo-pendente")
        pagina.agir("preço", page.fill, "#id_preco_combustivel", "6.349")
        pagina.agir("km", page.fill, "#id_distancia_km", "550")
        pagina.agir("registra cálculo", page.click, "#form-calculo-reembolso button[type=submit]")
        assert "Cálculo registrado" in page.inner_text("body")
        pagina.assert_sem_problemas()
    reembolso.refresh_from_db()
    assert reembolso.valor_total == Decimal("698.39")
