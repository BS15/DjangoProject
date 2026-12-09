"""Extração dos dados de empenho do PDF do SISCAC (``apps/pagamentos/views/pre_payment/empenho``)."""

import io
from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.pagamentos.views.pre_payment.empenho.helpers import (
    extract_siscac_data,
    sort_pages,
)


def _pdf(paginas):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    for linhas in paginas:
        y = 800
        for linha in linhas:
            pdf.drawString(30, y, linha)
            y -= 16
        pdf.showPage()
    pdf.save()
    return buf.getvalue()


EMPENHO = [
    "Nota de Empenho",
    "Número do Registro: 2026NE00012 Data: 10/01/2026 Ano do Exercício: 2026",
    "Credor: LIMPEZA LTDA",
    "Projetos/Atividades",
    "Valor: 1.000,00",
]
EMPENHO_CONT = ["Projetos/Atividades", "Valor: 500,50"]
LIQUIDACAO = [
    "Liquidação da Nota de Empenho",
    "LIQUIDAÇÃO - NF 1532 serviço de dezembro Registro Contábil: 9",
]
PAGAMENTO = ["Serviço/Produto Adquirido", "Valor Líquido: 1.400,00"]


def test_classifica_paginas_por_conteudo():
    arquivo = io.BytesIO(_pdf([EMPENHO, LIQUIDACAO, PAGAMENTO, ["capa"]]))
    assert sort_pages(arquivo) == {"empenho": [0], "liquidacao": [1], "pagamento": [2]}


def test_extrai_empenho_soma_paginas_e_liquido():
    dados = extract_siscac_data(
        io.BytesIO(_pdf([EMPENHO, EMPENHO_CONT, LIQUIDACAO, PAGAMENTO]))
    )
    assert dados["n_nota_empenho"] == "2026NE00012"
    assert dados["data_empenho"] in (date(2026, 1, 10), "2026-01-10")
    assert dados["ano_exercicio"] == "2026"
    assert dados["credor"] == "LIMPEZA LTDA"
    assert dados["valor_bruto"] == pytest.approx(1500.50)
    assert dados["observacao"] == ["NF 1532 serviço de dezembro"]
    assert dados["valor_liquido"] == pytest.approx(1400.00)


def test_pdf_sem_paginas_reconhecidas_nao_traz_empenho():
    dados = extract_siscac_data(io.BytesIO(_pdf([["documento qualquer"]])))
    assert "n_nota_empenho" not in dados and "valor_liquido" not in dados
    assert dados["observacao"] == []


@pytest.mark.django_db
class TestApi:
    URL = "pagamentos:api_extrair_dados_empenho"

    def _post(self, cliente, arquivo=None):
        from django.urls import reverse

        dados = {"siscac_file": arquivo} if arquivo else {}
        return cliente.post(reverse(self.URL), dados)

    def test_extrai_pela_api(self, personas):
        resposta = self._post(
            personas["operador"], SimpleUploadedFile("siscac.pdf", _pdf([EMPENHO]))
        )
        corpo = resposta.json()
        assert resposta.status_code == 200 and corpo["sucesso"]
        assert "2026NE00012" in str(corpo)

    def test_sem_arquivo_400(self, personas):
        assert self._post(personas["operador"]).status_code == 400

    def test_pdf_sem_empenho_422(self, personas):
        resposta = self._post(
            personas["operador"], SimpleUploadedFile("x.pdf", _pdf([["nada"]]))
        )
        assert resposta.status_code == 422

    def test_arquivo_corrompido_500_com_mensagem(self, personas):
        resposta = self._post(
            personas["operador"], SimpleUploadedFile("x.pdf", b"nao e pdf")
        )
        assert resposta.status_code == 500 and "PDF SISCAC" in resposta.json()["erro"]

    def test_get_405_e_sem_permissao_403(self, personas):
        from django.urls import reverse

        assert personas["operador"].get(reverse(self.URL)).status_code == 405
        assert self._post(personas["sem_permissao"]).status_code == 403
