"""JavaScript do editor de documentos (_documento_formset_generic.html + documento_formset_manager.js).

Cobre a decisão registrada em docs/arquitetura/avaliacao_modularizacao_templates.md §5.7: a
ordem só é gravada no submit, após um modal de confirmação que resume as alterações.
"""

import os

import pytest
from django.urls import reverse

from apps.pagamentos.tests.test_editar_processo_documentos_actions import (
    _add_documento,
    _create_backoffice_user,
    _create_processo,
    _create_tipo_documento,
    _pdf_bytes,
)
from tests.e2e.conftest import abrir_pagina, esperar_ate

pytestmark = pytest.mark.django_db


@pytest.fixture
def editor(client):
    """Editor de documentos de um processo com três anexos, aberto no Chromium."""
    processo = _create_processo()
    tipo = _create_tipo_documento("OUTRO", processo.tipo_pagamento)
    for ordem, nome in enumerate(["a.pdf", "b.pdf", "c.pdf"], start=1):
        _add_documento(processo, tipo, ordem, nome)
    client.force_login(_create_backoffice_user())
    resposta = client.get(reverse("pagamentos:processo_documentos_detail", kwargs={"pk": processo.id}), secure=True)
    assert resposta.status_code == 200

    arquivos = {"/documentos/secure/": ("application/pdf", _pdf_bytes())}
    with abrir_pagina(resposta.content.decode(), {}, estaticos=True, respostas_arquivo=arquivos) as estado:
        page = estado.page
        try:
            page.wait_for_function(
                "typeof Sortable !== 'undefined' && typeof jQuery !== 'undefined'", timeout=10_000
            )
        except Exception:
            # jQuery vem de CDN (base_form.html). Sem rede e sem E2E_CDN_DIR, não há o que testar.
            if os.environ.get("E2E_OBRIGATORIO") == "1":
                raise
            pytest.skip("jQuery/SortableJS não carregaram (CDN inacessível; defina E2E_CDN_DIR)")
        # O submit vai para a origem fictícia (responde 404); basta registrar o que foi enviado.
        estado.envios = []
        page.on(
            "request",
            lambda req: estado.envios.append((req.post_data_buffer or b"").decode("latin-1"))
            if req.method == "POST" else None,
        )
        yield estado
        assert estado.erros_js == [], f"Erros de JavaScript no editor: {estado.erros_js}"


def _ordens(page):
    return page.eval_on_selector_all(
        "#document-list-documento .document-row:visible input[name$='-ordem']",
        "els => els.map(e => e.value)",
    )


def _arquivos(page):
    return page.eval_on_selector_all(
        "#document-list-documento .document-row:visible span.text-success[title]",
        "els => els.map(e => e.title)",
    )


def _badges(page):
    return page.eval_on_selector_all(
        "#document-list-documento .document-row:visible .doc-position-badge",
        "els => els.map(e => e.textContent.trim())",
    )


def test_estado_inicial_sem_aviso_e_campo_ordem_oculto(editor):
    page = editor.page
    assert page.is_hidden("#doc-unsaved-documento")
    assert _badges(page) == ["1", "2", "3"]
    assert page.is_hidden("#document-list-documento .doc-ordem-field")


def test_alt_seta_reordena_e_acende_aviso(editor):
    page = editor.page
    antes = _arquivos(page)
    page.focus("#document-list-documento .document-row:visible >> nth=2 >> .drag-handle-btn")
    page.keyboard.press("Alt+ArrowUp")
    assert _arquivos(page) == [antes[0], antes[2], antes[1]]
    assert _ordens(page) == ["1", "2", "3"]  # campos renumerados pela nova posição
    assert page.is_visible("#doc-unsaved-documento")


def test_arrastar_pela_alca_reordena(editor):
    page = editor.page
    origem = page.locator("#document-list-documento .document-row:visible >> nth=0 >> .drag-handle-btn")
    destino = page.locator("#document-list-documento .document-row:visible >> nth=2")
    caixa = destino.bounding_box()
    origem.hover()
    page.mouse.down()
    page.mouse.move(caixa["x"] + 10, caixa["y"] + caixa["height"] - 2, steps=12)
    page.mouse.up()
    page.wait_for_selector("#doc-unsaved-documento:not(.d-none)")
    assert page.locator("#document-list-documento .document-row.doc-moved").count() >= 1


def test_submit_com_alteracoes_pede_confirmacao_e_so_envia_apos_confirmar(editor):
    page = editor.page
    page.focus("#document-list-documento .document-row:visible >> nth=2 >> .drag-handle-btn")
    page.keyboard.press("Alt+ArrowUp")

    page.click("#mainForm button[type=submit]:not([formaction])")
    page.wait_for_selector("#doc-confirm-modal-documento.show")
    resumo = page.inner_text("#doc-confirm-modal-documento [data-role=resumo]")
    assert "reordenado" in resumo
    assert page.locator("#doc-confirm-modal-documento [data-role=ordem] li").count() == 3
    assert editor.envios == []  # nada enviado antes de confirmar

    page.click("#doc-confirm-modal-documento button:has-text('Voltar e revisar')")
    page.wait_for_selector("#doc-confirm-modal-documento", state="hidden")
    assert editor.envios == []

    page.click("#mainForm button[type=submit]:not([formaction])")
    page.wait_for_selector("#doc-confirm-modal-documento.show")
    page.click("#doc-confirm-modal-documento [data-role=confirmar]")
    esperar_ate(page, lambda: editor.envios)
    assert len(editor.envios) == 1
    assert "-ordem" in editor.envios[0]


def test_submit_sem_alteracoes_envia_direto(editor):
    page = editor.page
    page.click("#mainForm button[type=submit]:not([formaction])")
    esperar_ate(page, lambda: editor.envios)
    assert page.locator("#doc-confirm-modal-documento.show").count() == 0
    assert len(editor.envios) == 1


def test_miniaturas_da_primeira_pagina_dos_existentes(editor):
    page = editor.page
    page.wait_for_function(
        "[...document.querySelectorAll('#document-list-documento [data-miniatura]')]"
        ".every(e => e.dataset.miniaturaEstado === 'pdf')",
        timeout=15_000,
    )
    assert page.locator("#document-list-documento [data-miniatura] canvas").count() == 3
    if os.environ.get("E2E_SCREENSHOT"):
        page.set_viewport_size({"width": 1400, "height": 800})
        page.screenshot(path=os.environ["E2E_SCREENSHOT"])


def test_miniatura_de_arquivo_novo_antes_de_enviar(editor, tmp_path):
    page = editor.page
    novo = tmp_path / "novo.pdf"
    novo.write_bytes(_pdf_bytes())
    page.set_input_files("#drop-upload-input-documento", str(novo))
    linha_nova = page.locator("#document-list-documento .document-row:visible").last
    linha_nova.locator("[data-miniatura][data-miniatura-estado='pdf']").wait_for(timeout=15_000)
    assert linha_nova.locator("[data-miniatura]").get_attribute("data-miniatura-url").startswith("blob:")
