"""Jornada: painel do ordenador (pagamentos/autorizacao.html).

A ação da linha abre o mesmo pré-visualizador da listagem de processos (partials/preview_modal.html)
em vez de navegar para a página de detalhe.
"""

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso
from tests.e2e.navegador_django import navegador

pytestmark = pytest.mark.django_db


@pytest.fixture
def processo(builder):
    processo = builder.em_status(EstadoProcesso.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
    builder.anexar(processo, "NOTA FISCAL (NF)")
    return processo


@pytest.fixture
def pagina(personas, processo):
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("pagamentos:painel_autorizacao"))
        yield pagina
        pagina.assert_sem_problemas()


def test_preview_no_lugar_de_detalhar(pagina, processo):
    page = pagina.page
    assert page.locator("a", has_text="Detalhar").count() == 0
    url_antes = page.url

    pagina.agir("abre preview", page.click, f".btn-preview[data-processo-id='{processo.pk}']")
    page.wait_for_selector("#modalPreview.show", timeout=3000)
    page.wait_for_selector("#previewDocList .doc-item", timeout=3000)

    assert page.url == url_antes
    documento = processo.documentos.order_by("ordem").first()
    assert page.get_attribute("#previewIframe", "src") == f"/documentos/secure/processo/{documento.pk}/"
    assert page.get_attribute("#btnVerPdfCompleto", "href") == f"/processo/{processo.pk}/pdf/"
    assert page.inner_text("#previewCredorHeader") == str(processo.credor)
    assert page.locator("a[title='Abrir processo']").count() == 0
