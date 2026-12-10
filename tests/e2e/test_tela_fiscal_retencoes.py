"""JavaScript da tela "Liquidações e retenções" — docs/fluxos/retencoes.md §1.

É a origem de toda retenção: os testes com o cliente do Django postam o JSON
direto no endpoint e não exercitam o script da tela. Aqui o script roda no
Chromium e o JSON que ele monta é, em seguida, enviado ao endpoint real e
agrupado no painel de retenções (ponta a ponta até o agrupamento).

Regressões: modelo de linha de retenção e barra "Salvar Todos e Sair" fora de
qualquer ``{% block %}`` (não renderizados: "Adicionar Imposto" não fazia nada
e o script quebrava ao carregar) e busca de CPF/CNPJ do credor em rota
inexistente (``/api/credor/<id>/`` em vez de ``/cadastros/api/credor/<id>/``).
"""

import json
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso
from apps.retencoes.models import CodigosImposto, DocumentoFiscal, RetencaoImposto
from tests.e2e.conftest import abrir_pagina

pytestmark = pytest.mark.django_db

URL_SALVAR = "/salvar/action/"
URL_ALTERNAR = "/alternar/action/"
URL_CREDOR = "/cadastros/api/credor/"
CNPJ = "12.345.678/0001-90"


def _clicar(locator):
    """Clique via DOM: sem o CSS (estáticos respondem 404) o layout se sobrepõe."""
    locator.evaluate("el => el.click()")


@pytest.fixture
def cenario(builder, persona_factory):
    codigo, _ = CodigosImposto.objects.get_or_create(
        codigo="1708", defaults={"aliquota": Decimal("1.50"), "regra_competencia": "emissao"}
    )
    processo = builder.criar(EstadoProcesso.A_EMPENHAR, valor=Decimal("1000.00"))
    documento = builder.anexar(processo, "NOTA FISCAL (NF)")
    editor = persona_factory("editor_fiscal", grupos=["FUNCIONARIO(A) CONTAS A PAGAR"])
    return {
        "codigo": codigo,
        "credor": builder.credor(),
        "processo": processo,
        "documento": documento,
        "editor": editor,
        "url_tela": reverse("pagamentos:processo_fiscais_detail", kwargs={"pk": processo.pk}),
    }


def _html(cenario):
    resposta = cenario["editor"].get(cenario["url_tela"])
    assert resposta.status_code == 200
    return resposta.content.decode()


def _marcar_nota(cenario):
    url = reverse(
        "pagamentos:toggle_documento_fiscal_action",
        kwargs={"processo_pk": cenario["processo"].pk, "documento_pk": cenario["documento"].pk},
    )
    resposta = cenario["editor"].post(url)
    assert resposta.status_code == 200, resposta.content
    return DocumentoFiscal.objects.get(pk=resposta.json()["nota_id"])


def test_marcar_documento_como_fiscal_chama_a_action(cenario):
    html = _html(cenario)
    with abrir_pagina(html, {URL_ALTERNAR: {"status": "created", "nota_id": 1}}) as estado:
        assert estado.erros_js == [], f"Erros de JavaScript ao carregar: {estado.erros_js}"
        with estado.page.expect_request(lambda req: URL_ALTERNAR in req.url):
            _clicar(estado.page.locator(f'.toggle-fiscal-btn[data-doc-id="{cenario["documento"].pk}"]'))


def test_registrar_retencao_pela_tela_ate_o_agrupamento(cenario, persona_factory):
    nota = _marcar_nota(cenario)
    html = _html(cenario)
    credor, codigo = cenario["credor"], cenario["codigo"]

    respostas = {
        URL_CREDOR: {"sucesso": True, "cpf_cnpj": CNPJ},
        URL_SALVAR: {"status": "ok", "message": "Nota fiscal salva com sucesso."},
    }
    with abrir_pagina(html, respostas) as estado:
        page = estado.page
        assert estado.erros_js == [], f"Erros de JavaScript ao carregar: {estado.erros_js}"
        assert page.locator("#btn-salvar-todos-sair").count() == 1

        painel = page.locator(f"#nf-panel-{cenario['documento'].pk}")
        painel.locator('[data-field="nome_emitente"]').select_option(str(credor.pk))
        page.wait_for_function(
            "el => el.value !== ''", arg=painel.locator(".nf-cnpj-display").element_handle()
        )
        assert painel.locator(".nf-cnpj-display").input_value() == CNPJ

        painel.locator('[data-field="serie_nota_fiscal"]').fill("A1")
        painel.locator('[data-field="numero_nota_fiscal"]').fill("555")
        painel.locator('[data-field="data_emissao"]').fill("2026-11-10")
        painel.locator('[data-field="valor_bruto"]').fill("1000.00")
        _clicar(painel.locator(".tem-retencao-toggle"))
        assert painel.locator(".tax-body tr").count() == 0
        _clicar(painel.locator(".add-tax-btn"))
        linha = painel.locator(".tax-body tr")
        assert linha.count() == 1, "Adicionar Imposto não criou a linha de retenção"

        linha.locator(".tax-beneficiario-select").select_option(str(credor.pk))
        page.wait_for_function(
            "el => el.value !== ''", arg=linha.locator(".tax-beneficiario-cnpj").element_handle()
        )
        linha.locator(".tax-code-select").select_option(str(codigo.pk))
        linha.locator(".tax-rend-input").fill("1000.00")
        linha.locator(".tax-val-input").fill("15.00")

        _clicar(painel.locator(".save-nf-btn"))
        page.wait_for_function(
            "id => document.getElementById('save-status-' + id).textContent.includes('Salvo')", arg=nota.pk
        )
        payload = estado.ultimo_json_enviado(URL_SALVAR)
        assert estado.erros_js == [], estado.erros_js

    assert payload["imposto_codes"] == [str(codigo.pk)]
    assert payload["imposto_values"] == ["15.00"]
    assert payload["imposto_beneficiarios"] == [str(credor.pk)]
    assert any(f"{URL_CREDOR}{credor.pk}/" in url for url, _ in estado.requisicoes)

    # O JSON montado pelo script é aceito pelo endpoint real…
    url_salvar = reverse(
        "pagamentos:salvar_nota_fiscal_action",
        kwargs={"processo_pk": cenario["processo"].pk, "nota_pk": nota.pk},
    )
    resposta = cenario["editor"].post(url_salvar, data=json.dumps(payload), content_type="application/json")
    assert resposta.status_code == 200, resposta.content
    retencao = RetencaoImposto.objects.get(nota_fiscal=nota)
    assert retencao.valor == Decimal("15.00")

    # …e a retenção chega ao painel e é agrupada pelo operador de retenções.
    operador = persona_factory("ret", grupos=["OPERADOR(A) DE RETENÇÕES"])
    painel_resp = operador.get(reverse("retencoes:impostos_list"))
    assert f'value="{retencao.pk}"' in painel_resp.content.decode()
    resposta = operador.post(reverse("retencoes:agrupar_retencoes_action"),
                         {"retencao_ids": [retencao.pk], "confirmar_avisos": "1"})
    assert resposta.status_code == 302
    retencao.refresh_from_db()
    assert retencao.processo_pagamento is not None
    assert retencao.processo_pagamento.valor_bruto == Decimal("15.00")
