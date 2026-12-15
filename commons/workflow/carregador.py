"""Repositório de definições carregadas a partir dos arquivos configurados em settings.

Settings (todos opcionais):

* ``WORKFLOW_DEFINICOES_DIRS``: diretórios com as definições base (``*.yaml``).
  Padrão: ``[BASE_DIR / "workflows"]``.
* ``WORKFLOW_OVERLAY_DIR``: diretório da instalação com ``*.override.yaml`` e ``papeis.yaml``.
  Padrão: ``None`` (sem overlay; vale a definição base).

Várias versões do mesmo workflow podem coexistir (arquivos distintos com ``versao`` diferente):
objetos em andamento são resolvidos pela versão gravada neles (ADR-0003). A versão *vigente*,
usada para objetos novos, é a de maior número da base, com o overlay da instalação aplicado.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings

from .definicao import Definicao, aplicar_overlay, aplicar_papeis, construir, ler_yaml
from .excecoes import DefinicaoInvalida, WorkflowNaoEncontrado


def _chave_versao(versao: str) -> tuple:
    base = versao.split("+", 1)[0]
    return (int(base) if base.isdigit() else 0, versao)


@dataclass
class Repositorio:
    """Conjunto de definições válidas, indexadas por nome e versão."""

    definicoes: dict[str, dict[str, Definicao]] = field(default_factory=dict)
    vigentes: dict[str, str] = field(default_factory=dict)

    def adicionar(self, definicao: Definicao, *, vigente: bool = False) -> None:
        self.definicoes.setdefault(definicao.nome, {})[definicao.versao] = definicao
        if vigente or definicao.nome not in self.vigentes:
            self.vigentes[definicao.nome] = definicao.versao

    def apelidar(self, nome: str, versao: str, definicao: Definicao) -> None:
        """Faz ``versao`` resolver para ``definicao`` sem mudar a vigente."""
        self.definicoes.setdefault(nome, {})[versao] = definicao

    def versoes(self, nome: str) -> list[Definicao]:
        """Definições distintas carregadas de ``nome`` (apelidos contam uma vez)."""
        vistos, lista = set(), []
        for d in self.definicoes.get(nome, {}).values():
            if id(d) not in vistos:
                vistos.add(id(d))
                lista.append(d)
        return lista

    def obter(self, nome: str, versao: str | None = None) -> Definicao:
        versoes = self.definicoes.get(nome)
        if not versoes:
            raise WorkflowNaoEncontrado(f"Workflow '{nome}' não carregado.")
        versao = versao or self.vigentes[nome]
        if versao not in versoes and "+" in versao and versao.split("+", 1)[0] in versoes:
            # Registro gravado com outra versão do overlay da mesma base: usa a base com o
            # overlay atual da instalação.
            versao = versao.split("+", 1)[0]
        if versao not in versoes:
            raise WorkflowNaoEncontrado(
                f"Workflow '{nome}' não tem a versão '{versao}' (carregadas: {', '.join(sorted(versoes))})."
            )
        return versoes[versao]


def _dirs_definicoes() -> list[Path]:
    padrao = [Path(settings.BASE_DIR) / "workflows"]
    return [Path(d) for d in getattr(settings, "WORKFLOW_DEFINICOES_DIRS", padrao)]


def _dir_overlay() -> Path | None:
    valor = getattr(settings, "WORKFLOW_OVERLAY_DIR", None)
    if not valor:
        return None
    caminho = Path(valor)
    # Relativo = a partir da raiz do projeto (ex.: workflows/instalacoes/creci_sc).
    return caminho if caminho.is_absolute() else Path(settings.BASE_DIR) / caminho


def carregar(dirs: list[Path] | None = None, dir_overlay: Path | None = None, *,
             sem_overlay: bool = False) -> tuple[Repositorio, list[DefinicaoInvalida]]:
    """Lê, mescla e valida tudo. Retorna o repositório e a lista de falhas (não levanta).

    ``sem_overlay=True`` ignora o overlay da instalação (definições base puras, para documentação).
    """
    dirs = _dirs_definicoes() if dirs is None else dirs
    if sem_overlay:
        dir_overlay = None
    elif dir_overlay is None:
        dir_overlay = _dir_overlay()
    repo, falhas = Repositorio(), []

    brutos: dict[str, dict[str, tuple[dict, str]]] = {}
    for d in dirs:
        if not d.exists():
            continue
        for caminho in sorted(d.glob("*.yaml")):
            if caminho.name.endswith(".override.yaml"):
                continue
            try:
                dados = ler_yaml(caminho)
            except DefinicaoInvalida as exc:
                falhas.append(exc)
                continue
            nome, versao = dados.get("workflow"), str(dados.get("versao", ""))
            if not nome:
                falhas.append(DefinicaoInvalida(str(caminho), ["campo 'workflow' ausente"]))
                continue
            brutos.setdefault(nome, {})[versao] = (dados, str(caminho))

    overlays: dict[str, tuple[dict, str]] = {}
    papeis_instalacao: dict = {}
    if dir_overlay and dir_overlay.exists():
        arquivo_papeis = dir_overlay / "papeis.yaml"
        if arquivo_papeis.exists():
            papeis_instalacao = ler_yaml(arquivo_papeis)
        for caminho in sorted(dir_overlay.glob("*.override.yaml")):
            dados = ler_yaml(caminho)
            base = str(dados.get("base", ""))
            if "@" not in base:
                falhas.append(DefinicaoInvalida(str(caminho), ["campo 'base' deve ser '<workflow>@<versao>'"]))
                continue
            overlays[base] = (dados, str(caminho))

    for nome, versoes in brutos.items():
        for versao, (dados, origem) in sorted(versoes.items(), key=lambda kv: _chave_versao(kv[0])):
            try:
                mesclado = aplicar_papeis(dados, papeis_instalacao)
                chave = f"{nome}@{versao}"
                com_overlay = chave in overlays
                if com_overlay:
                    dados_overlay, origem_overlay = overlays.pop(chave)
                    mesclado = aplicar_overlay(mesclado, dados_overlay, origem=origem_overlay)
                    origem = f"{origem} + {origem_overlay}"
                definicao = construir(mesclado, origem=origem)
                repo.adicionar(definicao, vigente=True)
                if com_overlay and definicao.versao != versao:
                    # Registros gravados com a versão base (antes do overlay existir, ou de uma
                    # versão anterior do overlay) seguem a base COM o overlay da instalação.
                    repo.apelidar(nome, versao, definicao)
            except DefinicaoInvalida as exc:
                falhas.append(exc)

    for chave, (_, origem) in overlays.items():
        falhas.append(DefinicaoInvalida(origem, [f"overlay aponta para '{chave}', que não existe"]))
    return repo, falhas


_lock = threading.Lock()
_repositorio: Repositorio | None = None


def repositorio() -> Repositorio:
    """Repositório da instalação (carregado uma vez; falhas levantam na primeira falha)."""
    global _repositorio
    if _repositorio is None:
        with _lock:
            if _repositorio is None:
                repo, falhas = carregar()
                if falhas:
                    raise falhas[0]
                _repositorio = repo
    return _repositorio


def definir_repositorio(repo: Repositorio | None) -> None:
    """Substitui o repositório (testes) ou força recarga (``None``)."""
    global _repositorio
    _repositorio = repo
