"""Tags do componente de listagem (especificação em ``commons/ui/listas.py``).

    {% load ui_listas %}
    {% lista_cabecalho spec lote="grupo" %}                      → <th>…</th> (dentro de <tr>)
    {% lista_linhas spec itens lote="grupo" pode_interagir=x %}  → <tr>…</tr> (dentro de <tbody>)
    {% filtros_rapidos spec filtro_ativo %}                      → botões de filtro pré-definido
    {% status_badge obj %}                                       → badge de status
    {% botao_lote "grupo" url rotulo nome="processo_ids" %}      → formulário que envia a seleção

Seleção em lote: os checkboxes recebem ``data-lote-item="<grupo>"`` e o mestre
``data-lote-mestre="<grupo>"``; ``commons/static/js/ui/selecao_lote.js`` (carregado por
``base_list.html``) cuida de marcar todos, contar e habilitar os botões ``data-lote-acao``.
"""

from django import template
from django.utils.html import format_html
from django.utils.text import Truncator

from commons.shared.text_tools import format_br_date, format_brl_currency
from commons.ui.listas import ListaSpec
from commons.ui.status import CLASSES_BADGE, cor_do_status, rotulo_do_status

register = template.Library()


def _resolver(item, caminho):
    valor = item
    for parte in caminho.split("."):
        if valor is None:
            return None
        valor = getattr(valor, parte, None)
        if callable(valor):
            valor = valor()
    return valor


def _celula(coluna, item):
    valor = _resolver(item, coluna.campo) if coluna.tipo != "template" else None
    texto = ""
    if coluna.tipo in ("texto", "id"):
        texto = "" if valor in (None, "") else str(valor)
        if texto and coluna.truncar:
            texto = Truncator(texto).chars(coluna.truncar)
    elif coluna.tipo == "data":
        texto = format_br_date(valor) if valor else ""
    elif coluna.tipo == "moeda":
        texto = format_brl_currency(valor) if valor is not None else ""
    return {"coluna": coluna, "valor": valor, "texto": texto, "item": item}


@register.inclusion_tag("ui/lista/_cabecalho.html")
def lista_cabecalho(spec: ListaSpec, lote="", pode_interagir=True):
    return {"spec": spec, "lote": lote if pode_interagir else ""}


@register.inclusion_tag("ui/lista/_linhas.html", takes_context=True)
def lista_linhas(context, spec: ListaSpec, itens, lote="", pode_interagir=True):
    linhas = []
    for item in itens:
        bloqueio = spec.bloqueio_lote(item) if (lote and spec.bloqueio_lote) else None
        linhas.append({
            "item": item,
            "celulas": [_celula(coluna, item) for coluna in spec.colunas],
            "bloqueio": bloqueio,
        })
    total_colunas = len(spec.colunas) + (1 if lote and pode_interagir else 0) + (1 if spec.tem_acoes else 0)
    # Os partials de coluna/ações enxergam o contexto da página (ex.: listas para modais).
    contexto = context.flatten()
    contexto.update({
        "spec": spec,
        "linhas": linhas,
        "lote": lote if pode_interagir else "",
        "pode_interagir": pode_interagir,
        "total_colunas": total_colunas,
    })
    return contexto


@register.inclusion_tag("ui/lista/_filtros_rapidos.html", takes_context=True)
def filtros_rapidos(context, spec: ListaSpec, filtro_ativo=""):
    return {"spec": spec, "filtro_ativo": filtro_ativo or "", "request": context.get("request")}


@register.simple_tag
def status_badge(obj, padrao="—"):
    rotulo = rotulo_do_status(obj)
    if not rotulo:
        return format_html('<span class="badge bg-light text-secondary border">{}</span>', padrao)
    classe = CLASSES_BADGE[cor_do_status(rotulo)]
    return format_html('<span class="badge {}" data-status="{}">{}</span>', classe, rotulo, rotulo)


@register.inclusion_tag("ui/lista/_botao_lote.html", takes_context=True)
def botao_lote(context, grupo, url, rotulo, nome="selecionados", icone="bi-play-fill", classe="btn-primary",
               confirmar=""):
    return {
        "grupo": grupo,
        "url": url,
        "rotulo": rotulo,
        "nome": nome,
        "icone": icone,
        "classe": classe,
        "confirmar": confirmar,
        "csrf_token": context.get("csrf_token"),
    }
