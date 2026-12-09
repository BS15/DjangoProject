"""Leitura tolerante dos artefatos de uma rodada.

Linha ou arquivo inválido vira aviso, nunca exceção: uma rodada antiga ou parcial deve abrir com o que tiver.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

ARQUIVOS = ("trace.jsonl", "resumo.json", "agentes.jsonl", "cena.json")


@dataclass
class Artefatos:
    nome: str
    trace: list[dict] | None = None
    resumo: dict | None = None
    agentes: list[dict] | None = None
    cena: dict | None = None
    avisos: list[str] = field(default_factory=list)


def _jsonl(texto: str, arquivo: str, avisos: list[str]) -> list[dict]:
    linhas = []
    for numero, linha in enumerate(texto.splitlines(), start=1):
        if not linha.strip():
            continue
        try:
            valor = json.loads(linha)
        except json.JSONDecodeError as exc:
            avisos.append(f"{arquivo}, linha {numero}: JSON inválido ({exc.msg})")
            continue
        if isinstance(valor, dict):
            linhas.append(valor)
        else:
            avisos.append(f"{arquivo}, linha {numero}: esperado um objeto")
    return linhas


def _json(texto: str, arquivo: str, avisos: list[str]) -> dict | None:
    try:
        valor = json.loads(texto)
    except json.JSONDecodeError as exc:
        avisos.append(f"{arquivo}: JSON inválido ({exc.msg})")
        return None
    if not isinstance(valor, dict):
        avisos.append(f"{arquivo}: esperado um objeto")
        return None
    return valor


def de_textos(nome: str, textos: dict[str, str | bytes]) -> Artefatos:
    """Artefatos a partir do conteúdo dos arquivos (upload manual). Chaves = nomes de ``ARQUIVOS``."""
    artefatos = Artefatos(nome=nome)
    for arquivo in ARQUIVOS:
        conteudo = textos.get(arquivo)
        if conteudo is None:
            continue
        if isinstance(conteudo, bytes):
            conteudo = conteudo.decode("utf-8", errors="replace")
        if arquivo.endswith(".jsonl"):
            valor = _jsonl(conteudo, arquivo, artefatos.avisos)
        else:
            valor = _json(conteudo, arquivo, artefatos.avisos)
        setattr(artefatos, arquivo.split(".")[0], valor)
    return artefatos


def de_pasta(pasta: Path | str) -> Artefatos:
    """Artefatos de uma pasta de rodada (``simulacao/saidas/<data-hora>/``). Só os nomes de ``ARQUIVOS``."""
    pasta = Path(pasta)
    textos = {a: (pasta / a).read_text(encoding="utf-8", errors="replace")
              for a in ARQUIVOS if (pasta / a).is_file()}
    return de_textos(pasta.name, textos)
