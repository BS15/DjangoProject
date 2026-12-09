"""Servidor local do visualizador (simulacao/visualizador/servidor.py): rotas, upload sem gravar em disco,
caminhos fora das pastas recusados, cabeçalhos de segurança e regra de texto puro no JS."""

import json
import re
import shutil
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from simulacao.visualizador.normalizar import carregar_planta
from simulacao.visualizador.servidor import (
    ESTATICOS,
    LIMITE_UPLOAD,
    Configuracao,
    criar_servidor,
)

RECORTE_IA = Path(__file__).parent / "dados_visualizador" / "rodada4_recorte"


@pytest.fixture
def servidor(tmp_path):
    saidas = tmp_path / "saidas"
    shutil.copytree(RECORTE_IA, saidas / "20270104-090000")
    (saidas / "vazia").mkdir()  # sem artefatos: não é rodada
    config = Configuracao(pastas=[saidas], acervo=None, planta=carregar_planta())
    http = criar_servidor(config, "127.0.0.1", 0)
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{http.server_address[1]}", saidas
    http.shutdown()
    http.server_close()


def pedir(url, dados=None, cabecalhos=None):
    pedido = urllib.request.Request(url, data=dados, headers=cabecalhos or {})
    try:
        with urllib.request.urlopen(pedido, timeout=10) as resposta:
            return resposta.status, dict(resposta.headers), resposta.read()
    except urllib.error.HTTPError as erro:
        return erro.code, dict(erro.headers), erro.read()


def test_lista_e_abre_rodadas(servidor):
    base, _ = servidor
    status, cabecalhos, corpo = pedir(base + "/api/rodadas")
    assert status == 200 and cabecalhos["Content-Type"].startswith("application/json")
    (rodada,) = json.loads(corpo)["rodadas"]
    assert rodada["id"] == "20270104-090000"
    assert rodada["arquivos"] == ["trace.jsonl", "resumo.json", "agentes.jsonl"]
    assert rodada["usd"] > 0 and "C14" in rodada["casos"]

    status, _, corpo = pedir(base + "/api/rodadas/20270104-090000")
    linha = json.loads(corpo)
    assert status == 200 and linha["versao"] == 1 and linha["rodada"]["com_ia"] is True
    assert sum(1 for b in linha["batidas"] if b["tipo"] == "acao") == 12


@pytest.mark.parametrize("caminho", [
    "/api/rodadas/..%2F..%2Fetc", "/api/rodadas/vazia", "/api/rodadas/../servidor.py",
    "/static/../servidor.py", "/static/%2e%2e/servidor.py", "/static//etc/passwd", "/qualquer",
])
def test_caminho_fora_da_lista_ou_de_static_e_recusado(servidor, caminho):
    base, _ = servidor
    status, _, corpo = pedir(base + caminho)
    assert status == 404
    assert b"import" not in corpo and b"root:" not in corpo


def test_pagina_e_estaticos_com_cabecalhos_de_seguranca(servidor):
    base, _ = servidor
    status, cabecalhos, corpo = pedir(base + "/")
    assert status == 200 and b'<script type="module" src="/static/js/principal.js">' in corpo
    assert "default-src 'self'" in cabecalhos["Content-Security-Policy"]
    assert cabecalhos["X-Content-Type-Options"] == "nosniff"
    status, cabecalhos, _ = pedir(base + "/static/js/principal.js")
    assert status == 200 and cabecalhos["Content-Type"].startswith("text/javascript")
    status, _, corpo = pedir(base + "/planta.json")
    assert status == 200 and "zonas" in json.loads(corpo)


def test_upload_normaliza_em_memoria_sem_gravar(servidor, tmp_path):
    base, _ = servidor
    antes = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    arquivos = {nome: (RECORTE_IA / nome).read_text(encoding="utf-8")
                for nome in ("trace.jsonl", "resumo.json", "agentes.jsonl")}
    arquivos["../../fora.txt"] = "ignorado"
    corpo = json.dumps({"nome": "minha rodada", "arquivos": arquivos}).encode()
    status, _, resposta = pedir(base + "/api/normalizar", corpo, {"Content-Type": "application/json"})
    linha = json.loads(resposta)
    assert status == 200 and linha["rodada"]["nome"] == "minha rodada"
    assert sum(1 for b in linha["batidas"] if b["tipo"] == "acao") == 12
    assert sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == antes


@pytest.mark.parametrize("corpo, status", [
    (b"nao e json", 400),
    (json.dumps({"arquivos": {"outro.txt": "x"}}).encode(), 400),
    (json.dumps({"arquivos": ["trace.jsonl"]}).encode(), 400),
])
def test_upload_invalido(servidor, corpo, status):
    base, _ = servidor
    assert pedir(base + "/api/normalizar", corpo, {"Content-Type": "application/json"})[0] == status


def test_upload_grande_demais_e_recusado_sem_ler_o_corpo(servidor):
    base, _ = servidor
    status, _, _ = pedir(base + "/api/normalizar", b"{}", {"Content-Length": str(LIMITE_UPLOAD + 1)})
    assert status == 413


def test_js_nunca_monta_html_a_partir_de_texto():
    """Todo texto dos artefatos entra por textContent (PLANO.md, seção 4.3)."""
    proibido = re.compile(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function")
    arquivos = list((ESTATICOS / "js").glob("*.js"))
    assert arquivos
    for arquivo in arquivos:
        assert not proibido.search(arquivo.read_text(encoding="utf-8")), arquivo.name
    html = (ESTATICOS / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)  # sem script inline (a CSP bloquearia)
    assert not re.search(r"\sstyle\s*=|\son[a-z]+\s*=", html)  # sem estilo nem evento inline
