"""Navegador servido pelo cliente de teste do Django, para crawler e jornadas.

Diferente de ``abrir_pagina`` (conftest), a rede **não** é simulada: as requisições da origem
fictícia — GET, ``fetch`` e submissões de formulário — são respondidas pelo cliente de teste do
Django no mesmo thread e na mesma transação do teste (sem live server). O rollback do teste desfaz
o que a página gravou, então o teste pode conferir o banco depois de uma submissão.

Uso::

    with navegador(client) as nav:
        pagina = nav.abrir(reverse("..."))
        pagina.agir("preenche data", pagina.page.fill, "#id_data", "2026-01-01")
        pagina.assert_sem_problemas()
"""

from __future__ import annotations

import os
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from urllib.parse import urlparse

from django.db import connections
from django.test import Client

from tests.e2e.conftest import ORIGEM, _servir_estatico, sync_api


@dataclass
class Visita:
    status: int = 0
    url_final: str = ""
    acao: str | None = None  # clique em andamento (None = carregamento da tela)
    erros_js: list = field(default_factory=list)
    console: list = field(default_factory=list)
    falhas_rede: list = field(default_factory=list)
    submissoes: list = field(default_factory=list)
    dialogos: list = field(default_factory=list)
    cliques: list = field(default_factory=list)
    template_vazado: list = field(default_factory=list)

    def anotar(self, lista: list, mensagem: str):
        lista.append(f"{mensagem}  [após {self.acao}]" if self.acao else mensagem)

    def problemas(self) -> list[str]:
        p = [f"JS: {e}" for e in self.erros_js]
        p += [f"console.error: {c}" for c in self.console]
        p += [f"rede: {f}" for f in self.falhas_rede]
        p += [f"template: {t}" for t in self.template_vazado]
        return p


_RE_TEMPLATE_VAZADO = re.compile(r"\{\{.{0,60}?\}\}|\{%.{0,60}?%\}")
# Mensagem genérica do Chromium para recurso com 4xx/5xx; a falha já entra em ``falhas_rede`` com a URL.
_CONSOLE_IGNORADO = ("Failed to load resource",)

LIMITE_CLIQUES = 40
# Tudo que o usuário clica sem sair da tela: botões, submits, abas, modais, checkboxes, âncoras "#".
# Fica de fora o que é igual em toda tela (barra do usuário, menu lateral) e o logout.
_JS_CANDIDATOS = """() => {
  const sel = 'button, input[type=button], input[type=submit], input[type=checkbox], input[type=radio],'
    + ' [data-bs-toggle], [role=tab], summary, a[href^="#"], a[href^="javascript"], a:not([href]), [onclick]';
  const fora = '.app-sticky-userbar, #menuLateral, [data-bs-target="#menuLateral"], [href="#menuLateral"],'
    + ' form[action*="logout"]';
  const itens = [];
  document.querySelectorAll('[data-crawler]').forEach(el => el.removeAttribute('data-crawler'));
  document.querySelectorAll(sel).forEach(el => {
    if (el.closest(fora) || el.disabled || el.matches('input[type=file]')) return;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height || getComputedStyle(el).visibility === 'hidden') return;
    const texto = (el.innerText || el.value || el.getAttribute('aria-label') || el.title || '')
      .trim().replace(/\\s+/g, ' ').slice(0, 40);
    let assinatura = [el.tagName, el.type || '', el.name || '', el.className, texto,
      el.getAttribute('data-bs-target') || el.getAttribute('href') || '', el.getAttribute('onclick') || ''].join('|');
    // Linhas de tabela repetem o mesmo controle com outro id/valor: basta clicar no de uma linha.
    if (el.closest('tbody')) assinatura = 'linha|' + assinatura.replace(/\\d+/g, 'N');
    el.setAttribute('data-crawler', String(itens.length));
    itens.push({assinatura, descricao: `${el.tagName.toLowerCase()}${el.id ? '#' + el.id : ''} "${texto}"`});
  });
  return itens;
}"""


class Navegador:
    """Chromium cujas requisições à origem fictícia são atendidas pelo cliente de teste do Django."""

    def __init__(self, browser, client: Client, no_django):
        self.browser, self.client, self.no_django = browser, client, no_django

    def abrir(self, url: str) -> Pagina:
        """Abre ``url`` e espera a rede assentar. A página fica aberta até o fim do ``navegador``."""
        pagina = Pagina(self, url)
        pagina.carregar()
        return pagina

    def visitar(self, url: str, clicar: bool = False) -> Visita:
        """Visita do crawler: abre, opcionalmente clica em tudo, fecha e devolve o relatório."""
        pagina = self.abrir(url)
        try:
            if clicar and pagina.visita.status < 400:
                _clicar_tudo(pagina)
        finally:
            pagina.page.close()
        return pagina.visita


