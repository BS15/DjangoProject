"""Crawler de navegador: toda tela GET abre no Chromium e aguenta cliques sem erro.

Complementa ``tests/integridade/test_smoke_paginas.py`` (que só olha o HTTP do
servidor): aqui cada tela é aberta de verdade no Chromium, como superusuário,
com um conjunto de dados semeado (processos em toda a esteira, uma verba de
cada tipo, suprimento, conta fixa, reunião...). Falha quando a tela:

* lança exceção JavaScript não tratada (``pageerror``);
* escreve ``console.error``;
* pede ao servidor um recurso que responde 4xx/5xx (estático, CDN ou API
  chamada no carregamento);
* deixa vazar sintaxe de template (``{{`` / ``{%``) no texto visível.

Depois do carregamento, o crawler clica em cada elemento clicável da tela (botões, submits,
abas, modais, checkboxes, âncoras ``#``), inclusive nos que só aparecem após outro clique, até
``LIMITE_CLIQUES``; se um clique sai da tela, volta para ela. ``confirm()`` responde "OK". Depois de
um clique, falha em erro de JS/console, resposta 5xx ou 405 (botão com método errado numa rota).

Diferente dos demais testes desta pasta, a rede **não** é simulada: as
requisições da origem fictícia são respondidas pelo cliente de teste do Django,
no mesmo thread e na mesma transação do teste (sem live server). Submissões
(POST) também vão ao Django de verdade e são desfeitas no rollback do teste;
só ``/accounts/`` (logout) é bloqueado.

Rotas que não respondem HTML (PDF, planilha) só têm o HTTP conferido. Rotas novas entram
sozinhas pela introspecção de ``tests/integridade/rotas.py``; uma rota com
parâmetro precisa de entrada em ``PARAMETROS_POR_ROTA`` (o teste
``test_toda_rota_com_parametro_tem_semente`` cobra isso).
"""

from __future__ import annotations

import os
import re
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import urlparse

import pytest
from django.db import connections
from django.test import Client
from django.urls import reverse

from apps.pagamentos.domain_models import ContaFixa, EstadoProcesso
from apps.suprimentos.models import (
    PrestacaoContasSuprimento,
    StatusChoicesSuprimentoDeFundos,
    SuprimentoDeFundos,
)
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import (
    AuxilioRepresentacao,
    Diaria,
    Jeton,
    MeiosDeTransporte,
    PrestacaoContasDiaria,
    ReembolsoCombustivel,
    Tabela_Valores_Unitarios_Verbas_Indenizatorias,
    TiposDeVerbasIndenizatorias,
)
from commons.workflow.carga import posicionar
from tests.conftest import ESTEIRA_FELIZ
from tests.e2e.conftest import ORIGEM, _servir_estatico, sync_api
from tests.integridade.rotas import todas_rotas

pytestmark = pytest.mark.django_db

# ---------------------------------------------------------------------------
# Rotas
# ---------------------------------------------------------------------------
TELAS = [r for r in todas_rotas() if not r.eh_action and "api" not in r.nome]

