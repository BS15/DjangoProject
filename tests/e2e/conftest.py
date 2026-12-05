"""Infraestrutura das jornadas E2E no navegador (Playwright + live_server).

Escopo (plano_acao_testes.md, ação 5.1): poucas jornadas críticas que dependem de
JavaScript e que a suíte HTTP de ``tests/fluxos`` não alcança — formset dinâmico de
documentos, painel interativo de comprovantes e modal de envio da prestação.

Decisões:

* **Opcional por ambiente.** Sem o pacote ``playwright`` ou sem o Chromium instalado, as
  jornadas são puladas com o motivo. Para rodar:
  ``pip install playwright && playwright install chromium`` e então
  ``python -m pytest tests/e2e`` (ou ``-m e2e``).
* **Herméticas.** As páginas carregam Bootstrap/jQuery de CDNs. As requisições a esses
  hosts são atendidas com cópias locais em ``tests/e2e/vendor/`` (mesmas versões dos
  templates); qualquer outro host externo é bloqueado. A suíte não depende de rede.
* **Personas reais.** O navegador recebe o cookie de sessão das mesmas personas da suíte
  de fluxos (grupos do ``setup_headstart``).
* **Erros de JavaScript reprovam a jornada.** ``pageerror``, ``console.error`` e
  sub-recursos/``fetch`` com HTTP >= 400 são coletados e verificados ao final de cada teste.
* **Diálogos.** ``alert``/``confirm`` são aceitos automaticamente e registrados em
  ``pagina.dialogos`` para asserção.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

# A API síncrona do Playwright mantém um event loop na thread principal; sem isto o ORM
# recusa consultas feitas pelo próprio teste (SynchronousOnlyOperation).
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

VENDOR = Path(__file__).parent / "vendor"

# URL externa usada nos templates -> (arquivo local, content-type). Vazio = resposta vazia.
CDN_LOCAL = {
    "https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css": ("bootstrap.min.css", "text/css"),
    "https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js": (
        "bootstrap.bundle.min.js", "application/javascript"),
    "https://code.jquery.com/jquery-3.7.1.min.js": ("jquery.min.js", "application/javascript"),
    "https://cdnjs.cloudflare.com/ajax/libs/jquery.mask/1.14.16/jquery.mask.min.js": (
        "jquery.mask.min.js", "application/javascript"),
    # Só ícones: dispensáveis para o comportamento testado.
    "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.10.0/font/bootstrap-icons.css": ("", "text/css"),
}

TIMEOUT_MS = 10_000


def pytest_collection_modifyitems(items):
    for item in items:
        if "tests/e2e/" in item.nodeid:
            item.add_marker(pytest.mark.e2e)


@pytest.fixture(autouse=True)
def _servidor_e2e(navegador, transactional_db, live_server, settings):
    """O live_server roda em outra thread: os dados precisam estar commitados.

    ``navegador`` vem primeiro para pular antes de subir o servidor quando falta o Playwright.
    """
    settings.SESSION_COOKIE_SECURE = False
    settings.CSRF_COOKIE_SECURE = False
    settings.SECURE_SSL_REDIRECT = False


@pytest.fixture(scope="session")
def navegador():
    # Importado aqui (e não no módulo): este conftest também é carregado quando se roda
    # ``pytest tests/e2e`` sem o pacote, e um skip na importação derrubaria o pytest.
    try:
        from playwright.sync_api import sync_playwright
    except ModuleNotFoundError:
        pytest.skip("playwright não instalado (pip install playwright && playwright install chromium)")
    try:
        pw = sync_playwright().start()
    except Exception as exc:  # noqa: BLE001 — qualquer falha de ambiente vira skip
        pytest.skip(f"Playwright indisponível: {exc}")
    try:
        browser = pw.chromium.launch()
    except Exception as exc:  # noqa: BLE001
        pw.stop()
        pytest.skip(f"Chromium indisponível (rode 'playwright install chromium'): {exc}")
    yield browser
    browser.close()
    pw.stop()


def _atender_externo(route):
    url = route.request.url
    if url in CDN_LOCAL:
        arquivo, content_type = CDN_LOCAL[url]
        corpo = (VENDOR / arquivo).read_bytes() if arquivo else b""
        route.fulfill(status=200, body=corpo, content_type=content_type)
    else:
        route.abort()


class Pagina:
    """Página do Playwright com os erros de JS e os diálogos da jornada."""

    def __init__(self, page, base_url):
        self.page = page
        self.base_url = base_url
        self.erros_js: list[str] = []
        self.dialogos: list[str] = []
        page.on("pageerror", lambda exc: self.erros_js.append(f"pageerror: {exc}"))
        page.on("console", self._console)
        page.on("response", self._resposta)
        page.on("dialog", self._dialogo)

    def _console(self, msg):
        # Falhas de carregamento são registradas por _resposta, com método e URL.
        if msg.type == "error" and not msg.text.startswith("Failed to load resource"):
            self.erros_js.append(f"console.error: {msg.text}")

    def _resposta(self, resposta):
        # Navegações com erro são verificadas pela própria jornada; aqui só sub-recursos e fetch/XHR.
        if resposta.status >= 400 and resposta.request.resource_type != "document":
            self.erros_js.append(f"HTTP {resposta.status}: {resposta.request.method} {resposta.url}")

    def _dialogo(self, dialog):
        self.dialogos.append(dialog.message)
        dialog.accept()

    def abrir(self, caminho):
        resposta = self.page.goto(self.base_url + caminho)
        assert resposta is not None and resposta.status < 400, f"GET {caminho} -> HTTP {resposta and resposta.status}"
        return resposta

    def __getattr__(self, nome):
        return getattr(self.page, nome)


@pytest.fixture
def pagina_de(navegador, live_server):
    """``pagina_de(persona)`` abre um navegador autenticado como a persona."""
    contextos = []
    paginas = []

    def abrir(persona):
        contexto = navegador.new_context(base_url=live_server.url, locale="pt-BR")
        contexto.set_default_timeout(TIMEOUT_MS)
        contexto.route(lambda url: not url.startswith(live_server.url), _atender_externo)
        sessao = persona.client.cookies["sessionid"].value
        contexto.add_cookies([{"name": "sessionid", "value": sessao, "url": live_server.url}])
        contextos.append(contexto)
        pagina = Pagina(contexto.new_page(), live_server.url)
        paginas.append(pagina)
        return pagina

    yield abrir

    erros = [erro for pagina in paginas for erro in pagina.erros_js]
    for contexto in contextos:
        contexto.close()
    assert not erros, "Erros de JavaScript/recursos durante a jornada:\n" + "\n".join(erros)
