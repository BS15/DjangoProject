"""Vista de leitura do visualizador (static/js/leitura.js): registro formal em texto das batidas visíveis.

Roda no Node (quando instalado) sobre a linha do tempo normalizada do recorte real da rodada 4.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from simulacao.visualizador.artefatos import de_pasta
from simulacao.visualizador.normalizar import carregar_acervo, normalizar

ESTATICOS = Path(__file__).parents[2] / "simulacao" / "visualizador" / "static"
RECORTE_IA = Path(__file__).parent / "dados_visualizador" / "rodada4_recorte"

ROTEIRO = """
import { readFileSync } from "node:fs";
import * as a from "./acompanhar.js";
import * as l from "./leitura.js";
const linha = JSON.parse(readFileSync(new URL("./linha.json", import.meta.url)));
const filtro = { modo: "processo", valor: "processo:1" };
const visiveis = a.filtrarBatidas(linha.batidas, filtro);
const reg = l.registro(linha, visiveis, filtro);
const tudo = l.registro(linha, linha.batidas, { modo: "", valor: "" });
console.log(JSON.stringify({ reg, texto: l.registroEmTexto(reg), tudo, data: l.dataCurta("2027-01-12") }));
"""


@pytest.fixture(scope="module")
def resultado(tmp_path_factory):
    if not shutil.which("node"):
        pytest.skip("Node não instalado")
    pasta = tmp_path_factory.mktemp("leitura")
    for nome in ("acompanhar.js", "leitura.js"):
        (pasta / nome).write_text((ESTATICOS / "js" / nome).read_text(encoding="utf-8"), encoding="utf-8")
    (pasta / "package.json").write_text('{"type": "module"}', encoding="utf-8")
    linha = normalizar(de_pasta(RECORTE_IA), acervo=carregar_acervo())
    (pasta / "linha.json").write_text(json.dumps(linha), encoding="utf-8")
    (pasta / "rodar.js").write_text(ROTEIRO, encoding="utf-8")
    saida = subprocess.run(["node", str(pasta / "rodar.js")], capture_output=True, text=True, check=True)
    return linha, json.loads(saida.stdout)


def test_registro_numera_os_atos_em_ordem_sem_conversas(resultado):
    linha, r = resultado
    entradas = [e for dia in r["tudo"]["dias"] for e in dia["entradas"]]
    assert [e["numero"] for e in entradas] == list(range(1, len(entradas) + 1))
    por_i = {b["i"]: b for b in linha["batidas"]}
    assert [e["i"] for e in entradas] == sorted(e["i"] for e in entradas)
    assert not any(por_i[e["i"]]["tipo"] in ("conversa", "conversa_fim") for e in entradas)
    esperado = sum(1 for b in linha["batidas"] if b["tipo"] not in ("conversa", "conversa_fim"))
    assert r["tudo"]["total"] == esperado
    assert r["tudo"]["titulo"] == "Registro de tramitação · rodada completa"


def test_registro_do_processo(resultado):
    linha, r = resultado
    reg = r["reg"]
    assert reg["titulo"] == "Registro de tramitação · Processo 1 · C14"
    rotulos = dict(reg["identificacao"])
    assert rotulos["Caso"].startswith("C14") and "Estados" in rotulos
    # Cada ação do item vira um ato; o estado aparece só quando muda, sem repetir no resultado.
    acoes = [b for b in linha["batidas"] if b["ref"] == "processo:1" and b["tipo"] == "acao"]
    atos = {e["i"]: e for dia in reg["dias"] for e in dia["entradas"]}
    assert all(b["i"] in atos for b in acoes)
    for b in acoes:
        frases = atos[b["i"]]["frases"]
        assert frases[0].endswith(".")
        assert not re.search(r" → [A-ZÀ-Ú ]+\.$", frases[0])
    estados = [f for e in atos.values() for f in e["frases"] if f.startswith("Estado: ")]
    assert estados and len(estados) == len(set(estados))


def test_texto_simples(resultado):
    _, r = resultado
    texto = r["texto"]
    assert texto.startswith("Registro de tramitação · Processo 1 · C14\n=")
    assert f"Atos registrados: {r['reg']['total']}" in texto
    assert "\n1. " in texto
    assert r["data"] == "12/01/2027"


def test_tela_tem_vista_de_leitura():
    html = (ESTATICOS / "index.html").read_text(encoding="utf-8")
    for elemento in ('id="vista"', 'id="leitura"', 'id="leitura-corpo"', 'id="baixar"'):
        assert elemento in html
