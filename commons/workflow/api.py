"""API pública do motor."""

from __future__ import annotations

from .carregador import repositorio
from .engine import Workflow


def get_workflow(alvo, versao: str | None = None) -> Workflow:
    """Workflow de um objeto (resolvido pela versão gravada nele) ou de um nome.

    ``get_workflow(processo)`` · ``get_workflow(Processo)`` · ``get_workflow("processo_pagamento")``
    """
    if isinstance(alvo, str):
        nome = alvo
    else:
        nome = getattr(alvo, "WORKFLOW", "")
        if not nome:
            raise TypeError(f"{alvo!r} não declara WORKFLOW.")
        if versao is None and not isinstance(alvo, type):
            versao = getattr(alvo, "workflow_versao", None) or None
    return Workflow(repositorio().obter(nome, versao))
