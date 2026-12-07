"""Jornada: painel de processos (pagamentos/home.html) com o backend real.

Pré-visualização (modal com a lista de documentos vinda da API e o primeiro documento carregado),
botão "Editar" com seleção única e ordenação pelos cabeçalhos.
"""

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso
from tests.e2e.navegador_django import navegador

pytestmark = pytest.mark.django_db


@pytest.fixture
def processos(builder):
    com_documentos = builder.em_status(
        EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, credor=builder.credor(nome="Alfa Energia")
    )
    builder.anexar(com_documentos, "NOTA FISCAL (NF)")
    return [com_documentos, builder.em_status(EstadoProcesso.A_EMPENHAR, credor=builder.credor(nome="Beta Limpeza"))]


@pytest.fixture
def pagina(personas, processos):
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("pagamentos:home_detail"))
        yield pagina
        pagina.assert_sem_problemas()


def test_preview_lista_documentos_e_carrega_o_primeiro(pagina, processos):
    processo = processos[0]
    page = pagina.page
    pagina.agir("abre preview", page.click, f".btn-preview[data-processo-id='{processo.pk}']")
    page.wait_for_selector("#modalPreview.show", timeout=3000)
    page.wait_for_selector("#previewDocList .doc-item", timeout=3000)

    itens = page.locator("#previewDocList .doc-item")
    assert itens.count() == processo.documentos.count()
    primeiro = processo.documentos.order_by("ordem").first()
    assert page.get_attribute("#previewIframe", "src") == f"/documentos/secure/processo/{primeiro.pk}/"
    assert "active" in (itens.first.get_attribute("class") or "")
    assert page.inner_text("#previewCredorHeader") == str(processo.credor)
    assert page.inner_text("#previewStatus") == processo.rotulo_estado
    assert page.get_attribute("#btnVerPdfCompleto", "href") == f"/processo/{processo.pk}/pdf/"

    # Trocar de documento na barra lateral troca o iframe.
    pagina.agir("abre segundo documento", itens.nth(1).click)
    segundo = processo.documentos.order_by("ordem")[1]
    assert page.get_attribute("#previewIframe", "src") == f"/documentos/secure/processo/{segundo.pk}/"


def test_editar_exige_exatamente_um_selecionado(pagina, processos):
    page = pagina.page
    pagina.agir("editar sem seleção", page.click, "#btnEditar")
    assert pagina.visita.dialogos[-1] == "Selecione pelo menos um processo para editar."

    page.check("#checkMaster")
    pagina.agir("editar com dois", page.click, "#btnEditar")
    assert pagina.visita.dialogos[-1] == "Selecione APENAS UM processo para editar de cada vez."

    page.uncheck("#checkMaster")
    page.check(f".check-linha[value='{processos[0].pk}']")
    with page.expect_navigation():
        pagina.agir("editar um", page.click, "#btnEditar")
    assert f"/processo/{processos[0].pk}/editar/" in page.url


def test_cabecalho_ordena_e_inverte_direcao(pagina):
    page = pagina.page
    with page.expect_navigation():
        pagina.agir("ordena por credor", page.click, ".sort-header[data-campo='credor']")
    assert "ordem=credor" in page.url and "direcao=asc" in page.url
    nomes = page.locator("tbody tr td:nth-child(3)").all_inner_texts()
    assert nomes == sorted(nomes)

    with page.expect_navigation():
        pagina.agir("inverte credor", page.click, ".sort-header[data-campo='credor']")
    assert "direcao=desc" in page.url