# nome da rota -> chave da semente para cada parâmetro da URL ("=valor" para um valor literal)
PARAMETROS_POR_ROTA: dict[str, dict[str, str]] = {
    # pagamentos: processo comum (status da amostra; ver _semente)
    **{
        nome: {"pk": "processo"}
        for nome in (
            "pagamentos:process_detail",
            "pagamentos:processo_edit_detail",
            "pagamentos:processo_capa_detail",
            "pagamentos:processo_documentos_detail",
            "pagamentos:processo_pendencias_detail",
            "pagamentos:processo_fiscais_detail",
            "pagamentos:cancelar_processo_spoke_detail",
            "pagamentos:autorizacao_pagamento_pdf_detail",
        )
    },
    "pagamentos:processo_pdf_detail": {"processo_id": "processo"},
    "pagamentos:devolucao_create": {"processo_id": "processo_pago"},
    "pagamentos:conferencia_processo_detail": {"pk": "processo_conferencia"},
    "pagamentos:contabilizacao_processo_detail": {"pk": "processo_contabilizar"},
    "pagamentos:conselho_processo_detail": {"pk": "processo_conselho"},
    "pagamentos:parecer_conselho_pdf_detail": {"pk": "processo_conselho"},
    "pagamentos:arquivar_processo_detail": {"pk": "processo_arquivamento"},
    "pagamentos:conta_fixa_edit_detail": {"pk": "conta_fixa"},
    "pagamentos:montar_pauta_reuniao_detail": {"reuniao_id": "reuniao"},
    "pagamentos:analise_reuniao_detail": {"reuniao_id": "reuniao"},
    "pagamentos:comprovante_temporario_detail": {"nome": "=inexistente.pdf"},
    "pagamentos:arquivo_seguro_detail": {"tipo_documento": "=processo", "documento_id": "documento_processo"},
    # verbas: processo de verbas
    **{
        nome: {"pk": "processo_verbas"}
        for nome in (
            "verbas_indenizatorias:processo_verbas_detail",
            "verbas_indenizatorias:processo_verbas_edit_capa",
            "verbas_indenizatorias:processo_verbas_edit_pendencias",
            "verbas_indenizatorias:editar_processo_verbas_itens_detail",
            "verbas_indenizatorias:processo_verbas_edit_documentos",
        )
    },
    "verbas_indenizatorias:agrupar_verbas_detail": {"tipo_verba": "=diaria"},
    # diária
    **{
        nome: {"pk": "diaria"}
        for nome in (
            "verbas_indenizatorias:diaria_detail",
            "verbas_indenizatorias:vinculo_diaria_spoke",
            "verbas_indenizatorias:devolucao_diaria_spoke",
            "verbas_indenizatorias:apostila_diaria_spoke",
            "verbas_indenizatorias:cancelar_diaria_spoke",
            "verbas_indenizatorias:prestacao_diaria_detail",
            "verbas_indenizatorias:contingencia_diaria_create",
            "verbas_indenizatorias:devolucao_diaria_create",
            "verbas_indenizatorias:pcd_pdf",
            "verbas_indenizatorias:termo_prestacao_contas_pdf",
        )
    },
    "verbas_indenizatorias:revisar_prestacao_detail": {"pk": "prestacao_diaria"},
    "verbas_indenizatorias:revisar_solicitacao_verba_detail": {"tipo_verba": "=diaria", "pk": "diaria_solicitada"},
    # reembolso, jeton, auxílio
    **{
        f"verbas_indenizatorias:{nome}": {"pk": verba}
        for verba, nomes in (
            ("reembolso", ("reembolso_documentos_detail", "reembolso_edit", "reembolso_detail",
                           "cancelar_reembolso_spoke")),
            ("jeton", ("jeton_documentos_detail", "jeton_edit", "jeton_detail", "cancelar_jeton_spoke")),
            ("auxilio", ("auxilio_documentos_detail", "auxilio_edit", "auxilio_detail", "cancelar_auxilio_spoke")),
        )
        for nome in nomes
    },
    "verbas_indenizatorias:tabela_valor_unitario_edit": {"pk": "tabela_valor"},
    # suprimentos
    **{
        nome: {"pk": "suprimento"}
        for nome in (
            "suprimentos:suprimento_detail",
            "suprimentos:cancelar_suprimento_spoke",
            "suprimentos:adicionar_despesa_create",
            "suprimentos:relatorio_prestacao_contas_pdf",
        )
    },
    "suprimentos:revisar_prestacao_detail": {"pk": "prestacao_suprimento"},
    # cadastros
    "cadastros:credor_detail": {"pk": "credor"},
    "cadastros:credor_edit": {"pk": "credor"},
}

# nome da rota -> BUG-ID (preenchido na triagem; ver tests/known_bugs.py)
TELAS_COM_BUG_CONHECIDO: dict[str, str] = {}

# Rotas que respondem algo que não é uma tela (download, PDF, redirecionamento para fora).
# Marcadas com skip para ficarem visíveis no relatório.
ROTAS_QUE_NAO_SAO_TELA: dict[str, str] = {
    "pagamentos:comprovante_temporario_detail": "entrega o PDF temporário do fatiamento (arquivo, não tela)",
    # @require_POST com nome de tela: a convenção pede sufixo _action (docs/arquitetura/manager_worker.md).
    "verbas_indenizatorias:agrupar_verbas_detail": "POST-only (agrupar_verbas_view tem @require_POST)",
}


# Chaves da semente abertas em mais de um estado: telas editáveis e somente-leitura renderizam
# botões e scripts diferentes. A variante vira sufixo do id do teste: ``rota[estado]``.
VARIANTES: dict[str, list[str]] = {
    "processo": [
        EstadoProcesso.A_EMPENHAR,
        EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO,
        EstadoProcesso.PAGO_EM_CONFERENCIA,
        EstadoProcesso.ARQUIVADO,
    ],
    "diaria": [EstadoVerba.RASCUNHO, EstadoVerba.APROVADA, EstadoVerba.PAGA],
}


