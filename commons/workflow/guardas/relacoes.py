"""Guardas sobre relações do objeto (notas fiscais, comprovantes, documentos...)."""

from decimal import Decimal

from ..registro import guarda
from ..resolucao import itens, rotulo_item, valor


def _lista(nomes, limite=5):
    nomes = list(nomes)
    sufixo = f" e mais {len(nomes) - limite}" if len(nomes) > limite else ""
    return ", ".join(nomes[:limite]) + sufixo


@guarda("exige_relacao")
def exige_relacao(obj, *, relacao: str, minimo: int = 1, mensagem: str = ""):
    """A relação precisa ter ao menos ``minimo`` itens."""
    if len(itens(obj, relacao)) < minimo:
        return [mensagem or f"É necessário ao menos {minimo} item(ns) em '{relacao}'."]
    return []


@guarda("todos_verdadeiros")
def todos_verdadeiros(obj, *, relacao: str, campo: str, mensagem: str = ""):
    """Todos os itens da relação precisam ter ``campo`` verdadeiro."""
    pendentes = [rotulo_item(i) for i in itens(obj, relacao) if not valor(i, campo)]
    if pendentes:
        return [(mensagem or f"Itens de '{relacao}' sem '{campo}'") + f": {_lista(pendentes)}."]
    return []


@guarda("valores_positivos")
def valores_positivos(obj, *, relacao: str, campos: list, mensagem: str = ""):
    """Em todos os itens da relação, os ``campos`` precisam ser maiores que zero."""
    invalidos = [
        rotulo_item(i) for i in itens(obj, relacao)
        if any(valor(i, c) is None or Decimal(str(valor(i, c))) <= 0 for c in campos)
    ]
    if invalidos:
        return [(mensagem or f"Itens de '{relacao}' com valor inválido (<= 0)") + f": {_lista(invalidos)}."]
    return []


@guarda("soma_confere")
def soma_confere(obj, *, relacao: str, campo: str, alvo: str, tolerancia: str = "0.01", mensagem: str = ""):
    """A soma de ``campo`` nos itens da relação precisa bater com o campo ``alvo`` do objeto."""
    soma = sum((Decimal(str(valor(i, campo))) for i in itens(obj, relacao) if valor(i, campo) is not None),
               Decimal(0))
    esperado = Decimal(str(valor(obj, alvo) or 0))
    diferenca = abs(soma - esperado)
    if diferenca > Decimal(tolerancia):
        return [mensagem or f"Soma de '{relacao}.{campo}' ({soma}) difere de '{alvo}' ({esperado}); diferença {diferenca}."]
    return []
