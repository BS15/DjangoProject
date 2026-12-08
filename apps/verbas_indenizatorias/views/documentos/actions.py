"""Actions (POST) do editor de documentos de diária, reembolso, jeton e auxílio."""

import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from commons.shared.document_services import reordenar_documentos

from .helpers import (
    TEMPLATE,
    montar_contexto,
    novo_formset,
    permissao_do_tipo,
    resolver_verba,
    verba_aceita_documentos,
)

logger = logging.getLogger(__name__)


def _gravar(request, tipo_verba, verba, cfg, meta):
    if not verba_aceita_documentos(verba):
        messages.error(request, "Os documentos só podem ser alterados enquanto a verba está em rascunho.")
        return redirect(meta["detalhe_url"], pk=verba.id)

    formset = novo_formset(tipo_verba, verba, request.POST, request.FILES)
    if not formset.is_valid():
        messages.error(request, "Verifique os erros nos documentos.")
        return render(request, TEMPLATE, montar_contexto(tipo_verba, verba, cfg, meta, formset), status=400)

    with transaction.atomic():
        formset.save()
        reordenar_documentos(verba.documentos)
    logger.info("mutation=documentos_verba tipo=%s verba_id=%s user_id=%s", tipo_verba, verba.id, request.user.pk)
    messages.success(request, f"Documentos da verba ({meta['rotulo']} #{verba.id}) atualizados.")
    return redirect(meta["detalhe_url"], pk=verba.id)


def _action_do_tipo(tipo_verba):
    """Grava inclusões, exclusões, tipos e ordem dos documentos da verba (só em rascunho)."""

    @require_POST
    @permission_required(permissao_do_tipo(tipo_verba), raise_exception=True)
    def action(request, pk):
        verba, cfg, meta = resolver_verba(tipo_verba, pk)
        return _gravar(request, tipo_verba, verba, cfg, meta)

    action.__name__ = f"{tipo_verba}_documentos_action"
    return action


@require_POST
@login_required
def diaria_documentos_action(request, pk):
    """Documentos da solicitação: o dono (quem cadastrou, beneficiário, proponente) em rascunho, ou o backoffice."""
    from ..diarias.access import _pode_editar_solicitacao

    verba, cfg, meta = resolver_verba("diaria", pk)
    if not _pode_editar_solicitacao(request.user, verba):
        raise PermissionDenied
    return _gravar(request, "diaria", verba, cfg, meta)


reembolso_documentos_action = _action_do_tipo("reembolso")
jeton_documentos_action = _action_do_tipo("jeton")
auxilio_documentos_action = _action_do_tipo("auxilio")

__all__ = ["auxilio_documentos_action", "diaria_documentos_action", "jeton_documentos_action", "reembolso_documentos_action"]
