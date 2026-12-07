"""Panels (GET) do editor de documentos de reembolso, jeton e auxílio."""

from django.contrib.auth.decorators import permission_required
from django.shortcuts import render
from django.views.decorators.http import require_GET

from .helpers import (
    TEMPLATE,
    montar_contexto,
    novo_formset,
    permissao_do_tipo,
    resolver_verba,
)


def _panel_do_tipo(tipo_verba):
    """Editor de documentos da verba (somente leitura fora do rascunho)."""

    @require_GET
    @permission_required(permissao_do_tipo(tipo_verba), raise_exception=True)
    def panel(request, pk):
        verba, cfg, meta = resolver_verba(tipo_verba, pk)
        formset = novo_formset(tipo_verba, verba)
        return render(request, TEMPLATE, montar_contexto(tipo_verba, verba, cfg, meta, formset))

    panel.__name__ = f"{tipo_verba}_documentos_view"
    return panel


reembolso_documentos_view = _panel_do_tipo("reembolso")
jeton_documentos_view = _panel_do_tipo("jeton")
auxilio_documentos_view = _panel_do_tipo("auxilio")

__all__ = ["auxilio_documentos_view", "jeton_documentos_view", "reembolso_documentos_view"]
