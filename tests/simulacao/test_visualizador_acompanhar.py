"""Modo de acompanhamento do visualizador (static/js/acompanhar.js): caso, processo ou funcionário.

As regras de filtro rodam no Node (quando instalado) sobre a linha do tempo normalizada do recorte real da
rodada 4, que tem casos com mais de um item (C13: diária e processo; C14: processo e suprimento).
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
import * as a from "./acompanhar.mjs";
const linha = JSON.parse(readFileSync(new URL("./linha.json", import.meta.url)));
const b = linha.batidas;
const ids = (filtro) => a.filtrarBatidas(b, filtro).map((x) => x.i);
const opcoes = a.opcoesDeAcompanhamento(linha);
const fichaProcesso = a.ficha(linha, { modo: "processo", valor: "processo:1" },
  a.filtrarBatidas(b, { modo: "processo", valor: "processo:1" }));
const pessoa = opcoes.pessoa[0].valor;
console.log(JSON.stringify({
  opcoes,
  tudo: ids({ modo: "", valor: "" }),
  semValor: ids({ modo: "processo", valor: "" }),
  caso: ids({ modo: "caso", valor: "C14" }),
  processo: ids({ modo: "processo", valor: "processo:1" }),
  pessoa, pessoaIds: ids({ modo: "pessoa", valor: pessoa }),
  fichaProcesso,
  fichaVazia: a.ficha(linha, { modo: "", valor: "" }, b),
  rotulos: ["processo:5", "diaria:1", "prestacao_suprimento:2", "novo_tipo:3", "sem-numero"].map(a.rotuloDoRef),
  pastas: [a.mostraPasta({ modo: "processo", valor: "processo:1" }, { ref: "processo:1", caso: "C14" }),
    a.mostraPasta({ modo: "processo", valor: "processo:1" }, { ref: "suprimento:1", caso: "C14" }),
    a.mostraPasta({ modo: "caso", valor: "C14" }, { ref: "suprimento:1", caso: "C14" }),
    a.mostraPasta({ modo: "caso", valor: "C14" }, { ref: "diaria:1", caso: "C13" }),
    a.mostraPasta({ modo: "pessoa", valor: pessoa }, { ref: "diaria:1", caso: "C13" })],
}));
"""


@pytest.fixture(scope="module")
def resultado(tmp_path_factory):
    if not shutil.which("node"):
        pytest.skip("Node não instalado")
    pasta = tmp_path_factory.mktemp("acompanhar")
    linha = normalizar(de_pasta(RECORTE_IA), acervo=carregar_acervo())
    (pasta / "acompanhar.mjs").write_text((ESTATICOS / "js" / "acompanhar.js").read_text(encoding="utf-8"),
                                          encoding="utf-8")
    (pasta / "linha.json").write_text(json.dumps(linha), encoding="utf-8")
    (pasta / "rodar.mjs").write_text(ROTEIRO, encoding="utf-8")
    saida = subprocess.run(["node", str(pasta / "rodar.mjs")], capture_output=True, text=True, check=True)
    return linha, json.loads(saida.stdout)


def _por_i(linha):
    return {b["i"]: b for b in linha["batidas"]}


def test_sem_entidade_a_esteira_fica_inteira(resultado):
    linha, r = resultado
    todos = [b["i"] for b in linha["batidas"]]
    assert r["tudo"] == todos
    assert r["semValor"] == todos
    assert r["fichaVazia"] is None


def test_opcoes_listam_so_o_que_aparece_na_rodada(resultado):
    linha, r = resultado
    refs = {b["ref"] for b in linha["batidas"] if b["ref"]}
    assert {o["valor"] for o in r["opcoes"]["processo"]} == refs
    casos = set(linha["casos"]) | {b["caso"] for b in linha["batidas"] if b["caso"]}
    assert {o["valor"] for o in r["opcoes"]["caso"]} == casos
    elenco = {p["chave"] for p in linha["elenco"]}
    assert {o["valor"] for o in r["opcoes"]["pessoa"]} <= elenco
    rotulos = [o["rotulo"] for o in r["opcoes"]["processo"]]
    assert "C13 · Diária 1" in rotulos and "C14 · Suprimento 1" in rotulos


def test_processo_segue_so_o_item_em_ordem(resultado):
    linha, r = resultado
    batidas = _por_i(linha)
    escolhidas = [batidas[i] for i in r["processo"]]
    assert r["processo"] == sorted(r["processo"])  # ordem da rodada
    assert any(b["ref"] == "processo:1" for b in escolhidas)
    for b in escolhidas:
        assert b["tipo"] == "parada" or b["ref"] == "processo:1" or (not b["ref"] and b["caso"] == "C14")
    # O outro item do mesmo caso fica de fora; o caso inteiro o inclui.
    assert not any(b["ref"] == "suprimento:1" for b in escolhidas)
    assert any(batidas[i]["ref"] == "suprimento:1" for i in r["caso"])
    assert set(r["processo"]) < set(r["caso"])
    # Todas as ações do item estão lá.
    acoes = [b["i"] for b in linha["batidas"] if b["ref"] == "processo:1"]
    assert set(acoes) <= set(r["processo"])


def test_funcionario_segue_quem_age_e_quem_recebe(resultado):
    linha, r = resultado
    pessoa = r["pessoa"]
    for i in r["pessoaIds"]:
        b = _por_i(linha)[i]
        envolvidos = {b["ator"], b["para"], (b["entrega"] or {}).get("para")}
        assert b["tipo"] == "parada" or pessoa in envolvidos
    assert len(r["pessoaIds"]) == sum(
        1 for b in linha["batidas"]
        if b["tipo"] == "parada" or pessoa in {b["ator"], b["para"], (b["entrega"] or {}).get("para")})


def test_ficha_do_processo_traz_trajeto(resultado):
    linha, r = resultado
    ficha = r["fichaProcesso"]
    assert ficha["titulo"] == "Processo 1 · C14"
    rotulos = dict(ficha["linhas"])
    assert rotulos["Caso"].startswith("C14")
    acoes = sum(1 for b in linha["batidas"] if b["ref"] == "processo:1" and b["tipo"] == "acao")
    assert rotulos["Ações"].startswith(str(acoes))
    trajeto = dict(ficha["trajeto"])
    assert " → " in trajeto["Passou por"] or trajeto["Passou por"]


def test_rotulos_e_pastas(resultado):
    _, r = resultado
    assert r["rotulos"] == ["Processo 5", "Diária 1", "Prestação do suprimento 2", "Novo tipo 3", "sem-numero"]
    assert r["pastas"] == [True, False, True, False, True]


def test_tela_tem_seletores_de_acompanhamento():
    html = (ESTATICOS / "index.html").read_text(encoding="utf-8")
    for elemento in ('id="modo"', 'id="alvo"', 'id="ficha"', 'id="titulo-linha"'):
        assert elemento in html
    assert 'id="caso"' not in html  # o antigo filtro por caso virou um dos modos
    principal = (ESTATICOS / "js" / "principal.js").read_text(encoding="utf-8")
    assert re.search(r'\["processo", "caso", "pessoa"\]', principal)  # ?caso=, ?processo=, ?pessoa= na URL