@contextmanager
def navegador(client: Client):
    """``with navegador(client) as nav: pagina = nav.abrir(url)`` — sem live server.

    As requisições (GET e POST) vão ao cliente de teste no mesmo thread e na mesma transação do
    teste; o rollback desfaz o que a página gravou. ``/accounts/`` é bloqueado (não desloga).
    """
    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"  # ORM chamado dentro do loop do Playwright (mesmo thread)
    # Com o loop do Playwright ativo, o Django guarda as conexões noutro armazenamento (contextvars) e
    # abriria uma conexão nova, fora da transação do teste. Cada chamada ao cliente reinstala as originais.
    originais = {alias: connections[alias] for alias in connections}

    def no_django(fn, *args, **kwargs):
        for alias, conexao in originais.items():
            connections[alias] = conexao
        return fn(*args, **kwargs)

    playwright = sync_api.sync_playwright().start()
    no_django(lambda: None)  # o próprio teste também usa o ORM enquanto o navegador está aberto
    try:
        browser = playwright.chromium.launch()
        try:
            yield Navegador(browser, client, no_django)
        finally:
            browser.close()
    finally:
        playwright.stop()
        os.environ.pop("DJANGO_ALLOW_ASYNC_UNSAFE", None)


def _responder_pelo_django(client: Client, no_django, req, caminho):
    """Executa a requisição do navegador no cliente de teste, seguindo redirecionamentos."""
    extra = {"HTTP_ACCEPT": req.headers.get("accept", "*/*")}
    if "x-requested-with" in req.headers:
        extra["HTTP_X_REQUESTED_WITH"] = req.headers["x-requested-with"]
    if req.method == "GET":
        return no_django(client.get, caminho, follow=True, **extra)
    resposta = no_django(
        client.generic, req.method, caminho, data=req.post_data_buffer or b"",
        content_type=req.headers.get("content-type", "application/octet-stream"), **extra,
    )
    if resposta.status_code in (301, 302, 303) and resposta.get("Location"):
        cadeia = [(resposta["Location"], resposta.status_code)]
        resposta = no_django(client.get, resposta["Location"], follow=True, **extra)
        resposta.redirect_chain = cadeia + getattr(resposta, "redirect_chain", [])
    return resposta


