"""Jornada E2E 2 — vinculação de comprovantes no painel interativo.

docs/fluxos/pagamentos.md §13, guia 3.8 e
docs/desenvolvedor/processamento_comprovantes_pagamento.md §7: o operador envia o PDF do
banco, o painel fatia as páginas (modo manual, sem OCR), o operador revisa credor, valor e
data de cada página, seleciona as que somam o valor líquido do processo e confirma a
vinculação. A regra "soma = valor líquido" é validada no navegador antes da requisição.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import ComprovanteDePagamento, ProcessoStatus
from tests.conftest import pdf_bytes, status_de


def _processo_lancado(builder, valor):
    processo = builder.em_status(ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False,
                                 valor=Decimal(valor))
    builder.documento_orcamentario(processo)
    return processo


def _fatiar(pagina, paginas):
    pagina.abrir(reverse("pagamentos:painel_comprovantes"))
    pagina.set_input_files("#pdf_banco", {"name": "extrato.pdf", "mimeType": "application/pdf",
                                          "buffer": pdf_bytes(paginas)})
    pagina.select_option("#modo-extracao", "manual")
    pagina.click("#btn-processar")
    pagina.locator(".comp-row").nth(paginas - 1).wait_for()
    assert pagina.locator(".comp-row").count() == paginas


def _revisar(pagina, idx, *, valor, credor, data="2026-02-20"):
    pagina.fill(f'.comp-valor[data-idx="{idx}"]', valor)
    pagina.fill(f'.comp-credor[data-idx="{idx}"]', credor)
    pagina.fill(f'.comp-data[data-idx="{idx}"]', data)


def _aguardar_dialogos(pagina, quantidade):
    for _ in range(100):
        if len(pagina.dialogos) >= quantidade:
            return
        pagina.wait_for_timeout(100)
    raise AssertionError(f"Esperava {quantidade} diálogo(s); vieram {pagina.dialogos}")


def test_operador_fatia_revisa_e_vincula_comprovantes(pagina_de, personas, builder):
    processo_a = _processo_lancado(builder, "1000.00")
    processo_b = _processo_lancado(builder, "600.00")
    pagina = pagina_de(personas["operador"])

    _fatiar(pagina, 3)
    _revisar(pagina, 0, valor="400.00", credor=processo_a.credor.nome)
    _revisar(pagina, 1, valor="600.00", credor=processo_a.credor.nome, data="2026-02-21")
    pagina.check('.comp-check[data-idx="0"]')

    # Soma (R$ 400) diferente do líquido (R$ 1.000): o navegador barra antes de enviar.
    pagina.click(f'.btn-vincular[data-id="{processo_a.pk}"]')
    _aguardar_dialogos(pagina, 1)
    assert pagina.dialogos[-1].startswith("Validação falhou")
    assert status_de(processo_a) == ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE

    # Duas páginas somando o líquido destacam o processo e permitem a vinculação.
    pagina.check('.comp-check[data-idx="1"]')
    assert pagina.locator("#txt-soma-selecionados").inner_text() == "1.000,00"
    assert "selecionavel-ativo" in pagina.locator(f'.processo-row[data-id="{processo_a.pk}"]').get_attribute("class")

    pagina.click(f'.btn-vincular[data-id="{processo_a.pk}"]')
    _aguardar_dialogos(pagina, 3)  # confirmação + resultado
    assert pagina.dialogos[1].startswith("Confirmar vinculação?")
    assert "Erro" not in pagina.dialogos[2], pagina.dialogos[2]

    assert status_de(processo_a) == ProcessoStatus.PAGO_EM_CONFERENCIA
    comprovantes = ComprovanteDePagamento.objects.filter(processo=processo_a).order_by("valor_pago")
    assert [c.valor_pago for c in comprovantes] == [Decimal("400.00"), Decimal("600.00")]
    assert {c.credor_nome for c in comprovantes} == {processo_a.credor.nome}
    processo_a.refresh_from_db()
    assert processo_a.data_pagamento in {date(2026, 2, 20), date(2026, 2, 21)}

    # O painel retira as páginas vinculadas e o processo baixado; sobra o restante.
    assert pagina.locator(".comp-row").count() == 1
    assert pagina.locator(f'.processo-row[data-id="{processo_a.pk}"]').count() == 0

    _revisar(pagina, 0, valor="600.00", credor=processo_b.credor.nome)
    pagina.check('.comp-check[data-idx="0"]')
    pagina.click(f'.btn-vincular[data-id="{processo_b.pk}"]')
    _aguardar_dialogos(pagina, 5)
    assert status_de(processo_b) == ProcessoStatus.PAGO_EM_CONFERENCIA
    assert pagina.locator(".comp-row").count() == 0


@pytest.mark.known_bug("BUG-033")
def test_edicao_do_operador_sobrevive_a_ordenacao(pagina_de, personas, builder):
    """§7.2: o valor revisado pelo operador é o que segue; ordenar a tabela não pode descartá-lo."""
    _processo_lancado(builder, "1000.00")
    pagina = pagina_de(personas["operador"])
    _fatiar(pagina, 2)
    _revisar(pagina, 0, valor="400.00", credor="Fornecedor Revisado")

    pagina.locator('#tabela-comprovantes th.sortable-col[data-col="pagina"]').click()

    assert pagina.input_value('.comp-valor[data-idx="0"]') == "400.00"
    assert pagina.input_value('.comp-credor[data-idx="0"]') == "Fornecedor Revisado"
