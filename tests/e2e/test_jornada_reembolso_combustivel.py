"""Jornada: reembolso de combustível de uma diária com veículo próprio (regra CRECI-SC).

Da diária, o operador abre "Lançar reembolso", informa o preço médio da gasolina e os km; a tela
mostra o valor (20% × preço × km) enquanto ele digita, e o servidor grava o mesmo valor.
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


def test_lanca_reembolso_a_partir_da_diaria(personas, diaria):
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("verbas_indenizatorias:diaria_detail", args=[diaria.pk]))
        page = pagina.page
        pagina.agir("lançar reembolso", page.click, "#card-reembolso-combustivel a")
        assert page.input_value("#id_diaria") == str(diaria.pk)
        # km consultados pelo operador num serviço de mapas: a tela mostra os trechos e o link da rota.
        assert page.is_visible("#rota-veiculo-proprio")
        assert page.locator("#rota-trechos li").count() == 2
        assert page.get_attribute("#rota-link", "href") == diaria.url_rota_veiculo_proprio()

        pagina.agir("número", page.fill, "#id_numero_sequencial", "RC-10/2026")
        pagina.agir("preço", page.fill, "#id_preco_combustivel", "6.349")
        pagina.agir("km", page.fill, "#id_distancia_km", "1100.50")
        assert page.inner_text("#valor-reembolso-previsto") == "R$ 1.397,41"

        pagina.agir("salva", page.click, "#mainForm button[type=submit]")
        reembolso = ReembolsoCombustivel.objects.get()
        assert reembolso.valor_total == Decimal("1397.41")
        assert reembolso.beneficiario_id == diaria.beneficiario_id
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


def test_ajusta_roteiro_volta_de_veiculo_proprio(personas, builder):
    from apps.verbas_indenizatorias.models import MeiosDeTransporte
    from tests.fabricas_verbas import veiculo_proprio

    aereo, _ = MeiosDeTransporte.objects.get_or_create(meio_de_transporte="AÉREO")
    proprio = veiculo_proprio()
    diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.APROVADA, meio=aereo)
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("verbas_indenizatorias:diaria_detail", args=[diaria.pk]))
        page = pagina.page
        assert page.locator("#card-reembolso-combustivel").count() == 0
        pagina.agir("ajustar trechos", page.click, "#card-roteiro a")
        pagina.agir("volta de carro", page.select_option, "#id_trechos-1-meio_de_transporte", str(proprio.pk))
        pagina.agir("salva roteiro", page.click, "#mainForm button[type=submit]")
        assert "Roteiro da diária atualizado" in page.inner_text("body")
        assert page.locator("#card-reembolso-combustivel a").count() == 1
        pagina.assert_sem_problemas()
    assert diaria.usa_veiculo_proprio