class Pagina:
    """Página aberta no :class:`Navegador`, com o relatório (:class:`Visita`) do que deu errado."""

    def __init__(self, nav: Navegador, url: str):
        self.nav, self.url = nav, url
        self.endereco = f"{ORIGEM}{url}"
        self.visita = Visita()
        # Requisições em voo do documento atual. Uma navegação esquece as do documento anterior:
        # as que ela interrompe nem sempre disparam ``requestfinished``/``requestfailed`` e deixariam
        # toda espera seguinte presa até o limite (3 s por clique).
        self._em_voo = set()
        self.page = page = nav.browser.new_page(viewport={"width": 1400, "height": 900})
        visita = self.visita
        page.context.on("page", lambda popup: popup.close())  # window.open / target=_blank
        page.on("pageerror", lambda exc: visita.anotar(visita.erros_js, str(exc)))
        page.on(
            "console",
            lambda msg: visita.anotar(visita.console, msg.text)
            if msg.type == "error" and not msg.text.startswith(_CONSOLE_IGNORADO)
            else None,
        )
        page.on("dialog", self._dialogo)
        page.on("request", lambda r: self._em_voo.add(r))
        page.on("requestfinished", lambda r: self._em_voo.discard(r))
        page.on("requestfailed", lambda r: self._em_voo.discard(r))
        page.on("framenavigated", lambda frame: self._em_voo.clear() if frame == page.main_frame else None)
        page.on("response", self._resposta)
        page.route("**/*", self._rota)
        # O navegador começa com os cookies que o cliente de teste já tem (sessão, csrftoken).
        cookies = [{"name": nome, "value": m.value, "url": ORIGEM} for nome, m in nav.client.cookies.items()]
        if cookies:
            page.context.add_cookies(cookies)

    def _dialogo(self, dialogo):
        self.visita.dialogos.append(dialogo.message)
        dialogo.accept()  # confirm() responde "OK": o fluxo segue até o servidor

    def _resposta(self, r):
        # No carregamento, qualquer 4xx/5xx é defeito. Depois de uma ação, 4xx pode ser validação
        # legítima (ex.: formulário vazio): contam 5xx e, em fetch/XHR, 404/405 (URL ou método errados).
        tipo = r.request.resource_type
        if tipo in ("document", "font"):
            return
        if not self.visita.acao:
            defeito = r.status >= 400
        else:
            defeito = r.status >= 500 or (tipo in ("fetch", "xhr") and r.status in (404, 405))
        if defeito:
            self.visita.anotar(self.visita.falhas_rede, f"{r.request.method} {r.url} -> HTTP {r.status}")

    def _rota(self, route):
        req, visita = route.request, self.visita
        partes = urlparse(req.url)
        if _servir_estatico(route, req.url):
            return None
        if partes.netloc != urlparse(ORIGEM).netloc:
            visita.anotar(visita.falhas_rede, f"{req.method} {req.url} -> host externo bloqueado")
            return route.abort()
        if partes.path.startswith("/accounts/"):  # nunca deslogar o cliente no meio da visita
            return route.fulfill(status=204, body="")
        caminho = partes.path + (f"?{partes.query}" if partes.query else "")
        # Redirecionamentos são seguidos aqui (o Chromium não segue um 3xx entregue por route.fulfill).
        resposta = _responder_pelo_django(self.nav.client, self.nav.no_django, req, caminho)
        if req.method != "GET":
            visita.submissoes.append(f"{req.method} {partes.path} -> {resposta.status_code}")
        # Depois de uma ação: 5xx, ou 405 (o botão usa o método errado numa rota action).
        if req.resource_type == "document" and visita.acao and (
            resposta.status_code >= 500 or resposta.status_code == 405
        ):
            visita.anotar(visita.falhas_rede, f"{req.method} {partes.path} -> HTTP {resposta.status_code}")
        if req.is_navigation_request() and getattr(resposta, "redirect_chain", None) and not visita.acao:
            visita.url_final = resposta.redirect_chain[-1][0]
        cabecalhos = {k: v for k, v in resposta.items() if k.lower() == "content-type"}
        # Cookies (ex.: csrftoken) chegam ao navegador como chegariam do servidor: há JS que os lê.
        # A origem fictícia é http: sem tirar o atributo Secure (CSRF_COOKIE_SECURE) o Chromium os descarta.
        cookies = [re.sub(r";\s*Secure", "", m.OutputString(), flags=re.IGNORECASE) for m in resposta.cookies.values()]
        if cookies:
            cabecalhos["set-cookie"] = "\n".join(cookies)
        corpo = (
            self.nav.no_django(lambda: b"".join(resposta.streaming_content))
            if resposta.streaming
            else resposta.content
        )
        return route.fulfill(status=resposta.status_code, headers=cabecalhos, body=corpo)

    def esperar_rede(self, maximo_ms=3000):
        for _ in range(maximo_ms // 50):
            if not self._em_voo:
                return
            self.page.wait_for_timeout(50)

    def carregar(self):
        self.visita.acao = None
        resposta = self.page.goto(self.endereco, wait_until="load")
        self.visita.status = resposta.status if resposta else 0
        self.visita.url_final = self.visita.url_final or self.url
        self.esperar_rede(5000)
        texto = self.page.inner_text("body") if self.page.query_selector("body") else ""
        self.visita.template_vazado = sorted(set(_RE_TEMPLATE_VAZADO.findall(texto)))[:5]

    def agir(self, descricao: str, fn, *args, **kwargs):
        """Executa uma interação (clique, preenchimento) atribuindo a ela os erros que surgirem."""
        self.visita.acao = descricao
        try:
            return fn(*args, **kwargs)
        finally:
            self.esperar_rede()

    def assert_sem_problemas(self):
        problemas = self.visita.problemas()
        assert not problemas, f"{self.url}:\n  " + "\n  ".join(problemas)


def _clicar_tudo(pagina: Pagina):
    """Clica, um a um, em cada elemento clicável ainda não visitado (inclusive os que só aparecem
    depois de outro clique, como os botões de um modal). Se um clique sai da tela, volta para ela."""
    page, visita = pagina.page, pagina.visita
    vistos = set()
    while len(vistos) < LIMITE_CLIQUES:
        if page.url != pagina.endereco:
            visita.acao = None
            page.goto(pagina.endereco, wait_until="load")
            pagina.esperar_rede()
        candidatos = page.evaluate(_JS_CANDIDATOS)
        indice, item = next(
            ((i, c) for i, c in enumerate(candidatos) if c["assinatura"] not in vistos), (None, None)
        )
        if item is None:
            break
        vistos.add(item["assinatura"])
        visita.acao = f"clique em {item['descricao']}"
        try:
            page.locator(f'[data-crawler="{indice}"]').click(timeout=1500)
            visita.cliques.append(item["descricao"])
        except sync_api.Error:
            page.keyboard.press("Escape")  # algo (modal, backdrop) cobre o elemento
            continue
        pagina.esperar_rede()
    visita.acao = None