def _params_teste():
    for rota in TELAS:
        marcas = []
        if rota.nome in TELAS_COM_BUG_CONHECIDO:
            marcas.append(pytest.mark.known_bug(TELAS_COM_BUG_CONHECIDO[rota.nome]))
        if rota.nome in ROTAS_QUE_NAO_SAO_TELA:
            marcas.append(pytest.mark.skip(reason=ROTAS_QUE_NAO_SAO_TELA[rota.nome]))
        chaves = set(PARAMETROS_POR_ROTA.get(rota.nome, {}).values())
        variavel = next((c for c in chaves if c in VARIANTES), None)
        for variante in VARIANTES[variavel] if variavel else [None]:
            id_teste = f"{rota.nome}[{variante}]" if variante else rota.nome
            yield pytest.param(rota, variante, id=id_teste, marks=marcas)


# ---------------------------------------------------------------------------
# Semente de dados
# ---------------------------------------------------------------------------
def _diaria(builder, usuario, estado=EstadoVerba.APROVADA, processo=None, deslocamento=0):
    meio, _ = MeiosDeTransporte.objects.get_or_create(meio_de_transporte="VEICULO PROPRIO")
    saida = date(2026, 4, 1) + timedelta(days=30 * deslocamento)
    diaria = Diaria(
        processo=processo, beneficiario=builder.credor(tipo="PF"), proponente=usuario, criado_por=usuario,
        tipo_solicitacao="INICIAL", data_saida=saida, data_retorno=saida + timedelta(days=1),
        cidade_origem="FLORIANOPOLIS", cidade_destino="BRASILIA", objetivo=f"Reunião {uuid.uuid4().hex[:4]}",
        quantidade_diarias=Decimal("1.5"), meio_de_transporte=meio, valor_total=Decimal("450.00"),
        autorizada=estado != EstadoVerba.RASCUNHO,
    )
    diaria._bypass_domain_seal = True
    posicionar(diaria, estado)
    diaria._bypass_domain_seal = False
    return diaria


def _verba(modelo, builder, processo=None, **campos):
    obj = modelo(
        processo=processo, numero_sequencial=f"{modelo.__name__[:3].upper()}-{uuid.uuid4().hex[:4]}",
        beneficiario=builder.credor(tipo="PF"), valor_total=Decimal("300.00"), **campos,
    )
    posicionar(obj, EstadoVerba.APROVADA)
    return obj


@pytest.fixture
def semente(builder, personas):
    """Um objeto de cada tipo que as telas com parâmetro abrem; também enche as filas das listagens."""
    admin = personas["admin"].user
    s = {}
    por_status = {status: builder.em_status(status) for status in ESTEIRA_FELIZ}
    for status in VARIANTES["processo"]:
        s[f"processo@{status}"] = por_status[status]
    s["processo_pago"] = por_status[EstadoProcesso.PAGO_EM_CONFERENCIA]
    s["processo_conferencia"] = por_status[EstadoProcesso.PAGO_EM_CONFERENCIA]
    s["processo_contabilizar"] = por_status[EstadoProcesso.PAGO_A_CONTABILIZAR]
    s["processo_conselho"] = por_status[EstadoProcesso.CONTABILIZADO_CONSELHO]
    s["processo_arquivamento"] = por_status[EstadoProcesso.APROVADO_PENDENTE_ARQUIVAMENTO]
    s["reuniao"] = s["processo_conselho"].reuniao_conselho
    processo_comum = por_status[EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO]
    s["documento_processo"] = processo_comum.documentos.first()
    s["credor"] = processo_comum.credor
    s["conta_fixa"] = ContaFixa.objects.create(credor=s["credor"], referencia="Conta de Luz - Sede", dia_vencimento=10)

    # Verbas
    s["processo_verbas"] = builder.criar(EstadoProcesso.A_EMPENHAR, tipo="VERBAS INDENIZATÓRIAS")
    _diaria(builder, admin, EstadoVerba.APROVADA, processo=s["processo_verbas"], deslocamento=5)
    for i, estado in enumerate(VARIANTES["diaria"]):
        s[f"diaria@{estado}"] = _diaria(builder, admin, estado, deslocamento=i)
    s["diaria_solicitada"] = _diaria(builder, admin, EstadoVerba.SOLICITADA, deslocamento=3)
    diaria_paga = s[f"diaria@{EstadoVerba.PAGA}"]
    s["prestacao_diaria"] = PrestacaoContasDiaria.objects.get_or_create(diaria=diaria_paga)[0]
    s["reembolso"] = _verba(
        ReembolsoCombustivel, builder, data_saida=date(2026, 5, 1), data_retorno=date(2026, 5, 2),
        cidade_origem="FLORIANOPOLIS", cidade_destino="JOINVILLE", distancia_km=Decimal(180),
        preco_combustivel=Decimal("6.20"),
    )
    s["jeton"] = _verba(Jeton, builder, reuniao="01/2026", data_evento=date(2026, 5, 3), local_evento="Sede")
    s["auxilio"] = _verba(AuxilioRepresentacao, builder, objetivo="Evento", data_evento=date(2026, 5, 4))
    tipo_diaria, _ = TiposDeVerbasIndenizatorias.objects.get_or_create(tipo_de_verba_indenizatoria="DIÁRIA")
    s["tabela_valor"] = Tabela_Valores_Unitarios_Verbas_Indenizatorias.objects.create(
        tipo=tipo_diaria, valor_unitario=Decimal("300.00")
    )

    # Suprimento com prestação enviada
    status_aberto, _ = StatusChoicesSuprimentoDeFundos.objects.get_or_create(status_choice="ABERTO")
    suprido = builder.credor(tipo="PF", usuario=admin)
    processo_supr = builder.criar(EstadoProcesso.A_EMPENHAR, tipo="SUPRIMENTO DE FUNDOS", credor=suprido)
    s["suprimento"] = SuprimentoDeFundos.objects.create(
        suprido=suprido, lotacao="Fiscalização", valor_liquido=Decimal("500.00"), taxa_saque=Decimal("10.00"),
        inicio_periodo=date(2026, 1, 1), fim_periodo=date(2026, 1, 31), data_recibo=date(2026, 1, 2),
        status=status_aberto, processo=processo_supr,
    )
    s["prestacao_suprimento"] = PrestacaoContasSuprimento.objects.get_or_create(suprimento=s["suprimento"])[0]
    return s


