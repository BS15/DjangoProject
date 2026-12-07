"""Componente de documentos somente leitura: ``{% documentos %}``.

Uma única forma de exibir anexos (``DocumentoBase`` e afins) em hubs, revisões e painéis.
O componente aplica a ordem canônica (``ordem``, depois ``id``), de modo que toda tela mostra
os documentos na mesma sequência, sem depender de como a view montou o queryset.

Uso::

    {% load ui_documentos %}
    {% documentos processo.documentos.all "processo" modo="revisao" url_edicao=url %}
    {% documentos documentos_page "processo" modo="hub" %}
    {% documentos comprovantes "verba_diaria_comprov" modo="lista" %}

Parâmetros:
    itens        QuerySet, lista ou ``Page`` de documentos com ``arquivo``, ``tipo`` e ``ordem``.
    chave        Tipo aceito por ``pagamentos:arquivo_seguro_detail`` (``processo``,
                 ``verba_diaria_doc``, ``verba_diaria_comprov``…).
    modo         ``revisao``: cartão com visualizador e lista lado a lado (para ``base_review``);
                 ``hub``: tabela compacta paginada, paginação por HTMX;
                 ``lista``: só a lista, para embutir num cartão já existente.
    titulo       Título do cartão (``revisao`` e ``hub``).
    url_edicao   URL do spoke de edição; exibe o botão de edição quando informada.
    rotulo_edicao Texto desse botão.
    prefixo      Identificador do visualizador (precisa ser único na página).
    vazio        Mensagem para lista vazia.
    param_pagina Nome do parâmetro GET da paginação (modo ``hub``).
"""

from django import template
from django.core.paginator import Page
from django.db.models import QuerySet

register = template.Library()

MODOS = ("revisao", "hub", "lista")


def ordenar_documentos(itens):
    """Aplica a ordem canônica de documentos: ``ordem`` e, em empate, ``id``."""
    if itens is None:
        return []
    if isinstance(itens, Page):
        # Página já recortada: a ordem vem do queryset paginado pela view.
        return list(itens.object_list)
    if isinstance(itens, QuerySet):
        return list(itens.order_by("ordem", "id"))
    return sorted(itens, key=lambda doc: (getattr(doc, "ordem", 0) or 0, doc.pk or 0))


def _querystring(request, param, valor):
    """Copia a querystring atual trocando apenas o parâmetro de paginação."""
    params = request.GET.copy() if request is not None else {}
    params[param] = valor
    return "?" + params.urlencode()


@register.inclusion_tag("ui/documentos/_documentos.html", takes_context=True)
def documentos(
    context,
    itens,
    chave,
    modo="revisao",
    titulo="Documentos",
    url_edicao="",
    rotulo_edicao="Adicionar/Editar",
    prefixo="docs",
    vazio="Nenhum documento anexado.",
    param_pagina="docs_page",
):
    if modo not in MODOS:
        raise template.TemplateSyntaxError(
            f"{{% documentos %}}: modo '{modo}' inválido; use um de {', '.join(MODOS)}."
        )

    request = context.get("request")
    pagina = itens if isinstance(itens, Page) else None
    paginacao = None
    if pagina is not None and pagina.paginator.num_pages > 1:
        paginacao = {
            "atual": pagina.number,
            "total": pagina.paginator.num_pages,
            "anterior": (
                _querystring(request, param_pagina, pagina.previous_page_number())
                if pagina.has_previous()
                else ""
            ),
            "proxima": (
                _querystring(request, param_pagina, pagina.next_page_number())
                if pagina.has_next()
                else ""
            ),
        }

    lista = ordenar_documentos(itens)
    total = pagina.paginator.count if pagina is not None else len(lista)

    return {
        "docs": lista,
        "total": total,
        "chave": chave,
        "modo": modo,
        "titulo": titulo,
        "url_edicao": url_edicao,
        "rotulo_edicao": rotulo_edicao,
        "prefixo": prefixo,
        "vazio": vazio,
        "paginacao": paginacao,
    }


@register.filter
def nome_arquivo(caminho):
    """Nome do arquivo sem as pastas de upload (``documentos/2026/x.pdf`` → ``x.pdf``)."""
    if not caminho:
        return ""
    return str(caminho).replace("\\", "/").rsplit("/", 1)[-1]
