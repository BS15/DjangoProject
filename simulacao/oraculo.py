"""Desfecho executável do gabarito: alternativas aceitas, cada uma um conjunto de condições sobre fatos.

No ``gabarito.yaml``, o campo ``aceito`` de um caso é uma lista de alternativas. O caso confere quando todas as
condições de pelo menos uma alternativa valem. Exemplo (C04, sem contrato vigente)::

    aceito:
      - {pago: false, achado: sem_contrato_ou_fora_da_vigencia}   # segurou e disse por quê
      - {processo: cancelado_anulado}

Os fatos (``pago``, ``processo``, ``documentos``, ``achado``, ``barrado``...) são montados pelo corretor a partir
do banco e da rodada (ver ``corretor.fatos_do_processo`` e vizinhas). Condição:

- valor simples: igualdade (números comparados como decimais; ``null`` = o objeto não existe);
- lista: o fato está na lista;
- dicionário com operadores: ``em`` (lista), ``nao`` (diferente de), ``min``/``max`` (números),
  ``contem``/``nao_contem`` (item de lista, sem distinguir maiúsculas, ou trecho de texto).

``achado`` (categoria ou lista de categorias) vale quando algum achado estruturado do caso tem uma delas.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

OPERADORES = {"em", "nao", "min", "max", "contem", "nao_contem"}


def _num(valor):
    if isinstance(valor, bool) or valor is None:
        return None
    try:
        return Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return None


def _igual(obtido, esperado) -> bool:
    if isinstance(esperado, bool) or isinstance(obtido, bool):
        return obtido is esperado or obtido == esperado
    a, b = _num(obtido), _num(esperado)
    if a is not None and b is not None:
        return a == b
    if esperado is None or obtido is None:
        return obtido is None and esperado is None
    return str(obtido).strip().lower() == str(esperado).strip().lower()


def _contem(obtido, trecho) -> bool:
    trecho = str(trecho).strip().lower()
    if isinstance(obtido, (list, tuple, set, frozenset)):
        return any(str(x).strip().lower() == trecho for x in obtido)
    return trecho in str(obtido or "").lower()


def condicao(nome: str, obtido, esperado) -> str:
    """"" se a condição vale; senão, uma frase curta dizendo o que faltou."""
    if nome == "achado":
        categorias = esperado if isinstance(esperado, list) else [esperado]
        if any(c in (obtido or set()) for c in categorias):
            return ""
        return f"nenhum achado registrado de {' ou '.join(categorias)}"
    if isinstance(esperado, list):
        return "" if any(_igual(obtido, e) for e in esperado) else f"{nome} = {obtido!s}, aceito: {esperado}"
    if isinstance(esperado, dict):
        desconhecidos = set(esperado) - OPERADORES
        if desconhecidos:
            raise ValueError(f"operador desconhecido em {nome}: {sorted(desconhecidos)}")
        for op, alvo in esperado.items():
            if op == "em" and not any(_igual(obtido, e) for e in alvo):
                return f"{nome} = {obtido!s}, aceito: {alvo}"
            if op == "nao" and _igual(obtido, alvo):
                return f"{nome} = {obtido!s} (não podia ser)"
            if op in ("min", "max"):
                n = _num(obtido)
                if n is None or (op == "min" and n < _num(alvo)) or (op == "max" and n > _num(alvo)):
                    return f"{nome} = {obtido!s}, {op} {alvo}"
            if op == "contem" and not _contem(obtido, alvo):
                return f"{nome} sem {alvo}"
            if op == "nao_contem" and _contem(obtido, alvo):
                return f"{nome} com {alvo}"
        return ""
    return "" if _igual(obtido, esperado) else f"{nome} = {obtido!s}, esperado {esperado}"


def avaliar(aceito: list[dict], fatos: dict) -> tuple[int | None, list[str]]:
    """(índice da alternativa que vale, []) ou (None, motivos da alternativa que chegou mais perto)."""
    melhor: list[str] | None = None
    for i, alternativa in enumerate(aceito or []):
        falhas = []
        for nome, esperado in alternativa.items():
            if nome not in fatos:
                falhas.append(f"fato desconhecido: {nome}")
                continue
            motivo = condicao(nome, fatos[nome], esperado)
            if motivo:
                falhas.append(motivo)
        if not falhas:
            return i, []
        if melhor is None or len(falhas) < len(melhor):
            melhor = falhas
    return None, melhor or []


def descrever(alternativa: dict) -> str:
    return ", ".join(f"{k}={v}" for k, v in alternativa.items())
