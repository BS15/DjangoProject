"""Panels (GET) do editor de documentos de reembolso, jeton e auxílio."""

from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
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


@require_GET
@login_required
def diaria_documentos_view(request, pk):
    """Documentos da solicitação da diária: quem vê a diária vê; o dono edita em rascunho."""
    from ..diarias.access import _pode_editar_solicitacao, _pode_ver_diaria

    verba, cfg, meta = resolver_verba("diaria", pk)
    if not _pode_ver_diaria(request.user, verba):
        raise PermissionDenied
    contexto = montar_contexto("diaria", verba, cfg, meta, novo_formset("diaria", verba))
    contexto["pode_interagir"] = contexto["pode_interagir"] and _pode_editar_solicitacao(request.user, verba)
    return render(request, TEMPLATE, contexto)


reembolso_documentos_view = _panel_do_tipo("reembolso")
jeton_documentos_view = _panel_do_tipo("jeton")
auxilio_documentos_view = _panel_do_tipo("auxilio")

__all__ = ["auxilio_documentos_view", "diaria_documentos_view", "jeton_documentos_view", "reembolso_documentos_view"]
