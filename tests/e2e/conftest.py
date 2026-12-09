"""Infraestrutura dos testes de navegador (Playwright).

Os testes daqui exercitam o JavaScript dos templates, que os testes com o
cliente do Django não executam. Estratégia:

* a página é renderizada pelo próprio Django (cliente de teste, persona real),
  então template, contexto e permissões são os de verdade;
* o HTML é servido ao Chromium numa origem fictícia e **todas** as chamadas de
  rede são interceptadas: os endpoints JSON são simulados por teste e o resto
  (estáticos) responde 404. Sem live server, sem banco compartilhado entre
  threads — rápido e determinístico.

Sem o pacote ``playwright`` instalado, os testes são ignorados (job principal
da CI). Com ``E2E_OBRIGATORIO=1`` (job "e2e"), a falta do navegador é erro, não
skip. Instalação: ``pip install -r requirements-e2e.txt`` e
``python -m playwright install --with-deps chromium``.

O Playwright é iniciado só depois de a página ser renderizada: o ORM do Django
recusa chamadas síncronas enquanto o loop do Playwright está ativo.
"""

import json
import os
from contextlib import contextmanager
from dataclasses import dataclass, field

import pytest

sync_api = pytest.importorskip("playwright.sync_api", reason="playwright não instalado (requirements-e2e.txt)")

ORIGEM = "http://e2e.test"


def pytest_collection_modifyitems(items):
    for item in items:
        if "/tests/e2e/" in str(item.fspath).replace(os.sep, "/"):
            item.add_marker(pytest.mark.e2e)


@dataclass
class PaginaSimulada:
    """Página no Chromium com rede simulada; registra o que o JS enviou e mostrou."""

    page: object
    requisicoes: list = field(default_factory=list)
    alertas: list = field(default_factory=list)
    erros_js: list = field(default_factory=list)

    def ultimo_json_enviado(self, trecho_url):
        for url, corpo in reversed(self.requisicoes):
            if trecho_url in url:
                return json.loads(corpo)
        return None


CDN_HOSTS = ("code.jquery.com", "cdn.jsdelivr.net", "cdnjs.cloudflare.com")


def _servir_estatico(route, url):
    """Serve ``/static/...`` do disco (finders do Django) e scripts de CDN.

    CDN: com ``E2E_CDN_DIR`` definido, responde com o arquivo de mesmo nome dessa pasta
    (ambientes sem acesso externo); sem ela, deixa a requisição seguir para a rede.
    Retorna ``True`` quando tratou a rota.
    """
    from urllib.parse import urlparse

    from django.contrib.staticfiles import finders

    partes = urlparse(url)
    if partes.netloc == urlparse(ORIGEM).netloc and partes.path.startswith("/static/"):
        caminho = finders.find(partes.path[len("/static/"):])
        if not caminho:
            route.fulfill(status=404, body="")
            return True
        tipo = "text/css" if caminho.endswith(".css") else "application/javascript"
        with open(caminho, "rb") as arquivo:
            route.fulfill(content_type=tipo, body=arquivo.read())
        return True
    if partes.netloc in CDN_HOSTS:
        pasta = os.environ.get("E2E_CDN_DIR")
        if pasta:
            caminho = os.path.join(pasta, os.path.basename(partes.path))
            if os.path.exists(caminho):
                tipo = "text/css" if caminho.endswith(".css") else "application/javascript"
                with open(caminho, "rb") as arquivo:
                    route.fulfill(content_type=tipo, body=arquivo.read())
                return True
            route.fulfill(status=404, body="")
            return True
        route.continue_()
        return True
    return False


def esperar_ate(page, condicao, timeout_ms=3000, passo_ms=20):
    """Espera ``condicao()`` ficar verdadeira (eventos do navegador são processados entre as checagens).

    Substitui esperas fixas (``wait_for_timeout``): termina assim que a condição vale e só gasta o
    tempo todo quando ela nunca vale. Retorna o último valor de ``condicao()``.
    """
    for _ in range(max(1, timeout_ms // passo_ms)):
        resultado = condicao()
        if resultado:
            return resultado
        page.wait_for_timeout(passo_ms)
    return condicao()


@contextmanager
def abrir_pagina(html, respostas_json, estaticos=False, respostas_arquivo=None):
    """Abre ``html`` no Chromium; ``respostas_json`` mapeia trecho de URL → dict de resposta.

    ``respostas_arquivo`` mapeia trecho de URL → ``(content_type, bytes)``, para simular downloads
    (ex.: o PDF que o download seguro entregaria).

    Com ``estaticos=True`` os arquivos de ``/static/`` e os scripts de CDN (jQuery,
    Bootstrap) são carregados de verdade, para exercitar componentes que dependem deles.
    """
    try:
        playwright = sync_api.sync_playwright().start()
    except Exception as exc:
        if os.environ.get("E2E_OBRIGATORIO") == "1":
            raise
        pytest.skip(f"Playwright indisponível: {exc}")
    try:
        try:
            navegador = playwright.chromium.launch()
        except Exception as exc:
            if os.environ.get("E2E_OBRIGATORIO") == "1":
                raise
            pytest.skip(f"Chromium indisponível (python -m playwright install chromium): {exc}")
        page = navegador.new_page()
        estado = PaginaSimulada(page)
        page.on("pageerror", lambda exc: estado.erros_js.append(str(exc)))

        def _dialogo(dialogo):
            if dialogo.type == "alert":
                estado.alertas.append(dialogo.message)
            dialogo.accept()  # confirm() responde "OK"

        page.on("dialog", _dialogo)

        def _rota(route):
            url = route.request.url
            if url == f"{ORIGEM}/":
                return route.fulfill(content_type="text/html; charset=utf-8", body=html)
            for trecho, resposta in respostas_json.items():
                if trecho in url:
                    estado.requisicoes.append((url, route.request.post_data))
                    return route.fulfill(content_type="application/json", body=json.dumps(resposta))
            for trecho, (tipo, corpo) in (respostas_arquivo or {}).items():
                if trecho in url:
                    return route.fulfill(content_type=tipo, body=corpo)
            if estaticos and _servir_estatico(route, url):
                return None
            return route.fulfill(status=404, body="")

        page.route("**/*", _rota)
        page.goto(f"{ORIGEM}/")
        yield estado
        navegador.close()
    finally:
        playwright.stop()
