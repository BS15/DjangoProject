"""JavaScript do painel de baixa em lote — docs/desenvolvedor/processamento_comprovantes_pagamento.md §7.

Regressões de BUG-033 (edições perdidas / soma lida do DOM), BUG-039
(numero_comprovante fora do payload) e BUG-042 (tolerâncias diferentes para
destaque e bloqueio).
"""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso
from tests.e2e.conftest import abrir_pagina, esperar_ate

pytestmark = pytest.mark.django_db

URL_FATIAR = "/api/comprovantes/fatiar/"
URL_VINCULAR = "/api/comprovantes/vincular/"


def _comprovante(pagina, credor, valor, numero):
    return {
        "pagina": pagina,
        "temp_path": f"temp/temp_comprovante_e2e00000_pag{pagina}.pdf",
        "url": f"/pagamentos/api/comprovantes/temporario/temp_comprovante_e2e00000_pag{pagina}.pdf/",
        "credor_extraido": credor,
        "valor_extraido": valor,
        "data_pagamento": "2026-11-28",
        "numero_comprovante": numero,
    }


@pytest.fixture
def painel(personas, builder):
    """Renderiza o painel (operador real, um processo aguardando comprovante) e o abre no Chromium."""
    processo = builder.em_status(EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False)
    resposta = personas["operador"].get(reverse("pagamentos:painel_comprovantes"))
    assert resposta.status_code == 200
    respostas = {
        URL_FATIAR: {
            "sucesso": True,
            "comprovantes": [
                _comprovante(1, "ALFA LTDA", 100.0, "A.AAA.AAA.AAA.AAA.AAA"),
                _comprovante(2, "BETA LTDA", 200.0, "B.BBB.BBB.BBB.BBB.BBB"),
            ],
        },
        URL_VINCULAR: {"sucesso": True, "mensagem": "Vinculado."},
    }
    with abrir_pagina(resposta.content.decode(), respostas) as estado:
        page = estado.page
        page.set_input_files("#pdf_banco", files=[{"name": "banco.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4"}])
        page.evaluate("document.getElementById('form-upload').requestSubmit()")
        page.wait_for_selector('.comp-valor[data-idx="1"]')
        estado.processo = processo
        yield estado
        assert estado.erros_js == [], f"Erros de JavaScript no painel: {estado.erros_js}"


def _dividir_valor_liquido(painel, primeiro=None):
    """Edita os dois comprovantes para somarem o valor líquido do processo e os seleciona."""
    total = painel.processo.valor_liquido
    if primeiro is None:
        primeiro = (total * Decimal("0.6")).quantize(Decimal("0.01"))
    page = painel.page
    page.fill('.comp-valor[data-idx="0"]', str(primeiro))
    page.fill('.comp-valor[data-idx="1"]', str(total - primeiro))
    page.check('.comp-check[data-idx="0"]')
    page.check('.comp-check[data-idx="1"]')
    return primeiro, total - primeiro


def _processos_destacados(page):
    return page.locator(".processo-row.selecionavel-ativo").count()


def _vincular(painel):
    painel.page.click(".btn-vincular")
    esperar_ate(painel.page, lambda: painel.ultimo_json_enviado(URL_VINCULAR) is not None or painel.alertas)


def test_soma_inclui_selecionado_oculto_por_filtro(painel):
    """BUG-033: comprovante selecionado e oculto por filtro não pode virar R$ 0,00 na soma."""
    _dividir_valor_liquido(painel)
    page = painel.page
    page.fill('.comp-credor[data-idx="0"]', "EDITADO")

    page.fill('.col-filter[data-col="credor"]', "EDIT")

    assert page.locator(".comp-row").count() == 1, "o filtro deveria ocultar o segundo comprovante"
    assert _processos_destacados(page) == 1, "soma deixou de conferir com o valor líquido ao filtrar"


def test_edicoes_sobrevivem_ao_filtro_e_vao_no_payload(painel):
    """BUG-033 e BUG-039: o que o operador digitou (e o nº de autenticação) é o que é enviado."""
    primeiro, segundo = _dividir_valor_liquido(painel)
    page = painel.page
    page.fill('.comp-credor[data-idx="0"]', "CREDOR REVISADO")
    page.fill('.comp-data[data-idx="1"]', "2026-12-01")
    page.fill('.col-filter[data-col="credor"]', "zzz")
    page.fill('.col-filter[data-col="credor"]', "")
    page.click('th.sortable-col[data-col="valor"]')

    assert page.input_value('.comp-credor[data-idx="0"]') == "CREDOR REVISADO"

    _vincular(painel)

    enviado = painel.ultimo_json_enviado(URL_VINCULAR)
    assert enviado is not None, f"vinculação não foi enviada; alertas: {painel.alertas}"
    assert enviado["processo_id"] == painel.processo.pk
    por_arquivo = {c["temp_path"]: c for c in enviado["comprovantes"]}
    c1 = por_arquivo["temp/temp_comprovante_e2e00000_pag1.pdf"]
    c2 = por_arquivo["temp/temp_comprovante_e2e00000_pag2.pdf"]
    assert (c1["credor_nome"], Decimal(str(c1["valor_pago"])), c1["numero_comprovante"]) == (
        "CREDOR REVISADO", primeiro, "A.AAA.AAA.AAA.AAA.AAA",
    )
    assert (c2["data_pagamento"], Decimal(str(c2["valor_pago"])), c2["numero_comprovante"]) == (
        "2026-12-01", segundo, "B.BBB.BBB.BBB.BBB.BBB",
    )


@pytest.mark.parametrize(
    ("diferenca", "aceito"),
    [(Decimal("0.00"), True), (Decimal("0.01"), True), (Decimal("0.02"), False)],
)
def test_destaque_e_bloqueio_usam_a_mesma_tolerancia(painel, diferenca, aceito):
    """BUG-042: mesmo critério do turnpike (até R$ 0,01) para destacar e para permitir o vínculo.

    Valores escolhidos para que a comparação em ponto flutuante erre: 0,07 + 999,94 − 1000
    dá 0,0100000000001 em JS, então um critério ``< 0.01`` não destacaria a diferença de um
    centavo. Com 600,01 + 400 (0,00999…) o defeito passaria despercebido.
    """
    assert painel.processo.valor_liquido == Decimal("1000.00"), "valores do teste calibrados para R$ 1.000,00"
    primeiro, _ = _dividir_valor_liquido(painel, primeiro=Decimal("0.06"))
    page = painel.page
    page.fill('.comp-valor[data-idx="0"]', str(primeiro + diferenca))

    assert _processos_destacados(page) == (1 if aceito else 0)

    _vincular(painel)

    enviado = painel.ultimo_json_enviado(URL_VINCULAR)
    assert (enviado is not None) == aceito
    if not aceito:
        assert any("Validação falhou" in alerta for alerta in painel.alertas)
