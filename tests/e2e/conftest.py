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


@contextmanager
def abrir_pagina(html, respostas_json):
    """Abre ``html`` no Chromium; ``respostas_json`` mapeia trecho de URL → dict de resposta."""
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
            return route.fulfill(status=404, body="")

        page.route("**/*", _rota)
        page.goto(f"{ORIGEM}/")
        yield estado
        navegador.close()
    finally:
        playwright.stop()
