"""Servidor local do visualizador: biblioteca padrão do Python, sem Django.

Rotas:

- ``GET /`` e ``GET /static/...``: a página e seus arquivos (só dentro de ``static/``);
- ``GET /planta.json``: a planta do escritório;
- ``GET /api/rodadas``: rodadas encontradas nas pastas configuradas, mais recentes primeiro;
- ``GET /api/rodadas/<id>``: linha do tempo normalizada da rodada;
- ``POST /api/normalizar``: upload manual. Corpo JSON ``{"nome": ..., "arquivos": {"trace.jsonl": "<texto>", ...}}``.
  Normaliza em memória; nada é gravado em disco.

O ``<id>`` só é aceito se estiver na lista que o próprio servidor montou: nenhum caminho vem da URL.
"""

from __future__ import annotations

import json
import mimetypes
import threading
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .artefatos import ARQUIVOS, de_pasta, de_textos
from .normalizar import normalizar

ESTATICOS = Path(__file__).resolve().parent / "static"
LIMITE_UPLOAD = 20 * 1024 * 1024
CABECALHOS_SEGURANCA = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; object-src 'none'; "
                               "base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


@dataclass
class Configuracao:
    pastas: list[Path]
    acervo: object = None
    planta: dict = field(default_factory=dict)
    _cache: dict = field(default_factory=dict)
    _trava: threading.Lock = field(default_factory=threading.Lock)

    def rodadas(self) -> dict[str, Path]:
        """id → pasta. Uma rodada é uma subpasta com ``trace.jsonl`` ou ``resumo.json``."""
        encontradas: dict[str, Path] = {}
        for raiz in self.pastas:
            if not raiz.is_dir():
                continue
            for pasta in sorted(raiz.iterdir()):
                if not pasta.is_dir() or not any((pasta / a).is_file() for a in ("trace.jsonl", "resumo.json")):
                    continue
                ident, n = pasta.name, 1
                while ident in encontradas:
                    n += 1
                    ident = f"{pasta.name}~{n}"
                encontradas[ident] = pasta
        return encontradas

    def linha_do_tempo(self, pasta: Path) -> dict:
        assinatura = tuple((a, (pasta / a).stat().st_mtime_ns) for a in ARQUIVOS if (pasta / a).is_file())
        with self._trava:
            guardada = self._cache.get(pasta)
            if guardada and guardada[0] == assinatura:
                return guardada[1]
        linha = normalizar(de_pasta(pasta), acervo=self.acervo, planta=self.planta)
        with self._trava:
            self._cache[pasta] = (assinatura, linha)
        return linha


def _resumo_da_pasta(ident: str, pasta: Path) -> dict:
    item = {"id": ident, "nome": pasta.name, "origem": str(pasta.parent), "arquivos":
            [a for a in ARQUIVOS if (pasta / a).is_file()], "casos": [], "periodo": [], "motivo_parada": "",
            "usd": 0, "modificado": max(((pasta / a).stat().st_mtime for a in ARQUIVOS if (pasta / a).is_file()),
                                        default=0)}
    try:
        resumo = json.loads((pasta / "resumo.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return item
    if isinstance(resumo, dict):
        agentes = resumo.get("agentes") if isinstance(resumo.get("agentes"), dict) else {}
        item.update(casos=resumo.get("casos") or [], periodo=resumo.get("periodo") or [],
                    motivo_parada=resumo.get("motivo_parada") or "", usd=agentes.get("usd", 0))
    return item


def criar_manipulador(config: Configuracao):
    class Manipulador(BaseHTTPRequestHandler):
        server_version = "VisualizadorRodadas/1"

        def log_message(self, formato, *args):  # silencioso: o terminal mostra só o endereço
            pass

        # -------------------------------------------------------------- respostas
        def _enviar(self, status: int, corpo: bytes, tipo: str, *, cache: bool = False):
            self.send_response(status)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "max-age=60" if cache else "no-store")
            for nome, valor in CABECALHOS_SEGURANCA.items():
                self.send_header(nome, valor)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(corpo)

        def _json(self, valor, status: int = HTTPStatus.OK):
            corpo = json.dumps(valor, ensure_ascii=False, default=str).encode("utf-8")
            self._enviar(status, corpo, "application/json; charset=utf-8")

        def _erro(self, status: int, mensagem: str):
            self._json({"erro": mensagem}, status)

        def _arquivo(self, caminho: Path):
            tipo = mimetypes.guess_type(caminho.name)[0] or "application/octet-stream"
            if tipo.startswith("text/") or tipo in ("application/javascript", "application/json"):
                tipo += "; charset=utf-8"
            if caminho.suffix == ".js":
                tipo = "text/javascript; charset=utf-8"
            self._enviar(HTTPStatus.OK, caminho.read_bytes(), tipo)

        # -------------------------------------------------------------- rotas
        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            caminho = unquote(urlsplit(self.path).path)
            if caminho in ("/", "/index.html"):
                return self._arquivo(ESTATICOS / "index.html")
            if caminho == "/planta.json":
                return self._json(config.planta)
            if caminho.startswith("/static/"):
                alvo = (ESTATICOS / caminho[len("/static/"):]).resolve()
                if alvo.is_file() and alvo.is_relative_to(ESTATICOS):
                    return self._arquivo(alvo)
                return self._erro(HTTPStatus.NOT_FOUND, "arquivo inexistente")
            if caminho == "/api/rodadas":
                rodadas = [_resumo_da_pasta(i, p) for i, p in config.rodadas().items()]
                rodadas.sort(key=lambda r: (r["modificado"], r["nome"]), reverse=True)
                return self._json({"rodadas": rodadas})
            if caminho.startswith("/api/rodadas/"):
                pasta = config.rodadas().get(caminho[len("/api/rodadas/"):])
                if pasta is None:
                    return self._erro(HTTPStatus.NOT_FOUND, "rodada inexistente")
                return self._json(config.linha_do_tempo(pasta))
            return self._erro(HTTPStatus.NOT_FOUND, "rota inexistente")

        def do_POST(self):
            if urlsplit(self.path).path != "/api/normalizar":
                return self._erro(HTTPStatus.NOT_FOUND, "rota inexistente")
            try:
                tamanho = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                tamanho = -1
            if tamanho < 0:
                return self._erro(HTTPStatus.BAD_REQUEST, "Content-Length inválido")
            if tamanho > LIMITE_UPLOAD:
                return self._erro(HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                                  f"limite de {LIMITE_UPLOAD // (1024 * 1024)} MB")
            try:
                corpo = json.loads(self.rfile.read(tamanho).decode("utf-8"))
                arquivos = corpo["arquivos"]
                if not isinstance(arquivos, dict):
                    raise TypeError
            except (ValueError, KeyError, TypeError, UnicodeDecodeError):
                return self._erro(HTTPStatus.BAD_REQUEST, 'esperado {"arquivos": {"trace.jsonl": "...", ...}}')
            textos = {nome: texto for nome, texto in arquivos.items() if nome in ARQUIVOS and isinstance(texto, str)}
            if not textos:
                return self._erro(HTTPStatus.BAD_REQUEST, "nenhum arquivo reconhecido: " + ", ".join(ARQUIVOS))
            nome = str(corpo.get("nome") or "upload")[:80]
            return self._json(normalizar(de_textos(nome, textos), acervo=config.acervo, planta=config.planta))

    return Manipulador


def criar_servidor(config: Configuracao, host: str = "127.0.0.1", porta: int = 8765) -> ThreadingHTTPServer:
    servidor = ThreadingHTTPServer((host, porta), criar_manipulador(config))
    servidor.daemon_threads = True
    return servidor
