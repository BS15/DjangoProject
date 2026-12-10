"""Sincronização com o relatório de pagamentos do SISCAC (PDF): leitura, conciliação e divergências.

Código: ``apps/pagamentos/utils.py`` (``parse_siscac_report``) e
``apps/pagamentos/views/support/sync/pagamentos.py``.
"""

import io
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso
from apps.pagamentos.utils import parse_siscac_report, safe_split
from apps.pagamentos.views.support.sync.pagamentos import sync_siscac_payments
from tests.conftest import mensagens

pytestmark = pytest.mark.django_db


def _pdf_siscac(linhas):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for linha in linhas:
        pdf.drawString(30, y, linha)
        y -= 16
    pdf.save()
    return buf.getvalue()


def _processo_pago(
    builder,
    *,
    nome="Limpeza Ltda",
    valor="1500.00",
    empenho="2026NE00012",
    comprovante="123456",
    siscac="",
):
    processo = builder.em_status(
        EstadoProcesso.PAGO_EM_CONFERENCIA,
        valor=Decimal(valor),
        credor=builder.credor(nome=nome, tipo="PJ"),
    )
    processo.documentos_orcamentarios.update(numero_nota_empenho=empenho)
    processo.comprovantes_pagamento.update(numero_comprovante=comprovante)
    if siscac:
        type(processo).objects.filter(pk=processo.pk).update(n_pagamento_siscac=siscac)
        processo.refresh_from_db()
    return processo


def _pagamento(**extra):
    dados = {
        "siscac_pg": "2026PG00077",
        "credor": "LIMPEZA LTDA",
        "nota_empenho": "2026NE00012",
        "valor_total": Decimal("1500.00"),
        "comprovante": "123456",
    }
    dados.update(extra)
    return dados


class TestLeituraDoRelatorio:
    def test_consolida_lancamentos_por_pagamento_e_guarda_o_comprovante(self):
        arquivo = io.BytesIO(
            _pdf_siscac(
                [
                    "Nº do Comprovante: 123.456",
                    "2026PG00077 LIMPEZA LTDA 2026NE00012 Servico 1.000,00",
                    "2026PG00077 LIMPEZA LTDA 2026NE00012 Servico 500,00",
                    "Nº do Comprovante: 999-1",
                    "2026PG00078 GRAFICA SA 2026NE00013 Banner 80,50",
                    "linha qualquer sem padrao",
                ]
            )
        )
        pagamentos = {p["siscac_pg"]: p for p in parse_siscac_report(arquivo)}
        assert set(pagamentos) == {"2026PG00077", "2026PG00078"}
        assert pagamentos["2026PG00077"]["valor_total"] == Decimal("1500.00")
        assert pagamentos["2026PG00077"]["comprovante"] == "123456"
        assert pagamentos["2026PG00078"]["comprovante"] == "999-1"
        assert pagamentos["2026PG00078"]["credor"] == "GRAFICA SA"

    def test_safe_split(self):
        assert safe_split("Credor: ACME", "Credor:") == "ACME"
        assert safe_split("sem chave", "Credor:") == ""


class TestConciliacao:
    def test_par_conferido_grava_numero_do_pagamento(self, builder):
        processo = _processo_pago(builder)
        resultado = sync_siscac_payments([_pagamento()])
        processo.refresh_from_db()
        assert processo.n_pagamento_siscac == "2026PG00077"
        assert [s["id"] for s in resultado["sucessos"]] == [processo.pk]
        assert (
            resultado["divergencias"] == [] and resultado["retroativos_corrigidos"] == 0
        )
        assert processo.pk not in [n["id"] for n in resultado["nao_encontrados"]]

    def test_numero_anterior_diferente_conta_como_correcao_retroativa(self, builder):
        processo = _processo_pago(builder, siscac="2026PG00001")
        resultado = sync_siscac_payments([_pagamento()])
        processo.refresh_from_db()
        assert processo.n_pagamento_siscac == "2026PG00077"
        assert resultado["retroativos_corrigidos"] == 1

    @pytest.mark.parametrize(
        "campo, valor",
        [("credor", "OUTRA EMPRESA"), ("valor_total", Decimal("1499.00"))],
    )
    def test_credor_ou_valor_diferente_vira_divergencia(self, builder, campo, valor):
        processo = _processo_pago(builder)
        resultado = sync_siscac_payments([_pagamento(**{campo: valor})])
        processo.refresh_from_db()
        assert not processo.n_pagamento_siscac
        assert [d["processo_id"] for d in resultado["divergencias"]] == [processo.pk]
        assert resultado["sucessos"] == []

    def test_lancamento_sem_comprovante_e_ignorado_e_processo_fica_orfao(self, builder):
        processo = _processo_pago(builder)
        resultado = sync_siscac_payments([_pagamento(comprovante=None)])
        assert resultado["sucessos"] == [] and resultado["divergencias"] == []
        assert processo.pk in [n["id"] for n in resultado["nao_encontrados"]]

    def test_processo_ja_sincronizado_nao_e_orfao(self, builder):
        processo = _processo_pago(builder, siscac="2026PG00050")
        resultado = sync_siscac_payments([])
        assert processo.pk not in [n["id"] for n in resultado["nao_encontrados"]]


class TestTelas:
    def test_painel_exige_permissao(self, personas):
        url = reverse("pagamentos:sincronizar_siscac")
        assert personas["sem_permissao"].get(url).status_code == 403
        assert personas["operador"].get(url).status_code == 200

    def test_upload_concilia_e_mostra_resultado(self, builder, personas):
        processo = _processo_pago(builder)
        pdf = _pdf_siscac(
            [
                "Nº do Comprovante: 123.456",
                "2026PG00077 LIMPEZA LTDA 2026NE00012 Servico 1.500,00",
            ]
        )
        resposta = personas["operador"].post(
            reverse("pagamentos:sincronizar_siscac_auto_action"),
            {"siscac_pdf": SimpleUploadedFile("siscac.pdf", pdf)},
        )
        assert resposta.status_code == 200
        assert [s["id"] for s in resposta.context["resultados"]["sucessos"]] == [
            processo.pk
        ]

    def test_upload_sem_pdf_e_recusado(self, personas):
        resposta = personas["operador"].post(
            reverse("pagamentos:sincronizar_siscac_auto_action"),
            {"siscac_pdf": SimpleUploadedFile("siscac.txt", b"x")},
            follow=True,
        )
        assert any("PDF inválido" in m for m in mensagens(resposta))

    def test_pdf_corrompido_volta_com_mensagem_sem_500(self, personas):
        resposta = personas["operador"].post(
            reverse("pagamentos:sincronizar_siscac_auto_action"),
            {"siscac_pdf": SimpleUploadedFile("siscac.pdf", b"nao e pdf")},
            follow=True,
        )
        assert resposta.status_code == 200
        assert any(
            "Erro ao processar o relatório SISCAC" in m for m in mensagens(resposta)
        )

    def test_forcar_divergencia_grava_e_conta_erros(self, builder, personas):
        processo = _processo_pago(builder)
        resposta = personas["operador"].post(
            reverse("pagamentos:sincronizar_siscac_resolver_divergencias_action"),
            {
                "force_sync_ids": [
                    f"{processo.pk}|2026PG00099",
                    "invalido",
                    "999999|2026PG00001",
                ]
            },
            follow=True,
        )
        processo.refresh_from_db()
        assert processo.n_pagamento_siscac == "2026PG00099"
        msgs = mensagens(resposta)
        assert any("1 divergência(s) confirmada(s)" in m for m in msgs)
        assert any("2 divergência(s) não puderam" in m for m in msgs)
