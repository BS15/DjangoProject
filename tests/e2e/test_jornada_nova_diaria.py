"""Jornada: cadastro de diária (verbas/add_diaria.html) com o backend real.

O formulário calcula no navegador a quantidade de diárias (datas) e o valor total (valor unitário
do cargo do beneficiário, buscado na API) e, na complementação, carrega as diárias iniciais do
beneficiário — também pela API. Regressões:

* BUG-059: o JS chamava ``/api/...`` sem o prefixo ``/verbas/`` (404): valor total sempre vazio e
  lista de diárias iniciais sempre vazia, o que impedia pedir complementação;
* BUG-060: ``Diaria.calcular_valor_total`` devolvia 3 casas (R$ 300,00 × 2,5) e o ``full_clean()``
  do ``save()`` reprovava: toda diária inicial de beneficiário com valor tabelado falhava ao salvar;
* BUG-061: a data da solicitação (padrão hoje) era renderizada ``07/12/2026`` num
  ``<input type="date">``, que a descarta: campo obrigatório vazio bloqueava o envio.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.cadastros.models import CargosFuncoes
from apps.verbas_indenizatorias.models import (
    Diaria,
    Tabela_Valores_Unitarios_Verbas_Indenizatorias,
    TiposDeVerbasIndenizatorias,
)
from commons.workflow.carga import posicionar
from tests.e2e.navegador_django import navegador

pytestmark = pytest.mark.django_db


@pytest.fixture
def beneficiario(builder):
    cargo = CargosFuncoes.objects.create(grupo="CONSELHEIROS", cargo_funcao="CONSELHEIRO EFETIVO")
    tipo, _ = TiposDeVerbasIndenizatorias.objects.get_or_create(tipo_de_verba_indenizatoria="DIÁRIA")
    Tabela_Valores_Unitarios_Verbas_Indenizatorias.objects.create(
        tipo=tipo, cargo_funcao=cargo, valor_unitario=Decimal("300.00")
    )
    return builder.credor(tipo="PF", cargo_funcao=cargo, nome="Beneficiária da Jornada")


@pytest.fixture
def pagina(personas, beneficiario):
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("verbas_indenizatorias:diaria_create"))
        yield pagina
        pagina.assert_sem_problemas()


def _preencher_viagem(pagina, beneficiario, saida="2026-06-10", retorno="2026-06-12"):
    page = pagina.page
    pagina.agir("escolhe beneficiário", page.select_option, "#id_beneficiario", str(beneficiario.pk))
    pagina.agir("data de saída", page.fill, "#id_data_saida", saida)
    pagina.agir("data de retorno", page.fill, "#id_data_retorno", retorno)
    page.dispatch_event("#id_data_saida", "change")
    pagina.agir("confirma datas", page.dispatch_event, "#id_data_retorno", "change")


def test_quantidade_e_valor_total_calculados_no_navegador(pagina, beneficiario):
    _preencher_viagem(pagina, beneficiario)
    # 2 dias de diferença + meia diária do retorno = 2,5; 2,5 × R$ 300,00 = R$ 750,00
    assert pagina.page.input_value("#id_quantidade_diarias") == "2.5"
    # Prévia só de leitura (o valor gravado vem da tabela, no servidor).
    pagina.page.wait_for_function("document.getElementById('valor-total-previa').textContent !== '-'", timeout=3000)
    assert pagina.page.text_content("#valor-total-previa") == "R$ 750,00"
    assert pagina.page.query_selector("[name=valor_total]") is None


def test_complementacao_lista_diarias_iniciais_do_beneficiario(pagina, beneficiario, personas):
    inicial = Diaria(
        beneficiario=beneficiario, tipo_solicitacao="INICIAL", data_saida=date(2026, 5, 4),
        data_retorno=date(2026, 5, 5), cidade_origem="FLORIANOPOLIS", cidade_destino="CHAPECO",
        objetivo="Fiscalização", quantidade_diarias=Decimal("1.5"),
    )
    posicionar(inicial, "aprovada")
    page = pagina.page

    assert page.is_hidden("#diaria-inicial-wrapper")
    pagina.agir("tipo complementação", page.select_option, "#id_tipo_solicitacao", "COMPLEMENTACAO")
    assert page.is_visible("#diaria-inicial-wrapper")
    pagina.agir("escolhe beneficiário", page.select_option, "#id_beneficiario", str(beneficiario.pk))
    page.wait_for_selector(f"#id_diaria_inicial option[value='{inicial.pk}']", state="attached", timeout=3000)
    # Complementação não soma a meia diária do retorno.
    _preencher_viagem(pagina, beneficiario, saida="2026-05-05", retorno="2026-05-07")
    assert page.input_value("#id_quantidade_diarias") == "2.0"


def test_submissao_grava_diaria_com_valor_calculado(pagina, beneficiario):
    page = pagina.page
    _preencher_viagem(pagina, beneficiario)
    page.fill("#id_cidade_origem", "FLORIANOPOLIS")
    page.fill("#id_cidade_destino", "BRASILIA")
    page.fill("#id_objetivo", "Reunião plenária")
    antes = Diaria.objects.count()

    pagina.agir("salva diária", page.click, "#mainForm button[type=submit]")

    assert Diaria.objects.count() == antes + 1
    diaria = Diaria.objects.latest("id")
    assert diaria.beneficiario_id == beneficiario.pk
    assert diaria.quantidade_diarias == Decimal("2.5")
    assert diaria.valor_total == Decimal("750.00")
    assert "Diária cadastrada com sucesso" in page.inner_text("body")
