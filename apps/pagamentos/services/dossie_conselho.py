"""Dossiê da reunião do Conselho Fiscal (plano de integração, seção 7.5): PDF + planilha.

PDF: capa, totais do período (por tipo, credor e mês), lista dos processos com relator, situação e
risco, exceções (contingências, avisos reconhecidos, valores a receber), amostra e semente, e as
análises com ressalva ou diligência. Planilha: a lista completa, uma linha por processo. É o que vai
ao sistema de processos (1Doc) com a minuta do parecer.
"""

from __future__ import annotations

import io
from collections import defaultdict
from decimal import Decimal

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from apps.pagamentos.domain_models import Processo, ReuniaoConselhoFiscal
from commons.integracoes.models import ReferenciaExterna
from commons.shared.planilha import linha_segura
from commons.workflow.models import AvisoReconhecido


def _moeda(valor) -> str:
    valor = Decimal(valor or 0)
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _data(valor) -> str:
    return valor.strftime("%d/%m/%Y") if valor else ""


def linhas(reuniao: ReuniaoConselhoFiscal) -> list[dict]:
    """Uma linha por processo da pauta (com ou sem análise), ordenada pelo risco."""
    analises = {a.processo_id: a for a in reuniao.analises.select_related("relator__usuario")}
    resultado = []
    processos = reuniao.processos_em_pauta.select_related("credor", "tipo_pagamento").order_by("pk")
    for p in processos:
        a = analises.get(p.pk)
        ref = ReferenciaExterna.do_objeto(p, tipo=ReferenciaExterna.PRINCIPAL).first()
        resultado.append({
            "processo": p.pk,
            "numero_gecap": p.numero_gecap or "",
            "protocolo": ref.protocolo if ref else "",
            "hash": p.arquivo_final_hash or (ref.hash_registrado if ref else ""),
            "credor": getattr(p.credor, "nome", ""),
            "tipo": str(p.tipo_pagamento or ""),
            "valor": p.valor_liquido or Decimal(0),
            "data_pagamento": p.data_pagamento,
            "estado": p.rotulo_estado,
            "relator": str(a.relator) if a and a.relator else "",
            "situacao": a.get_situacao_display() if a else "Sem análise",
            "selecao": a.get_motivo_selecao_display() if a else "",
            "risco": a.pontuacao_risco if a else 0,
            "motivos": "; ".join(m.get("descricao", "") + (f" ({m['detalhe']})" if m.get("detalhe") else "")
                                 for m in (a.motivos_risco if a else [])),
            "observacao": a.observacao if a else "",
            "analisado_em": a.analisado_em if a else None,
        })
    resultado.sort(key=lambda linha: (-linha["risco"], linha["processo"]))
    return resultado


def totais(dados: list[dict]) -> dict:
    por_tipo, por_credor, por_mes = defaultdict(lambda: [0, Decimal(0)]), defaultdict(lambda: [0, Decimal(0)]), \
        defaultdict(lambda: [0, Decimal(0)])
    for linha in dados:
        for tabela, chave in ((por_tipo, linha["tipo"] or "—"), (por_credor, linha["credor"] or "—"),
                              (por_mes, linha["data_pagamento"].strftime("%m/%Y") if linha["data_pagamento"]
                               else "—")):
            tabela[chave][0] += 1
            tabela[chave][1] += linha["valor"]
    ordenar = lambda t: sorted(t.items(), key=lambda kv: -kv[1][1])
    return {"tipo": ordenar(por_tipo), "credor": ordenar(por_credor)[:15], "mes": sorted(por_mes.items()),
            "quantidade": len(dados), "valor": sum((linha["valor"] for linha in dados), Decimal(0))}


def excecoes(reuniao: ReuniaoConselhoFiscal) -> list[tuple[int, str, str]]:
    """(processo, tipo, descrição) das contingências, avisos reconhecidos e valores a receber da pauta."""
    ids = list(reuniao.processos_em_pauta.values_list("pk", flat=True))
    itens = []
    for p in Processo.objects.filter(pk__in=ids).prefetch_related("contingencias", "valores_a_receber"):
        for c in p.contingencias.all():
            itens.append((p.pk, "Contingência", str(c)))
        for v in p.valores_a_receber.all():
            itens.append((p.pk, "Valor a receber", str(v)))
    ct = ContentType.objects.get_for_model(Processo)
    for aviso in AvisoReconhecido.objects.filter(content_type=ct, object_id__in=ids).select_related("usuario"):
        quem = aviso.usuario.get_username() if aviso.usuario else "sistema"
        itens.append((aviso.object_id, "Aviso reconhecido",
                      f"{aviso.mensagem} — ciente: {quem} em {_data(aviso.criado_em)}"))
    return sorted(itens)


