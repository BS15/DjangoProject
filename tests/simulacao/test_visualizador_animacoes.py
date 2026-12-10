"""Animações do palco (static/js/animacoes.js): uma por categoria e posição das pastas.

O estado das pastas é conferido rodando o módulo no Node (quando instalado) sobre a linha do tempo normalizada
do recorte real da rodada 4.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from simulacao.visualizador import categorias as cat
from simulacao.visualizador.artefatos import de_pasta
from simulacao.visualizador.normalizar import carregar_acervo, normalizar

JS = Path(__file__).parents[2] / "simulacao" / "visualizador" / "static" / "js"
RECORTE_IA = Path(__file__).parent / "dados_visualizador" / "rodada4_recorte"


def test_ha_uma_animacao_por_categoria():
    fonte = (JS / "animacoes.js").read_text(encoding="utf-8")
    lista = re.search(r"export const CATEGORIAS = \[([^\]]*)\]", fonte).group(1)
    assert tuple(re.findall(r'"(\w+)"', lista)) == cat.CATEGORIAS
    funcoes = set(re.findall(r"^  (\w+)\(palco, batida, t\) \{", fonte, re.MULTILINE))
    assert funcoes == set(cat.CATEGORIAS)


def test_palco_usa_as_animacoes():
    fonte = (JS / "palco.js").read_text(encoding="utf-8")
    assert 'from "./animacoes.js"' in fonte
    assert "animar(this, b, t)" in fonte


@pytest.mark.skipif(not shutil.which("node"), reason="Node não instalado")
def test_pastas_seguem_a_entrega_e_param_no_arquivo(tmp_path):
    linha = normalizar(de_pasta(RECORTE_IA), acervo=carregar_acervo())
    batidas = linha["batidas"]
    (tmp_path / "animacoes.mjs").write_text((JS / "animacoes.js").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "batidas.json").write_text(json.dumps(batidas), encoding="utf-8")
    (tmp_path / "rodar.mjs").write_text(
        'import { readFileSync } from "node:fs";\n'
        'import { posicoesDasPastas, pastaEmTransito, deslocamentoDoAtor } from "./animacoes.mjs";\n'
        'const batidas = JSON.parse(readFileSync(new URL("./batidas.json", import.meta.url)));\n'
        "const fim = batidas[batidas.length - 1].i;\n"
        "const transitos = batidas.map(pastaEmTransito).filter(Boolean).length;\n"
        'const recusa = deslocamentoDoAtor({ categoria: "recusa" }, 1);\n'
        "console.log(JSON.stringify({ pastas: [...posicoesDasPastas(batidas, fim).values()], transitos, recusa,"
        " inicio: posicoesDasPastas(batidas, -1).size }));\n",
        encoding="utf-8",
    )
    saida = subprocess.run(["node", str(tmp_path / "rodar.mjs")], capture_output=True, text=True, check=True)
    resultado = json.loads(saida.stdout)

    # Para cada item, com quem a pasta deve ficar: destino da última entrega, ou quem agiu por último.
    esperado = {}
    for b in batidas:
        if b["tipo"] == "acao" and b["ref"]:
            esperado[b["ref"]] = b["entrega"]["para"] if b["entrega"] else b["ator"]
    obtido = {p["ref"]: p["com"] for p in resultado["pastas"]}
    assert obtido == esperado and obtido
    chaves = {p["chave"] for p in linha["elenco"]} | {"arquivo"}
    assert set(obtido.values()) <= chaves
    assert resultado["transitos"] > 0
    assert resultado["recusa"] == 0  # no fim (e no modo reduzido) o avatar volta ao lugar
    assert resultado["inicio"] == 0
