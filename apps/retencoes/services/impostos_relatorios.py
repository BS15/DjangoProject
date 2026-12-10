"""Geradores de relatorios para retencoes de impostos."""

from __future__ import annotations

from io import BytesIO

from reportlab.pdfgen import canvas


def _stringify_value(value):
    """Converte valores para string previsivel em relatorios textuais."""
    if value is None:
        return ""
    return str(value)


def gerar_relatorio_retencoes_agrupamento_pdf(retencoes, processo_id):
    """Gera PDF simples com o espelho textual das retencoes agrupadas."""
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)

    linhas = [
        "RELATORIO DE RETENCOES AGRUPADAS",
        f"processo_id: {processo_id}",
        "id, nota_fiscal, beneficiario, rendimento_tributavel, data_pagamento, codigo, valor, status, processo_pagamento, competencia",
    ]

    for retencao in retencoes:
        nota_fiscal = getattr(retencao, "nota_fiscal_id", None)
        nota_obj = getattr(retencao, "nota_fiscal", None)
        # Beneficiário: o da retenção; sem ele, o emitente da nota (quem prestou o serviço).
        favorecido = getattr(retencao, "beneficiario", None) or getattr(nota_obj, "nome_emitente", None)
        beneficiario = getattr(favorecido, "nome", "") if favorecido is not None else ""
        # Data de pagamento: a da retenção; sem ela, a do processo que pagou a nota (base da competência).
        data_pagamento = getattr(retencao, "data_pagamento", None)
        if data_pagamento is None and nota_obj is not None:
            data_pagamento = getattr(getattr(nota_obj, "processo", None), "data_pagamento", None)

        codigo_obj = getattr(retencao, "codigo", None)
        codigo_val = getattr(codigo_obj, "codigo", "") if codigo_obj is not None else ""

        status_val = getattr(retencao, "rotulo_estado", "") or ""

        linhas.extend(
            [
                f"id: {retencao.id}",
                f"nota_fiscal: {nota_fiscal}",
                f"beneficiario: {beneficiario}",
                f"rendimento_tributavel: {_stringify_value(getattr(retencao, 'rendimento_tributavel', None))}",
                f"data_pagamento: {_stringify_value(data_pagamento)}",
                f"codigo.codigo: {codigo_val}",
                f"valor: {_stringify_value(getattr(retencao, 'valor', None))}",
                f"status: {status_val}",
                f"processo_pagamento: {_stringify_value(getattr(retencao, 'processo_pagamento_id', None))}",
                f"competencia: {_stringify_value(getattr(retencao, 'competencia', None))}",
                "",
            ]
        )

    y = 800
    for linha in linhas:
        if y < 40:
            pdf.showPage()
            y = 800
        pdf.drawString(36, y, linha[:160])
        y -= 14

    pdf.save()
    return buffer.getvalue()


__all__ = [
    "gerar_relatorio_retencoes_agrupamento_pdf",
]
