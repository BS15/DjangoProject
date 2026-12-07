"""Guardas e condições sobre campos do próprio objeto."""

from decimal import Decimal

from .. import resolucao
from ..registro import condicao, guarda


@guarda("campo_preenchido")
def campo_preenchido(obj, *, campo: str, mensagem: str = ""):
    """O campo precisa ter valor."""
    if resolucao.valor(obj, campo) in (None, "", []):
        return [mensagem or f"Preencha '{campo}'."]
    return []


@guarda("valor_positivo")
def valor_positivo(obj, *, campo: str, mensagem: str = ""):
    """O campo numérico precisa ser maior que zero."""
    v = resolucao.valor(obj, campo)
    if v in (None, "") or Decimal(str(v)) <= 0:
        return [mensagem or f"'{campo}' precisa ser maior que zero."]
    return []


@condicao("campo_igual")
def campo_igual(obj, *, campo: str, valor):
    """Verdadeiro se o campo for igual a ``valor``."""
    return resolucao.valor(obj, campo) == valor


@condicao("campo_maior_que")
def campo_maior_que(obj, *, campo: str, limite):
    """Verdadeiro se o campo numérico for maior que ``limite``."""
    v = resolucao.valor(obj, campo)
    return v is not None and Decimal(str(v)) > Decimal(str(limite))


@condicao("campo_contem")
def campo_contem(obj, *, campo: str, texto: str):
    """Verdadeiro se o texto do campo contiver ``texto`` (sem diferenciar maiúsculas)."""
    v = resolucao.valor(obj, campo)
    return v is not None and texto.upper() in str(v).upper()


@condicao("campo_menor_ou_igual")
def campo_menor_ou_igual(obj, *, campo: str, limite):
    """Complemento de ``campo_maior_que`` (campo vazio conta como zero): permite desvio exclusivo."""
    v = resolucao.valor(obj, campo)
    return Decimal(str(v if v is not None else 0)) <= Decimal(str(limite))


@condicao("campo_diferente")
def campo_diferente(obj, *, campo: str, valor):
    """Complemento de ``campo_igual``."""
    return resolucao.valor(obj, campo) != valor


@condicao("campo_nao_contem")
def campo_nao_contem(obj, *, campo: str, texto: str):
    """Complemento de ``campo_contem``."""
    v = resolucao.valor(obj, campo)
    return v is None or texto.upper() not in str(v).upper()
