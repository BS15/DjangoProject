"""Progresso da rodada no terminal (e em ``progresso.log`` na pasta da saída, para ``tail -f``).

Níveis (``-v`` do ``manage.py simular``):

- 0: só o início, o fim e o caminho do relatório;
- 1 (padrão): dia simulado, chegadas, cada conversa de agente Claude (papel, pessoa, modelo), cada
  ferramenta que ele chama com a primeira linha da resposta, custo acumulado em relação ao limite e
  as ações dos setores determinísticos que mudam estado ou falham;
- 2: também todas as ações determinísticas, o que cada chamada à API gastou e respostas mais longas;
- 3: também o texto que o agente escreve entre as ferramentas e no fim da conversa.

Enquanto uma resposta da API demora, um aviso a cada ``batida`` segundos mostra que a rodada não travou.
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path


def _curto(valor, limite: int) -> str:
    texto = " ".join(str(valor).split())
    return texto if len(texto) <= limite else texto[: limite - 1] + "…"


def _argumentos(entrada) -> str:
    if isinstance(entrada, dict):
        return ", ".join(f"{k}={_curto(v, 40)}" for k, v in entrada.items())
    return ", ".join(_curto(v, 40) for v in entrada or [])


class Progresso:
    """Recebe os eventos da mesa e dos agentes e escreve uma linha legível para cada um."""

    def __init__(self, saida=None, *, verbosidade: int = 1, batida: float = 20.0):
        self.saida = saida if saida is not None else sys.stdout
        self.verbosidade = verbosidade
        self.batida = batida
        self.arquivo = None
        self.inicio = time.monotonic()
        self._ultima = self.inicio
        self._aguardando = ""
        self._desde = 0.0
        self._trava = threading.Lock()
        self._parar = threading.Event()
        self._vigia = None
        self._papel = ""
        self.ia = None  # ConfigIA, para mostrar o custo acumulado

    # ---------------------------------------------------------------- saída
    def abrir_log(self, pasta: Path) -> Path:
        pasta.mkdir(parents=True, exist_ok=True)
        caminho = pasta / "progresso.log"
        self.arquivo = open(caminho, "w", encoding="utf-8", buffering=1)  # noqa: SIM115 - fecha no __exit__
        return caminho

    def escrever(self, texto: str, nivel: int = 1) -> None:
        if self.verbosidade < nivel:
            return
        decorrido = int(time.monotonic() - self.inicio)
        linha = f"[{decorrido // 3600:02d}:{decorrido % 3600 // 60:02d}:{decorrido % 60:02d}] {texto}"
        with self._trava:
            self._ultima = time.monotonic()
            for destino in (self.saida, self.arquivo):
                if destino is None:
                    continue
                try:
                    destino.write(linha + "\n")
                    destino.flush()
                except (OSError, ValueError):  # terminal fechado: a simulação segue
                    pass

    def custo(self) -> str:
        if not self.ia:
            return ""
        return f"US$ {self.ia.usd:.2f} de {self.ia.limite_usd:.2f}"

    # ---------------------------------------------------------- batimento
    def _vigiar(self):
        while not self._parar.wait(1.0):
            with self._trava:
                ocioso = time.monotonic() - self._ultima
                aguardando, desde = self._aguardando, self._desde
            if aguardando and ocioso >= self.batida:
                self.escrever(f"   … {aguardando} há {int(time.monotonic() - desde)} s", nivel=1)

    def aguardando(self, texto: str) -> None:
        with self._trava:
            self._aguardando, self._desde = texto, time.monotonic()

    def livre(self) -> None:
        with self._trava:
            self._aguardando = ""

    def __enter__(self):
        if self.batida and self.verbosidade >= 1:
            self._vigia = threading.Thread(target=self._vigiar, name="simulacao-progresso", daemon=True)
            self._vigia.start()
        return self

    def __exit__(self, tipo, erro, _tb):
        self._papel = ""
        self.livre()
        if tipo is KeyboardInterrupt:
            self.escrever("Simulação interrompida (segundo Ctrl+C): o relatório não foi escrito.", nivel=0)
        elif tipo is not None:
            self.escrever(f"Simulação interrompida por erro: {tipo.__name__}: {_curto(erro, 300)}", nivel=0)
        self._parar.set()
        if self._vigia:
            self._vigia.join(timeout=2)
        if self.arquivo:
            self.arquivo.close()
            self.arquivo = None
        return False

    # -------------------------------------------------------------- eventos
    def rodada(self, casos, max_dias: int) -> None:
        self.escrever(f"Rodada com {len(casos)} caso(s): {', '.join(c.id for c in casos)} "
                      f"(até {max_dias} dias úteis)", nivel=0)

    def dia(self, dia, numero: int, max_dias: int) -> None:
        extra = f" · {self.custo()}" if self.ia else ""
        semana = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")[dia.weekday()]
        self.escrever(f"── Dia {numero}/{max_dias} · {semana} {dia:%d/%m/%Y}{extra} ──")

    def chegada(self, caso, agente: str) -> None:
        self.escrever(f"📬 {caso.id} chega para {agente}: {_curto(caso.titulo or caso.fluxo, 70)}")

    def resultado(self, papel: str, agente: str, resultado, caso: str = "") -> None:
        if resultado.dados.get("agente_ia"):
            return  # já aparece na linha da ferramenta
        importante = resultado.mudou_estado or not resultado.ok
        estado = f" {resultado.estado_antes} → {resultado.estado_depois}" if resultado.mudou_estado else ""
        marca = "✓" if resultado.ok else "✗"
        motivo = "" if resultado.ok else f": {_curto(resultado.como_texto(), 120)}"
        self.escrever(f"   {marca} {papel} ({agente}) {resultado.acao} {resultado.ref}{' · ' + caso if caso else ''}"
                      f"{estado}{motivo}", nivel=1 if importante else 2)

    def conversa_inicio(self, conversa) -> None:
        self.escrever(f"🤖 {conversa.papel} ({conversa.agente}, {conversa.modelo}) começa a trabalhar · "
                      f"{self.custo()}")
        self.escrever("   pedido: " + _curto(conversa.pedido, 300), nivel=2)
        self._papel = conversa.papel
        self.aguardando(f"{conversa.papel} pensando (aguardando a API)")

    def resposta_api(self, conversa, mensagem) -> None:
        self.livre()
        uso = getattr(mensagem, "usage", None)
        tokens = (f"{getattr(uso, 'input_tokens', 0) or 0} entrada, {getattr(uso, 'output_tokens', 0) or 0} saída, "
                  f"{getattr(uso, 'cache_read_input_tokens', 0) or 0} do cache") if uso else ""
        self.escrever(f"   · resposta da API ({tokens}) · {self.custo()}", nivel=2)
        for bloco in getattr(mensagem, "content", []) or []:
            if getattr(bloco, "type", "") == "text" and bloco.text.strip():
                self.escrever("   💬 " + _curto(bloco.text, 400), nivel=3)
        if getattr(mensagem, "stop_reason", "") == "tool_use":
            self.aguardando(f"{conversa.papel} usando ferramentas")

    def ferramenta(self, nome: str, entrada, saida: str) -> None:
        primeira = next((linha for linha in str(saida).splitlines() if linha.strip()), "")
        limite = 400 if self.verbosidade >= 2 else 110
        texto = primeira if self.verbosidade < 2 else saida
        self.escrever(f"   🔧 {nome}({_argumentos(entrada)}) → {_curto(texto, limite)}")
        if self._papel:
            self.aguardando(f"{self._papel} pensando (aguardando a API)")

    def conversa_fim(self, conversa) -> None:
        self._papel = ""
        self.livre()
        self.escrever(f"   ✔ {conversa.papel} terminou ({conversa.parada or 'sem resposta'}): "
                      f"{len(conversa.chamadas)} ferramenta(s), US$ {conversa.uso.usd:.2f} nesta conversa · "
                      f"{self.custo()}")

    def conversa_pulada(self, papel: str, agente: str) -> None:
        self.escrever(f"💤 {papel} ({agente}) não foi chamado: nada mudou na fila desde a última conversa", nivel=2)

    def aviso(self, texto: str) -> None:
        self.escrever("⚠ " + texto, nivel=0)

    def fim(self, motivo: str) -> None:
        self.livre()
        self.escrever(f"Fim da simulação: {motivo}", nivel=0)


class _Nulo:
    """Progresso que não escreve nada (testes e chamadas de ``rodar`` sem terminal)."""

    ia = None

    def __getattr__(self, nome):
        return lambda *a, **k: None


NULO = _Nulo()