def gerar_pdf(reuniao: ReuniaoConselhoFiscal) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    estilos = getSampleStyleSheet()
    pequeno = estilos["BodyText"].clone("pequeno", fontSize=7.5, leading=9)
    dados = linhas(reuniao)
    soma = totais(dados)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                            topMargin=1.5 * cm, bottomMargin=1.5 * cm, title=f"Dossiê - {reuniao}")

    def tabela(cabecalho, corpo, larguras=None):
        t = Table([cabecalho] + corpo, colWidths=larguras, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9ecef")),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        return t

    p = Paragraph
    historia = [
        p(getattr(settings, "ORGAO_NOME_COMPLETO", "") or "Conselho Fiscal", estilos["Title"]),
        p(f"Dossiê da {reuniao}", estilos["Heading1"]),
        p(f"Período: {_data(reuniao.periodo_inicio)} a {_data(reuniao.periodo_fim)} · "
          f"Data da reunião: {_data(reuniao.data_reuniao) or 'a definir'} · Gerado em "
          f"{timezone.localtime().strftime('%d/%m/%Y %H:%M')}", estilos["BodyText"]),
        p(f"Processos na pauta: {soma['quantidade']} · Valor total: {_moeda(soma['valor'])}", estilos["BodyText"]),
    ]
    modo = reuniao.modo_revisao or "integral"
    if modo == "risco":
        obrigatorias = reuniao.analises.filter(selecionada=True).count()
        historia.append(p(f"Modo de revisão: por risco com amostra. Selecionados: {obrigatorias} de "
                          f"{soma['quantidade']}. Semente da amostra: {reuniao.semente_amostra} "
                          "(a mesma semente reproduz a mesma amostra).", estilos["BodyText"]))
    else:
        historia.append(p("Modo de revisão: integral (todos os processos da pauta são analisados; a pontuação "
                          "de risco só ordena e destaca).", estilos["BodyText"]))
    if reuniao.parecer_numero:
        historia.append(p(f"Parecer nº {reuniao.parecer_numero}, registrado em "
                          f"{_data(reuniao.parecer_registrado_em)}.", estilos["BodyText"]))
    historia.append(Spacer(1, 0.4 * cm))

    for titulo, chave in (("Totais por tipo de pagamento", "tipo"), ("Maiores credores", "credor"),
                          ("Totais por mês de pagamento", "mes")):
        historia.append(p(titulo, estilos["Heading3"]))
        historia.append(tabela(["", "Processos", "Valor"],
                               [[p(str(k), pequeno), n, _moeda(v)] for k, (n, v) in soma[chave]],
                               [14 * cm, 3 * cm, 4 * cm]))
    historia.append(PageBreak())
    historia.append(p("Processos da pauta (ordem de risco)", estilos["Heading2"]))
    historia.append(tabela(
        ["Proc.", "Credor", "Tipo", "Valor", "Pago em", "Relator", "Situação", "Seleção", "Risco", "Motivos"],
        [[f"#{linha['processo']}", p(linha["credor"], pequeno), p(linha["tipo"], pequeno), _moeda(linha["valor"]),
          _data(linha["data_pagamento"]), p(linha["relator"], pequeno), p(linha["situacao"], pequeno),
          p(linha["selecao"], pequeno), linha["risco"], p(linha["motivos"], pequeno)] for linha in dados],
        [1.3 * cm, 4.2 * cm, 2.6 * cm, 2.4 * cm, 1.8 * cm, 3 * cm, 2.4 * cm, 2.4 * cm, 1.1 * cm, 5.5 * cm],
    ))

    registrados = [linha for linha in dados if linha["protocolo"] or linha["hash"]]
    if registrados:
        historia.append(p("Registro no sistema de processos (conteúdo apreciado)", estilos["Heading2"]))
        historia.append(tabela(["Proc.", "Número GeCap", "Protocolo", "SHA-256 do PDF registrado"],
                               [[f"#{linha['processo']}", linha["numero_gecap"], linha["protocolo"],
                                 p(linha["hash"], pequeno)] for linha in registrados],
                               [1.5 * cm, 4 * cm, 4 * cm, 16.5 * cm]))

    itens = excecoes(reuniao)
    if itens:
        historia.append(p("Exceções registradas", estilos["Heading2"]))
        historia.append(tabela(["Proc.", "Tipo", "Descrição"],
                               [[f"#{pk}", tipo, p(texto, pequeno)] for pk, tipo, texto in itens],
                               [1.5 * cm, 3.5 * cm, 21 * cm]))
    observacoes = [linha for linha in dados if linha["observacao"]]
    if observacoes:
        historia.append(p("Ressalvas e diligências dos relatores", estilos["Heading2"]))
        historia.append(tabela(["Proc.", "Relator", "Situação", "Observação"],
                               [[f"#{linha['processo']}", p(linha["relator"], pequeno), p(linha["situacao"], pequeno),
                                 p(linha["observacao"], pequeno)] for linha in observacoes],
                               [1.5 * cm, 4 * cm, 3.5 * cm, 17 * cm]))
    doc.build(historia)
    return buffer.getvalue()


def gerar_planilha(reuniao: ReuniaoConselhoFiscal) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Pauta"
    cabecalho = ["Processo", "Número GeCap", "Protocolo externo", "SHA-256 registrado", "Credor", "Tipo", "Valor líquido", "Data de pagamento", "Estado", "Relator",
                 "Situação", "Seleção", "Pontuação de risco", "Motivos", "Observação", "Analisado em"]
    ws.append(cabecalho)
    for celula in ws[1]:
        celula.font = Font(bold=True)
    for linha in linhas(reuniao):
        ws.append(linha_segura([linha["processo"], linha["numero_gecap"], linha["protocolo"], linha["hash"], linha["credor"],
                   linha["tipo"], float(linha["valor"]), linha["data_pagamento"], linha["estado"], linha["relator"], linha["situacao"], linha["selecao"], linha["risco"],
                   linha["motivos"], linha["observacao"],
                   timezone.localtime(linha["analisado_em"]).replace(tzinfo=None) if linha["analisado_em"] else None]))
    ws.freeze_panes = "A2"
    for coluna, largura in zip("ABCDEFGHIJKLMNOP", (10, 20, 18, 66, 40, 22, 14, 14, 26, 28, 20, 22, 10, 60, 60, 18),
                               strict=True):
        ws.column_dimensions[coluna].width = largura
    excecoes_ws = wb.create_sheet("Exceções")
    excecoes_ws.append(["Processo", "Tipo", "Descrição"])
    for item in excecoes(reuniao):
        excecoes_ws.append(linha_segura(item))
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


__all__ = ["excecoes", "gerar_pdf", "gerar_planilha", "linhas", "totais"]
