"""Agentes Claude na simulação (Fase 1): configuração, conversa pelo Tool Runner e conta do custo.

Cada papel com IA (contas a pagar, fiscal, ordenador, contador, conselheiro, proponente, beneficiário,
analista da prestação) conversa com o Claude pelo
``tool_runner`` do SDK ``anthropic``. As ferramentas são as do Balcão do próprio usuário (ver
``agentes.py``): o agente só faz o que a tela deixaria aquela pessoa fazer.

Escolha por papel: ``--agente ordenador=claude-opus-5-5`` no comando ``simular`` (``--agente todos`` liga
todos os setores) ou a variável ``SIMULACAO_MODELO_<PAPEL>``. Sem modelo, cada papel usa o seu padrão
(``MODELOS_POR_PAPEL``: Opus só para quem decide, modelos mais baratos para os papéis simples);
``todos=opus`` põe todos no mesmo modelo. Sem nada, ou com ``deterministico``, o papel segue a política
determinística da Fase 0. O esforço (``effort``) também é por papel: ``--esforco papel=nivel`` ou
``SIMULACAO_ESFORCO_<PAPEL>``.

Custo: as ferramentas e a persona (fixas por papel) ganham um ponto de cache explícito, lido de uma
conversa para a outra; a conversa que cresce usa o cache automático.

Credencial: ``ant auth login``
(conta do Claude Console, separada do claude.ai) ou ``ANTHROPIC_API_KEY``. Onde esse nome é reservado (sessões do
Claude Code na nuvem o removem), use ``SIMULACAO_ANTHROPIC_API_KEY``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from .progresso import NULO

# Papéis que podem decidir com IA. "todos" liga os que cobrem processo e diária de ponta a ponta
# (contas_a_pagar já inclui a análise da prestação; analista_prestacao é para usá-la sozinha).
PAPEIS_IA = ("contas_a_pagar", "fiscal", "ordenador", "contador", "conselheiro", "proponente", "beneficiario",
             "operador_retencoes", "analista_prestacao")
TODOS = ("contas_a_pagar", "fiscal", "ordenador", "contador", "conselheiro", "proponente", "beneficiario",
         "operador_retencoes")
MODELO_PADRAO = "claude-opus-5-5"
# Modelo de cada papel quando o comando não diz qual. Opus só para quem decide (ordenador, contas a pagar,
# que também confere, contador e analista da prestação); os papéis de rotina vão para modelos mais baratos.
MODELOS_POR_PAPEL = {
    "contas_a_pagar": "claude-opus-5-5",
    "ordenador": "claude-opus-5-5",
    "contador": "claude-opus-5-5",
    "analista_prestacao": "claude-opus-5-5",
    "conselheiro": "claude-sonnet-5-5",
    "fiscal": "claude-sonnet-5-5",
    "beneficiario": "claude-sonnet-5-5",
    "operador_retencoes": "claude-sonnet-5-5",
    "proponente": "claude-haiku-5-5",
}
NIVEIS_ESFORCO = ("low", "medium", "high", "xhigh", "max")
# Esforço (output_config.effort) por papel. "medium" é o padrão do Opus 5.5 e do Haiku 5.5; no Sonnet 5.5 o
# padrão seria "high", que gasta mais saída sem ganho visível nesses papéis. O proponente só autoriza.
ESFORCO_POR_PAPEL = {papel: "medium" for papel in PAPEIS_IA} | {"proponente": "low"}
# Nome alternativo da chave, para ambientes que reservam ANTHROPIC_API_KEY (ex.: Claude Code na nuvem).
VARIAVEL_CHAVE_ALTERNATIVA = "SIMULACAO_ANTHROPIC_API_KEY"
APELIDOS = {"claude": MODELO_PADRAO, "opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5",
            "haiku": "claude-haiku-5-5"}

# US$ por milhão de tokens: entrada, saída, leitura de cache. Escrita de cache (5 min) = 1,25 × entrada.
# Tabela de referência para o relatório; confira os preços vigentes antes de tirar conclusões de custo.
PRECOS = {
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}


AO_ESGOTAR = ("deterministico", "parar")

# Quem detecta (defeitos.yaml, campo quem_detecta) → papel com agente Claude. "sistema" não tem agente.
PAPEL_DO_DETECTOR = {
    "operador_contas_a_pagar": "contas_a_pagar", "fiscal_contrato": "fiscal", "ordenador_despesa": "ordenador",
    "contador": "contador", "operador_retencoes": "operador_retencoes", "conselho_fiscal": "conselheiro",
    "proponente": "proponente", "autorizador_verbas": "proponente", "analista_prestacao": "analista_prestacao",
    "analista_prestacao_suprimento": "contas_a_pagar", "beneficiario": "beneficiario", "suprido": "beneficiario",
}


def papeis_dos_defeitos(acervo, casos: list[str] | None) -> list[str]:
    """``--agente auto``: só os papéis que, no setor real, deveriam perceber os defeitos plantados nos casos da
    rodada (``quem_detecta``). Os demais seguem as políticas determinísticas, sem custo."""
    ids = casos or list(acervo.casos)
    papeis = []
    for caso in ids:
        for d in (acervo.gabarito.get(caso, {}) or {}).get("defeitos") or []:
            for quem in acervo.defeitos.get(d, {}).get("quem_detecta") or []:
                papel = PAPEL_DO_DETECTOR.get(quem)
                if papel and papel not in papeis:
                    papeis.append(papel)
    return papeis


class ParadaDaIA(Exception):
    """Os agentes Claude não podem seguir: a mesa para e escreve o relatório parcial dizendo onde parou."""


class LimiteDeCusto(ParadaDaIA):
    """A rodada atingiu o teto de gasto com a API."""


class ApiIndisponivel(ParadaDaIA):
    """A API recusou ou falhou depois das novas tentativas do SDK (ex.: conta sem crédito, chave inválida)."""


def chave_api() -> str | None:
    """ANTHROPIC_API_KEY, ou SIMULACAO_ANTHROPIC_API_KEY quando a primeira não existe. None: o SDK decide
    (``ant auth login``)."""
    return os.environ.get("ANTHROPIC_API_KEY") or os.environ.get(VARIAVEL_CHAVE_ALTERNATIVA) or None


@dataclass
class Uso:
    chamadas: int = 0
    entrada: int = 0
    saida: int = 0
    cache_lida: int = 0
    cache_escrita: int = 0
    usd: float = 0.0

    def somar(self, modelo: str, usage) -> None:
        entrada = getattr(usage, "input_tokens", 0) or 0
        saida = getattr(usage, "output_tokens", 0) or 0
        lida = getattr(usage, "cache_read_input_tokens", 0) or 0
        escrita = getattr(usage, "cache_creation_input_tokens", 0) or 0
        p_in, p_out, p_cache = PRECOS.get(modelo, PRECOS[MODELO_PADRAO])
        self.chamadas += 1
        self.entrada += entrada
        self.saida += saida
        self.cache_lida += lida
        self.cache_escrita += escrita
        self.usd += (entrada * p_in + saida * p_out + lida * p_cache + escrita * p_in * 1.25) / 1_000_000


@dataclass
class Conversa:
    """Uma sessão de trabalho de um agente num dia: o que pediu, as ferramentas usadas e a resposta."""

    dia: str
    papel: str
    agente: str
    modelo: str
    pedido: str
    chamadas: list[dict] = field(default_factory=list)
    resposta: str = ""
    parada: str = ""
    uso: Uso = field(default_factory=Uso)


@dataclass
class ConfigIA:
    modelos: dict[str, str] = field(default_factory=dict)
    esforcos: dict[str, str] = field(default_factory=dict)
    # Não chama o agente quando nada do que ele vê mudou desde a última conversa dele (ver agentes.executar).
    pular_sem_novidade: bool = True
    puladas: list[tuple[str, str, str]] = field(default_factory=list)  # (dia, papel, agente)
    cliente: Any = None
    limite_usd: float = 5.0
    max_iteracoes: int = 25  # 15 cortou o expediente do contas a pagar na rodada de 08/12
    max_tokens: int = 8000
    # Teto atingido: "deterministico" (padrão) = os papéis voltam às políticas determinísticas e a rodada vai até
    # o fim (as etapas finais ficam cobertas, sem IA); "parar" = a mesa para e grava o relatório parcial.
    ao_esgotar: str = "deterministico"
    esgotado_em: str = ""  # dia simulado em que o teto foi atingido (com ao_esgotar="deterministico")
    conversas: list[Conversa] = field(default_factory=list)
    progresso: Any = None  # simulacao.progresso.Progresso: mostra a conversa no terminal enquanto roda

    @classmethod
    def montar(cls, agentes: list[str] | None = None, *, ambiente=None, cliente=None, limite_usd=None,
               esforcos: list[str] | None = None, pular_sem_novidade: bool = True, ao_esgotar: str = "deterministico"):
        """``agentes`` = ["ordenador=claude-opus-5-5", "beneficiario"]; o ambiente completa o que faltar.

        Precedência do modelo: argumento com modelo > ``SIMULACAO_MODELO_<PAPEL>`` > ``MODELOS_POR_PAPEL``.
        ``esforcos`` = ["contas_a_pagar=low", "todos=medium"], idem com ``SIMULACAO_ESFORCO_<PAPEL>``."""
        ambiente = os.environ if ambiente is None else ambiente
        do_ambiente = {p: v for p in PAPEIS_IA if (v := ambiente.get(f"SIMULACAO_MODELO_{p.upper()}", ""))}
        modelos = dict(do_ambiente)
        for item in agentes or []:
            papel, _, modelo = item.partition("=")
            papel, modelo = papel.strip().lower(), modelo.strip()
            if papel == "todos":
                for p in TODOS:
                    if modelo:
                        modelos[p] = modelo
                    else:
                        modelos.setdefault(p, MODELOS_POR_PAPEL[p])
                continue
            if papel not in PAPEIS_IA:
                raise ValueError(f"Papel sem agente Claude: {papel} (use {', '.join(PAPEIS_IA)} ou todos)")
            modelos[papel] = modelo or do_ambiente.get(papel) or MODELOS_POR_PAPEL[papel]
        modelos = {p: APELIDOS.get(m, m) for p, m in modelos.items() if m and m != "deterministico"}
        if not modelos:
            return None
        if limite_usd is None:
            limite_usd = float(ambiente.get("SIMULACAO_LIMITE_USD", 5))
        niveis = dict(ESFORCO_POR_PAPEL)
        niveis.update({p: v.strip().lower() for p in PAPEIS_IA
                       if (v := ambiente.get(f"SIMULACAO_ESFORCO_{p.upper()}", "")).strip()})
        for item in esforcos or []:
            papel, _, nivel = item.partition("=")
            papel, nivel = papel.strip().lower(), nivel.strip().lower()
            if papel not in (*PAPEIS_IA, "todos"):
                raise ValueError(f"Papel sem agente Claude: {papel} (use {', '.join(PAPEIS_IA)} ou todos)")
            niveis.update(dict.fromkeys(PAPEIS_IA if papel == "todos" else (papel,), nivel))
        invalidos = sorted({n for n in niveis.values() if n not in NIVEIS_ESFORCO})
        if invalidos:
            raise ValueError(f"Esforço inválido: {', '.join(invalidos)} (use {', '.join(NIVEIS_ESFORCO)})")
        if ao_esgotar not in AO_ESGOTAR:
            raise ValueError(f"--ao-esgotar inválido: {ao_esgotar} (use {', '.join(AO_ESGOTAR)})")
        return cls(modelos=modelos, esforcos={p: niveis[p] for p in modelos}, cliente=cliente,
                   limite_usd=limite_usd, pular_sem_novidade=pular_sem_novidade, ao_esgotar=ao_esgotar)

    def pular(self, papel: str, agente: str, dia) -> None:
        """Registra o expediente em que o agente não foi chamado porque nada mudou para ele."""
        self.puladas.append((str(dia), papel, agente))
        progresso = self.progresso or NULO
        aviso = getattr(progresso, "conversa_pulada", None)
        if aviso:
            aviso(papel, agente)

    def ativo(self, papel: str) -> bool:
        """O papel decide com IA hoje? Depois do teto, com ``ao_esgotar="deterministico"``, ninguém mais decide com
        IA: as políticas determinísticas levam os casos até o fim."""
        if papel not in self.modelos:
            return False
        return not (self.ao_esgotar == "deterministico" and self.esgotado)

    @property
    def esgotado(self) -> bool:
        return self.usd >= self.limite_usd

    @property
    def usd(self) -> float:
        return sum(c.uso.usd for c in self.conversas)

    def uso_por_papel(self) -> dict[str, Uso]:
        total: dict[str, Uso] = {}
        for c in self.conversas:
            u = total.setdefault(c.papel, Uso())
            for campo in ("chamadas", "entrada", "saida", "cache_lida", "cache_escrita", "usd"):
                setattr(u, campo, getattr(u, campo) + getattr(c.uso, campo))
        return total

    def _cliente(self):
        if self.cliente is None:
            try:
                import anthropic
            except ImportError as exc:  # pragma: no cover - depende do ambiente
                raise RuntimeError("Instale o SDK: pip install -r requirements-simulacao.txt") from exc
            chave = chave_api()
            self.cliente = anthropic.Anthropic(api_key=chave) if chave else anthropic.Anthropic()
        return self.cliente

    def conversar(self, papel: str, agente: str, dia, persona: str, pedido: str, kit) -> Conversa:
        """Roda o agente até ele terminar (ou bater no limite de iterações) e registra a conversa."""
        if self.usd >= self.limite_usd:
            raise LimiteDeCusto(f"gasto de US$ {self.usd:.2f} atingiu o limite de US$ {self.limite_usd:.2f}")
        modelo = self.modelos[papel]
        conversa = Conversa(str(dia), papel, agente, modelo, pedido)
        self.conversas.append(conversa)
        kit.conversa = conversa
        progresso = self.progresso or NULO
        progresso.conversa_inicio(conversa)
        try:
            self._rodar_conversa(conversa, modelo, persona, pedido, kit, progresso)
        except KeyboardInterrupt:
            conversa.parada = "interrompida (Ctrl+C)"
            raise
        except Exception as exc:
            if not _erro_da_api(exc):
                raise
            conversa.parada = f"erro da API: {_descrever_erro(exc)}"
            raise ApiIndisponivel(f"a API falhou ({_descrever_erro(exc)}) com US$ {self.usd:.2f} gastos") from exc
        finally:
            progresso.conversa_fim(conversa)
        if self.esgotado and not self.esgotado_em:
            self.esgotado_em = str(dia)
        return conversa

    def _rodar_conversa(self, conversa, modelo, persona, pedido, kit, progresso) -> None:
        runner = self._cliente().beta.messages.tool_runner(
            model=modelo,
            max_tokens=self.max_tokens,
            # Ferramentas + persona são fixas por papel e pessoa: o ponto explícito no fim da persona deixa esse
            # prefixo pronto para a próxima conversa do papel (lido a 0,05× em vez de reescrito a 1,25×). O cache
            # automático (cache_control no topo) acompanha a conversa que cresce a cada ferramenta.
            system=[{"type": "text", "text": persona, "cache_control": {"type": "ephemeral"}}],
            cache_control={"type": "ephemeral"},
            thinking={"type": "adaptive"},
            output_config={"effort": self.esforcos.get(conversa.papel, "medium")},
            tools=kit.ferramentas,
            messages=[{"role": "user", "content": pedido}],
            max_iterations=self.max_iteracoes,
        )
        ultima = None
        for mensagem in runner:
            ultima = mensagem
            conversa.uso.somar(modelo, mensagem.usage)
            progresso.resposta_api(conversa, mensagem)
            if self.usd >= self.limite_usd:
                conversa.parada = "limite de custo"
                runner_close = getattr(runner, "close", None)
                if runner_close:
                    runner_close()
                break
        if ultima is not None:
            conversa.resposta = "\n".join(b.text for b in ultima.content if getattr(b, "type", "") == "text").strip()
            parada = ultima.stop_reason or ""
            if parada == "tool_use":  # o runner parou no meio do trabalho: bateu em max_iterations
                parada = f"limite de {self.max_iteracoes} iterações (trabalho do dia incompleto)"
            conversa.parada = conversa.parada or parada


def _erro_da_api(exc: Exception) -> bool:
    try:
        import anthropic
    except ImportError:  # pragma: no cover - sem SDK não há conversa
        return False
    return isinstance(exc, anthropic.APIError)


def _descrever_erro(exc: Exception) -> str:
    status = getattr(exc, "status_code", None)
    corpo = getattr(exc, "body", None)
    mensagem = ""
    if isinstance(corpo, dict):
        mensagem = (corpo.get("error") or {}).get("message", "") if isinstance(corpo.get("error"), dict) else ""
    mensagem = mensagem or str(exc)
    return f"HTTP {status}: {mensagem}"[:300] if status else mensagem[:300]
