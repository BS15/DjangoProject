"""Introspecção do roteamento: lista rotas, nomes referenciados e permissões declaradas."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.urls import URLPattern, URLResolver, get_resolver

RAIZ = Path(settings.BASE_DIR)
PASTAS_FONTE = ("apps", "commons", "DjangoProject")
PREFIXOS_IGNORADOS = ("admin/", "__debug__/", "accounts/")


@dataclass(frozen=True)
class Rota:
    nome: str
    padrao: str
    callback: object

    @property
    def parametros(self) -> list[tuple[str, str]]:
        return re.findall(r"<(?:(\w+):)?(\w+)>", self.padrao)

    def url_exemplo(self, valores: dict | None = None) -> str:
        valores = valores or {}

        def subst(m):
            conv, nome = m.group(1) or "str", m.group(2)
            if nome in valores:
                return str(valores[nome])
            return "999999" if conv == "int" else "diaria"

        return "/" + re.sub(r"<(?:(\w+):)?(\w+)>", subst, self.padrao)

    @property
    def eh_action(self) -> bool:
        """Convenção Manager-Worker: rotas *_action/api_* são POST-only (docs/arquitetura/manager_worker.md)."""
        return self.nome.split(":")[-1].endswith("_action")


def _walk(patterns, prefixo="", ns=None):
    for p in patterns:
        if isinstance(p, URLResolver):
            n = p.namespace
            novo_ns = f"{ns}:{n}" if ns and n else (n or ns)
            yield from _walk(p.url_patterns, prefixo + str(p.pattern), novo_ns)
        elif isinstance(p, URLPattern) and p.name:
            nome = f"{ns}:{p.name}" if ns else p.name
            yield Rota(nome, prefixo + str(p.pattern), p.callback)


def todas_rotas(incluir_ignoradas=False) -> list[Rota]:
    rotas = list(_walk(get_resolver().url_patterns))
    if incluir_ignoradas:
        return rotas
    return [r for r in rotas if not r.padrao.startswith(PREFIXOS_IGNORADOS)]


def nomes_rotas() -> set[str]:
    return {r.nome for r in todas_rotas(incluir_ignoradas=True)}


def _arquivos_fonte(sufixo: str):
    for pasta in PASTAS_FONTE:
        for arq in (RAIZ / pasta).rglob(f"*{sufixo}"):
            if "tests" in arq.parts or "migrations" in arq.parts:
                continue
            yield arq


_RE_TEMPLATE_URL = re.compile(r"""\{%\s*url\s+['"]([^'"]+)['"]""")
_RE_PY_URL = re.compile(
    # Também nomes guardados para reverse() posterior: ``"gerenciar_url": "app:nome"``, ``detail_view="..."``.
    r"""(?:\bredirect|\breverse|\breverse_lazy|redirect_to\s*=|\b\w+_url['"]?\s*[:=]|\b\w+_view['"]?\s*[:=])"""
    r"""\(?\s*['"]([A-Za-z_][\w:]*)['"]"""
)


_RE_LINK_URL = re.compile(r"""<a\b[^>]*\bhref\s*=\s*["']\{%\s*url\s+['"]([^'"]+)['"]""", re.IGNORECASE)


def links_de_template() -> dict[str, set[str]]:
    """Mapeia nome de URL -> templates que o usam como ``<a href>`` (navegação por GET)."""
    links: dict[str, set[str]] = {}
    for arq in _arquivos_fonte(".html"):
        for nome in _RE_LINK_URL.findall(arq.read_text(errors="ignore")):
            links.setdefault(nome, set()).add(str(arq.relative_to(RAIZ)))
    return links


def referencias_de_url() -> dict[str, set[str]]:
    """Mapeia nome de URL -> arquivos que o referenciam (templates e código Python)."""
    refs: dict[str, set[str]] = {}
    for arq in _arquivos_fonte(".html"):
        for nome in _RE_TEMPLATE_URL.findall(arq.read_text(errors="ignore")):
            refs.setdefault(nome, set()).add(str(arq.relative_to(RAIZ)))
    for arq in _arquivos_fonte(".py"):
        texto = arq.read_text(errors="ignore")
        for nome in _RE_PY_URL.findall(texto):
            if nome.startswith(("http", "/")) or "." in nome:
                continue
            refs.setdefault(nome, set()).add(str(arq.relative_to(RAIZ)))
    return refs


def permissoes_declaradas(view) -> set[str]:
    """Permissões exigidas via ``@permission_required`` (inspeciona closures dos wrappers)."""
    encontradas: set[str] = set()
    vistos = set()

    def visitar(obj):
        if obj is None or id(obj) in vistos:
            return
        vistos.add(id(obj))
        if isinstance(obj, str) and re.fullmatch(r"[a-z_]+\.[a-z_]+", obj):
            encontradas.add(obj)
            return
        if isinstance(obj, (list, tuple, set, frozenset)):
            for x in obj:
                visitar(x)
            return
        if callable(obj):
            for cell in getattr(obj, "__closure__", None) or ():
                try:
                    visitar(cell.cell_contents)
                except ValueError:
                    pass
            visitar(getattr(obj, "__wrapped__", None))

    visitar(view)
    return encontradas


def _nomes_callback(cb):
    nomes = set()
    while cb is not None:
        nomes.add(getattr(cb, "__name__", ""))
        cb = getattr(cb, "__wrapped__", None)
    return nomes


def rota_por_view(nome_funcao: str) -> Rota | None:
    """Rota cujo callback é a função citada na documentação (ex.: 'alternar_ateste_nota_action')."""
    for rota in todas_rotas(incluir_ignoradas=True):
        if nome_funcao in _nomes_callback(rota.callback):
            return rota
    return None