def _url(rota, semente, variante=None) -> str:
    if not rota.parametros:
        return rota.url_exemplo()
    valores = {}
    for _conv, nome in rota.parametros:
        chave = PARAMETROS_POR_ROTA[rota.nome][nome]
        if chave in VARIANTES:
            chave = f"{chave}@{variante}"
        valores[nome] = chave[1:] if chave.startswith("=") else semente[chave].pk
    return rota.url_exemplo(valores)


# ---------------------------------------------------------------------------
# Navegador servido pelo cliente do Django
# ---------------------------------------------------------------------------
@dataclass
class Visita:
    status: int = 0
    url_final: str = ""
    acao: str | None = None  # clique em andamento (None = carregamento da tela)
    erros_js: list = field(default_factory=list)
    console: list = field(default_factory=list)
    falhas_rede: list = field(default_factory=list)
    submissoes: list = field(default_factory=list)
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
    const assinatura = [el.tagName, el.type || '', el.name || '', el.className, texto,
      el.getAttribute('data-bs-target') || el.getAttribute('href') || '', el.getAttribute('onclick') || ''].join('|');
    el.setAttribute('data-crawler', String(itens.length));
    itens.push({assinatura, descricao: `${el.tagName.toLowerCase()}${el.id ? '#' + el.id : ''} "${texto}"`});
  });
  return itens;
}"""


@contextmanager
def navegador(client: Client):
    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"  # ORM chamado dentro do loop do Playwright (mesmo thread)
    # Com o loop do Playwright ativo, o Django guarda as conexões noutro armazenamento (contextvars) e
    # abriria uma conexão nova, fora da transação do teste. Cada chamada ao cliente reinstala as originais.
    originais = {alias: connections[alias] for alias in connections}

    def no_django(fn, *args, **kwargs):
        for alias, conexao in originais.items():
            connections[alias] = conexao
        return fn(*args, **kwargs)

    playwright = sync_api.sync_playwright().start()
    try:
        browser = playwright.chromium.launch()
        try:
            yield lambda url, clicar=False: _visitar(browser, client, no_django, url, clicar)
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


def _visitar(browser, client: Client, no_django, url: str, clicar: bool) -> Visita:
    visita = Visita()
    pendentes = {"n": 0}
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    page.context.on("page", lambda popup: popup.close())  # window.open / target=_blank
    page.on("pageerror", lambda exc: visita.anotar(visita.erros_js, str(exc)))
    page.on(
        "console",
        lambda msg: visita.anotar(visita.console, msg.text)
        if msg.type == "error" and not msg.text.startswith(_CONSOLE_IGNORADO)
        else None,
    )
    page.on("dialog", lambda d: d.accept())  # confirm() responde "OK": o fluxo segue até o servidor
    page.on("request", lambda r: pendentes.__setitem__("n", pendentes["n"] + 1))
    page.on("requestfinished", lambda r: pendentes.__setitem__("n", pendentes["n"] - 1))
    page.on("requestfailed", lambda r: pendentes.__setitem__("n", pendentes["n"] - 1))

    def _resposta(r):
        # No carregamento, qualquer 4xx/5xx é defeito. Depois de um clique, 4xx pode ser validação
        # legítima (ex.: formulário vazio); só 5xx conta.
        limite = 500 if visita.acao else 400
        if r.status >= limite and r.request.resource_type not in ("document", "font"):
            visita.anotar(visita.falhas_rede, f"{r.request.method} {r.url} -> HTTP {r.status}")

    page.on("response", _resposta)

    def _rota(route):
        req = route.request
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
        resposta = _responder_pelo_django(client, no_django, req, caminho)
        if req.method != "GET":
            visita.submissoes.append(f"{req.method} {partes.path} -> {resposta.status_code}")
        # Depois de um clique: 5xx, ou 405 (o botão usa o método errado numa rota action).
        if req.resource_type == "document" and visita.acao and (resposta.status_code >= 500 or resposta.status_code == 405):
            visita.anotar(visita.falhas_rede, f"{req.method} {partes.path} -> HTTP {resposta.status_code}")
        if req.is_navigation_request() and getattr(resposta, "redirect_chain", None) and not visita.acao:
            visita.url_final = resposta.redirect_chain[-1][0]
        cabecalhos = {k: v for k, v in resposta.items() if k.lower() == "content-type"}
        corpo = (
            no_django(lambda: b"".join(resposta.streaming_content)) if resposta.streaming else resposta.content
        )
        return route.fulfill(status=resposta.status_code, headers=cabecalhos, body=corpo)

    def _esperar_rede(maximo_ms=3000):
        for _ in range(maximo_ms // 50):
            if pendentes["n"] <= 0:
                return
            page.wait_for_timeout(50)

    page.route("**/*", _rota)
    try:
        resposta = page.goto(f"{ORIGEM}{url}", wait_until="load")
        visita.status = resposta.status if resposta else 0
        visita.url_final = visita.url_final or url
        _esperar_rede(5000)
        texto = page.inner_text("body") if page.query_selector("body") else ""
        visita.template_vazado = sorted(set(_RE_TEMPLATE_VAZADO.findall(texto)))[:5]
        if clicar and visita.status < 400:
            _clicar_tudo(page, visita, f"{ORIGEM}{url}", _esperar_rede)
    finally:
        page.close()
    return visita


def _clicar_tudo(page, visita: Visita, endereco: str, esperar_rede):
    """Clica, um a um, em cada elemento clicável ainda não visitado (inclusive os que só aparecem
    depois de outro clique, como os botões de um modal). Se um clique sai da tela, volta para ela."""
    vistos = set()
    while len(vistos) < LIMITE_CLIQUES:
        if page.url != endereco:
            visita.acao = None
            page.goto(endereco, wait_until="load")
            esperar_rede()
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
        esperar_rede()
    visita.acao = None


@pytest.fixture
def admin_client(personas):
    client = Client(raise_request_exception=False)
    client.force_login(personas["admin"].user)
    return client


# ---------------------------------------------------------------------------
# Testes
# ---------------------------------------------------------------------------
def test_toda_rota_com_parametro_tem_semente():
    faltando = sorted(r.nome for r in TELAS if r.parametros and r.nome not in PARAMETROS_POR_ROTA)
    assert not faltando, f"Rotas novas sem semente em PARAMETROS_POR_ROTA: {faltando}"


@pytest.mark.parametrize("rota,variante", list(_params_teste()))
def test_tela_abre_no_navegador_sem_erro(rota, variante, admin_client, semente):
    url = _url(rota, semente, variante)
    # PDF, planilha e demais arquivos: só o HTTP (a geração do arquivo não pode quebrar).
    previa = admin_client.get(url, follow=True)
    if "text/html" not in previa.get("Content-Type", ""):
        assert previa.status_code < 400, f"GET {url} -> HTTP {previa.status_code}"
        return

    with navegador(admin_client) as visitar:
        visita = visitar(url, clicar=True)

    assert visita.status < 400, f"GET {url} -> HTTP {visita.status}"
    assert "/accounts/login" not in visita.url_final, f"GET {url} redirecionou para o login"
    assert not visita.problemas(), f"GET {url} ({visita.url_final}):\n  " + "\n  ".join(visita.problemas())


def test_reverse_das_rotas_de_exemplo_funciona():
    """Sanidade do próprio crawler: a URL montada para uma rota sem parâmetro bate com reverse()."""
    rota = next(r for r in TELAS if r.nome == "pagamentos:contas_a_pagar_list")
    assert rota.url_exemplo() == reverse("pagamentos:contas_a_pagar_list")
