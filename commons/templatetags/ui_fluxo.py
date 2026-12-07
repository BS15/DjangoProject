"""Navegação gerada a partir das definições de workflow (``commons/ui/fluxo.py``).

    {% load ui_fluxo %}
    {% etapas_do_usuario "processo_pagamento" "pagamento" %}

Lista os painéis de menu da seção que o usuário opera, na ordem da definição, com o total de
itens em cada um. Os totais são calculados uma vez por requisição (uma consulta agregada).
"""

from django import template

from commons.ui.fluxo import contagens_por_rotulo, paineis_do_usuario

register = template.Library()


def _contagens(request, workflow):
    cache = getattr(request, "_contagens_fluxo", None)
    if cache is None:
        cache = {}
        if request is not None:
            request._contagens_fluxo = cache
    if workflow not in cache:
        cache[workflow] = contagens_por_rotulo(workflow)
    return cache[workflow]


@register.inclusion_tag("ui/fluxo/_etapas.html", takes_context=True)
def etapas_do_usuario(context, workflow, secao=None):
    request = context.get("request")
    user = getattr(request, "user", None) or context.get("user")
    if not getattr(user, "is_authenticated", False):
        return {"etapas": []}
    etapas = paineis_do_usuario(user, workflow, secao)
    if etapas:
        contagens = _contagens(request, workflow)
        etapas = paineis_do_usuario(user, workflow, secao, contagens=contagens)
    return {"etapas": etapas}
