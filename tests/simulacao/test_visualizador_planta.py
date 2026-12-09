"""Visualizador: coerência da planta do escritório (planta.json) e do pixel-art em texto (sprites.json)."""

import json
from pathlib import Path

import pytest

from simulacao.visualizador.artefatos import Artefatos
from simulacao.visualizador.normalizar import (
    carregar_acervo,
    carregar_planta,
    montar_elenco,
)

SPRITES = Path(__file__).resolve().parents[2] / "simulacao" / "visualizador" / "static" / "sprites" / "sprites.json"


@pytest.fixture(scope="module")
def planta():
    return carregar_planta()


@pytest.fixture(scope="module")
def sprites():
    return json.loads(SPRITES.read_text(encoding="utf-8"))


def _dentro(x, y, retangulo):
    rx, ry, rw, rh = retangulo
    return rx <= x < rx + rw and ry <= y < ry + rh


def test_sprites_retangulares_e_com_cores_conhecidas(sprites):
    letras = set(sprites["paleta"]) | set(sprites["variaveis"]) | {"."}
    for nome, linhas in sprites["sprites"].items():
        assert {len(linha) for linha in linhas} == {sprites["tamanho"]}, nome
        assert len(linhas) == sprites["tamanho"], nome
        assert set("".join(linhas)) <= letras, (nome, set("".join(linhas)) - letras)


def test_zonas_cabem_no_mapa_e_nao_se_sobrepoem(planta):
    zonas = planta["zonas"]
    for nome, zona in zonas.items():
        x, y, w, h = zona["retangulo"]
        assert x >= 0 and y >= 0 and x + w <= planta["largura"] and y + h <= planta["altura"], nome
    ocupado = {}
    for nome, zona in zonas.items():
        x, y, w, h = zona["retangulo"]
        for bx in range(x, x + w):
            for by in range(y, y + h):
                assert (bx, by) not in ocupado, f"{nome} sobrepõe {ocupado.get((bx, by))} em {(bx, by)}"
                ocupado[(bx, by)] = nome


def test_mesas_objetos_e_pessoas_dentro_das_suas_zonas(planta, sprites):
    posicoes = set()
    for nome, mesa in planta["mesas"].items():
        retangulo = planta["zonas"][mesa["zona"]]["retangulo"]
        # A mesa e a cadeira (um bloco acima) ficam dentro da zona.
        assert _dentro(mesa["x"], mesa["y"], retangulo) and _dentro(mesa["x"], mesa["y"] - 1, retangulo), nome
        assert (mesa["x"], mesa["y"]) not in posicoes, nome
        posicoes.add((mesa["x"], mesa["y"]))
    for nome, objeto in planta["objetos"].items():
        assert nome in sprites["sprites"], f"objeto sem sprite: {nome}"
        assert _dentro(objeto["x"], objeto["y"], planta["zonas"][objeto["zona"]]["retangulo"]), nome
    for item in planta.get("decoracao", []):
        assert item["sprite"] in sprites["sprites"]
    campos = set(sprites["variaveis"].values()) | {"oculos"}
    for chave, pessoa in planta["pessoas"].items():
        assert pessoa["mesa"] in planta["mesas"], chave
        assert set(pessoa.get("aparencia", {})) <= campos, chave
    for zona in planta["zona_por_grupo"].values():
        assert zona in planta["zonas"]


def test_portas_ficam_numa_parede(planta):
    bordas_x = {z["retangulo"][0] for z in planta["zonas"].values()} | {
        z["retangulo"][0] + z["retangulo"][2] for z in planta["zonas"].values()}
    bordas_y = {z["retangulo"][1] for z in planta["zonas"].values()} | {
        z["retangulo"][1] + z["retangulo"][3] for z in planta["zonas"].values()}
    for x, y, w, h in planta["portas"]:
        assert (w == 0 and x in bordas_x) or (h == 0 and y in bordas_y), (x, y, w, h)


def test_todo_o_elenco_do_acervo_tem_mesa_fixa_e_aparencia(planta):
    acervo = carregar_acervo()
    elenco = montar_elenco(Artefatos(nome="x"), acervo, planta)
    assert {p["chave"] for p in elenco} == set(acervo.pessoas)
    for pessoa in elenco:
        assert pessoa["mesa"] == planta["pessoas"][pessoa["chave"]]["mesa"]
        assert planta["pessoas"][pessoa["chave"]].get("aparencia"), pessoa["chave"]
