"""Metadados para reproduzir e comparar rodadas: versões do código, do acervo e das personas, e o comando.

Sem isso, uma rodada antiga não diz com que GeCap, que acervo e que personas rodou, e a melhora entre rodadas
não pode ser atribuída a uma mudança específica.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import platform
import subprocess
import sys
from pathlib import Path

RAIZ_DO_REPOSITORIO = Path(__file__).resolve().parent.parent


def _git(*args: str) -> str:
    try:
        saida = subprocess.run(["git", *args], cwd=RAIZ_DO_REPOSITORIO, capture_output=True, text=True, timeout=10,
                               check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return saida.stdout.strip() if saida.returncode == 0 else ""


def hash_de_pasta(raiz: Path, padroes: tuple[str, ...] = ("**/*",)) -> str:
    """sha256 (12 primeiros dígitos) do conteúdo e do caminho relativo de cada arquivo."""
    h = hashlib.sha256()
    arquivos = sorted({p for padrao in padroes for p in raiz.glob(padrao) if p.is_file()})
    for p in arquivos:
        h.update(str(p.relative_to(raiz)).encode("utf-8"))
        h.update(p.read_bytes())
    return h.hexdigest()[:12]


def metadados(acervo_raiz: Path, ia=None, argv: list[str] | None = None) -> dict:
    import django

    alterados = _git("status", "--porcelain")
    acervo_raiz = Path(acervo_raiz)
    return {
        "gerado_em": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "commit": _git("rev-parse", "HEAD")[:12],
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "arquivos_alterados_fora_do_commit": len(alterados.splitlines()) if alterados else 0,
        "acervo": hash_de_pasta(acervo_raiz),
        "personas_e_manual": hash_de_pasta(acervo_raiz, ("personas/*.md", "manual_do_setor.md")),
        "gabarito_e_defeitos": hash_de_pasta(acervo_raiz, ("gabarito/*.yaml", "defeitos.yaml")),
        "comando": " ".join(argv if argv is not None else sys.argv),
        "python": platform.python_version(),
        "django": django.get_version(),
        "modelos": dict(ia.modelos) if ia else {},
        "esforcos": dict(ia.esforcos) if ia else {},
        "limite_usd": ia.limite_usd if ia else None,
    }


def linha_md(meta: dict) -> str:
    sujo = f" + {meta['arquivos_alterados_fora_do_commit']} arquivo(s) fora do commit" \
        if meta.get("arquivos_alterados_fora_do_commit") else ""
    return (f"- **Versões:** código `{meta.get('commit') or '?'}` ({meta.get('branch') or '?'}{sujo}); acervo "
            f"`{meta['acervo']}`; personas e manual `{meta['personas_e_manual']}`; gabarito `{meta['gabarito_e_defeitos']}`")
