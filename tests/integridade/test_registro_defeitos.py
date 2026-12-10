"""Registro de defeitos conhecidos sem entradas órfãs (docs/qualidade/estrategia_testes.md).

O plugin ``known_bugs`` já recusa marcador com ID fora do registro. Este teste cobre o sentido
inverso: toda entrada de ``tests/known_bugs.py`` precisa ser citada por algum teste; defeito
corrigido sai do registro junto com o marcador.
"""

from pathlib import Path

import pytest

from tests.known_bugs import BUGS

pytestmark = pytest.mark.integridade

RAIZ = Path(__file__).resolve().parents[2]
PASTAS_DE_TESTE = ("tests", "apps", "commons")


def _fontes_de_teste() -> str:
    textos = []
    for pasta in PASTAS_DE_TESTE:
        for arquivo in (RAIZ / pasta).rglob("*.py"):
            if arquivo.name == "known_bugs.py" or "/migrations/" in arquivo.as_posix():
                continue
            if "tests" in arquivo.parts or arquivo.name.startswith("test_"):
                textos.append(arquivo.read_text(encoding="utf-8"))
    return "\n".join(textos)


def test_toda_entrada_do_registro_e_citada_por_um_teste():
    fontes = _fontes_de_teste()
    orfas = sorted(bug_id for bug_id in BUGS if f'"{bug_id}"' not in fontes and f"'{bug_id}'" not in fontes)
    assert not orfas, (
        f"Entradas sem teste em tests/known_bugs.py: {', '.join(orfas)}. "
        "Defeito corrigido: remova a entrada e regenere docs/qualidade/bugs_conhecidos.md."
    )
