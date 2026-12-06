"""Resolução de caminhos pontilhados usados nos parâmetros das guardas (``"credor.nome"``)."""

from __future__ import annotations

from django.db.models import Manager


def valor(obj, caminho: str):
    """Valor de ``caminho`` a partir de ``obj``; ``None`` se algum elo for nulo."""
    atual = obj
    for parte in caminho.split("."):
        if atual is None:
            return None
        atual = getattr(atual, parte)
    return atual


def itens(obj, relacao: str) -> list:
    """Itens de uma relação (manager reverso, M2M ou lista) como lista."""
    alvo = valor(obj, relacao)
    if alvo is None:
        return []
    if isinstance(alvo, Manager):
        return list(alvo.all())
    return list(alvo)


def rotulo_item(item) -> str:
    return str(item) if str(item) else f"(id {getattr(item, 'pk', '?')})"
