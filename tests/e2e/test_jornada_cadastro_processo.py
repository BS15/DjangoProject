"""Jornada E2E 1 — cadastro de processo e documentos pelo formset dinâmico.

docs/fluxos/pagamentos.md §6–7 e guia do operador 3.1–3.2: o operador cadastra a capa
(com ``trigger_a_empenhar``), cai no Hub e anexa documentos pelo spoke Documentos, cujo
formset é montado por ``documento_formset_manager.js`` (adicionar/remover linhas,
renumeração de prefixos, ``TOTAL_FORMS``, campo de ordem).
"""

from urllib.parse import urlsplit

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import DocumentoProcesso, Processo, ProcessoStatus
from tests.conftest import pdf_bytes, status_de

ARQUIVO_PDF = {"mimeType": "application/pdf", "buffer": pdf_bytes()}


def _preencher_capa(pagina, builder):
    """Preenche a capa com trigger 'A EMPENHAR' e devolve o credor usado."""
    credor = builder.credor()
    tipo = builder.tipo_pagamento("CONTAS FIXAS")
    forma = builder.forma_pagamento("PIX")
    pagina.abrir(reverse("pagamentos:processo_create"))
    pagina.select_option("#id_processo-tipo_pagamento", str(tipo.pk))
    pagina.select_option("#id_processo-forma_pagamento", str(forma.pk))
    pagina.select_option("#id_processo-credor", str(credor.pk))
    pagina.fill("#id_processo-valor_bruto", "1500.00")
    pagina.fill("#id_processo-valor_liquido", "1500.00")
    pagina.fill("#id_processo-data_vencimento", "2026-03-01")
    pagina.fill("#id_processo-data_pagamento", "2026-03-01")

    # O trigger "A EMPENHAR" desabilita e limpa os campos de empenho (JS da tela).
    pagina.fill("#id_processo-n_nota_empenho", "2026NE000001")
    pagina.check("#id_trigger_a_empenhar")
    assert pagina.is_disabled("#id_processo-n_nota_empenho")
    assert pagina.input_value("#id_processo-n_nota_empenho") == ""

    with pagina.expect_navigation():
        pagina.get_by_role("button", name="Salvar Capa e Ir ao Hub").click()
    return credor


@pytest.mark.known_bug("BUG-056")
def test_salvar_capa_leva_ao_hub(pagina_de, personas, builder):
    """Guia 3.1: 'Salvar Capa e Ir ao Hub' — o operador continua o cadastro pelo Hub."""
    pagina = pagina_de(personas["operador"])
    credor = _preencher_capa(pagina, builder)
    processo = Processo.objects.get(credor=credor)
    hub = reverse("pagamentos:process_detail", args=[processo.pk])
    assert urlsplit(pagina.url).path == hub, f"Após salvar a capa o navegador foi para {pagina.url}"


def test_operador_cadastra_capa_e_anexa_documentos(pagina_de, personas, builder):
    pagina = pagina_de(personas["operador"])

    # --- Capa (§6) -------------------------------------------------------------------
    credor = _preencher_capa(pagina, builder)
    processo = Processo.objects.get(credor=credor)
    assert status_de(processo) == ProcessoStatus.A_EMPENHAR
    assert pagina.get_by_text(f"Processo #{processo.pk} inserido com sucesso").is_visible()
    tipo_doc = builder.tipo_documento("NOTA FISCAL (NF)", processo.tipo_pagamento)

    # O redirecionamento ao Hub após salvar é o BUG-056; segue-se pelo Hub diretamente.
    pagina.abrir(reverse("pagamentos:process_detail", args=[processo.pk]))

    # --- Hub → spoke Documentos (§7) --------------------------------------------------
    pagina.locator('a[data-spoke="documentos"]').click()
    pagina.wait_for_url(f"**{reverse('pagamentos:processo_documentos_detail', args=[processo.pk])}*")

    adicionar = pagina.locator('.add-doc-row-btn[data-doc-prefix="documento"]')
    linhas = pagina.locator("#document-list-documento .document-row:visible")
    for _ in range(3):
        adicionar.click()
    assert linhas.count() == 3
    assert pagina.locator("#doc-count-badge-documento").inner_text().startswith("3")

    for indice in range(3):
        linha = linhas.nth(indice)
        linha.locator("select[name$='-tipo']").select_option(str(tipo_doc.pk))
        linha.locator("input[type=file]").set_input_files({**ARQUIVO_PDF, "name": f"doc{indice}.pdf"})

    # Remove a linha do meio: o formset deve enviar só as outras duas, na ordem 1 e 2.
    linhas.nth(1).locator(".remove-doc-btn").click()
    assert linhas.count() == 2
    ordens = [linhas.nth(i).locator("input[name$='-ordem']").input_value() for i in range(2)]
    assert ordens == ["1", "2"]

    pagina.get_by_role("button", name="Salvar Documentos").click()
    pagina.wait_for_load_state()

    documentos = list(DocumentoProcesso.objects.filter(processo=processo).order_by("ordem"))
    assert [d.ordem for d in documentos] == [1, 2]
    assert all(d.tipo_id == tipo_doc.pk for d in documentos)
    nomes = [d.arquivo.name.rsplit("/", 1)[-1] for d in documentos]
    assert nomes[0].startswith("doc0") and nomes[1].startswith("doc2"), nomes
