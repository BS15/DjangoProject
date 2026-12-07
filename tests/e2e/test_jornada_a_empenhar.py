"""Jornada: fila "A Empenhar" (pagamentos/a_empenhar.html) com o backend real.

O modal de empenho recebe o processo do botão da linha, extrai número/data/ano do PDF SISCAC
enviado (API ``api_extrair_dados_empenho``) e, ao salvar, avança o processo para Aguardando
Liquidação com o documento orçamentário gravado.
"""

import io
from datetime import date

import pytest
from django.urls import reverse
from reportlab.pdfgen import canvas

from apps.pagamentos.domain_models import DocumentoOrcamentario, EstadoProcesso
from tests.conftest import pdf_bytes, status_de
from tests.e2e.navegador_django import navegador

pytestmark = pytest.mark.django_db


def _pdf_siscac(numero="2026NE000777", data="15/01/2026", ano="2026") -> bytes:
    """PDF com o texto que o extrator do SISCAC procura na página de empenho."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    linhas = [
        "Nota de Empenho - Projetos/Atividades",
        f"Número do Registro: {numero} Data: {data} Ano do Exercício: {ano}",
        "Credor: FORNECEDOR DA JORNADA",
        "Valor: 1.000,00",
    ]
    for i, linha in enumerate(linhas):
        pdf.drawString(50, 800 - 20 * i, linha)
    pdf.save()
    return buffer.getvalue()


@pytest.fixture
def processo(builder):
    return builder.criar(EstadoProcesso.A_EMPENHAR, credor=builder.credor(nome="Fornecedor da Jornada"))


@pytest.fixture
def pagina(personas, processo):
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("pagamentos:a_empenhar_list"))
        yield pagina
        pagina.assert_sem_problemas()


def _abrir_modal(pagina, processo):
    pagina.agir(
        "abre modal de empenho", pagina.page.click, f"button[data-bs-target='#empenhoModal'][data-id='{processo.pk}']"
    )
    pagina.page.wait_for_selector("#empenhoModal.show", timeout=3000)


def test_modal_recebe_processo_da_linha(pagina, processo):
    _abrir_modal(pagina, processo)
    page = pagina.page
    assert page.input_value("#modal_processo_id") == str(processo.pk)
    assert page.inner_text("#modal_processo_display") == f"#{processo.pk}"
    assert page.inner_text("#modal_credor_display") == "Fornecedor da Jornada"


def test_pdf_siscac_preenche_campos(pagina, processo):
    _abrir_modal(pagina, processo)
    page = pagina.page
    arquivo = {"name": "siscac.pdf", "mimeType": "application/pdf", "buffer": _pdf_siscac()}
    pagina.agir("envia PDF SISCAC", page.set_input_files, "#siscac_file", arquivo)
    page.wait_for_selector("#siscac_extract_status .text-success", timeout=5000)
    assert page.input_value("#n_nota_empenho") == "2026NE000777"
    assert page.input_value("#data_empenho") == "2026-01-15"
    assert page.input_value("#ano_exercicio") == "2026"


def test_pdf_sem_dados_avisa_para_preencher_a_mao(pagina, processo):
    _abrir_modal(pagina, processo)
    page = pagina.page
    arquivo = {"name": "outro.pdf", "mimeType": "application/pdf", "buffer": pdf_bytes()}
    pagina.agir("envia PDF qualquer", page.set_input_files, "#siscac_file", arquivo)
    page.wait_for_selector("#siscac_extract_status .text-danger, #siscac_extract_status .text-warning", timeout=5000)
    assert "Preencha" in page.inner_text("#siscac_extract_status") or "SISCAC" in page.inner_text(
        "#siscac_extract_status"
    )
    assert page.input_value("#n_nota_empenho") == ""


def test_salvar_empenho_avanca_processo(pagina, processo):
    _abrir_modal(pagina, processo)
    page = pagina.page
    arquivo = {"name": "siscac.pdf", "mimeType": "application/pdf", "buffer": _pdf_siscac()}
    pagina.agir("envia PDF SISCAC", page.set_input_files, "#siscac_file", arquivo)
    page.wait_for_selector("#siscac_extract_status .text-success", timeout=5000)

    pagina.agir("salva empenho", page.click, "#empenhoModal button[type=submit]")

    assert status_de(processo) == EstadoProcesso.AGUARDANDO_LIQUIDACAO
    documento = DocumentoOrcamentario.objects.get(processo=processo)
    assert documento.numero_nota_empenho == "2026NE000777"
    assert documento.data_empenho == date(2026, 1, 15)
    assert "Empenho registrado com sucesso" in page.inner_text("body")


def test_preview_compartilhado_lista_documentos(pagina, processo, builder):
    """partials/preview_modal.html (usado também em contas a pagar e na análise da reunião)."""
    documento = builder.anexar(processo, "NOTA FISCAL (NF)")
    page = pagina.page
    pagina.agir("abre preview", page.click, f".btn-preview[data-processo-id='{processo.pk}']")
    page.wait_for_selector("#modalPreview.show", timeout=3000)
    page.wait_for_selector("#previewDocList .doc-item", timeout=3000)
    assert page.get_attribute("#previewIframe", "src") == f"/documentos/secure/processo/{documento.pk}/"
    assert page.get_attribute("#btnVerPdfCompleto", "href") == f"/processo/{processo.pk}/pdf/"
    assert page.inner_text("#previewCredorHeader") == str(processo.credor)
