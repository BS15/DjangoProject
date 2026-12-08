"""Mesa de tramitação: o relógio do mês simulado e o laço de rodadas.

A cada dia, as chegadas do acervo entram na caixa postal do destinatário; depois cada agente, em
ordem fixa, trabalha a sua caixa. Não há conversa entre agentes: o processo muda de estado e passa
a aparecer na caixa do próximo setor. Para quando todos os processos dos casos terminam ou quando
o sistema fica alguns dias sem nenhuma mudança (travamento).
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field

from apps.pagamentos.domain_models import Processo
from commons.workflow.api import get_workflow

from .balcao import Balcao, Resultado
from .carga import Acervo, Caso
from .politicas import POLITICAS, Contexto, politica_para
from .semente import Mundo


@dataclass
class Registro:
    """Linha do trace.jsonl: uma ação de um agente num dia."""

    dia: str
    agente: str
    papel: str
    acao: str
    ref: str
    caso: str
    ok: bool
    estado_antes: str
    estado_depois: str
    resposta: str
    mensagens: list
    erro_servidor: str = ""
    sem_tela: str = ""
    observacao: str = ""
    dados: dict = field(default_factory=dict)


@dataclass
class Rodada:
    casos: list[Caso]
    registros: list[Registro] = field(default_factory=list)
    dias: list[dt.date] = field(default_factory=list)
    motivo_parada: str = ""
    diagnosticos: list[dict] = field(default_factory=list)
    contexto: Contexto | None = None


def _dias_uteis(inicio: dt.date):
    dia = inicio
    while True:
        if dia.weekday() < 5:
            yield dia
        dia += dt.timedelta(days=1)


class Mesa:
    def __init__(self, acervo: Acervo, mundo: Mundo, casos: list[Caso], *, max_dias=45, dias_sem_progresso=4):
        self.acervo = acervo
        self.mundo = mundo
        self.casos = casos
        self.max_dias = max_dias
        self.dias_sem_progresso = dias_sem_progresso
        self.ctx = Contexto(acervo, mundo)
        self.agentes = []
        for chave, pessoa in acervo.pessoas.items():
            classe = POLITICAS[politica_para(pessoa)]
            self.agentes.append(classe(Balcao(chave, mundo.usuario(chave)), self.ctx))

    def _agente(self, chave):
        return next((a for a in self.agentes if a.balcao.chave == chave), None)

    def _entregar_chegadas(self, dia):
        for caso in self.casos:
            if caso.data_chegada == dia:
                agente = self._agente(caso.destinatario)
                if agente is None or agente.nome == "ociosa" and caso.fluxo == "processo":
                    # Quem recebe e não tem política (ex.: credor, recepção): vai para contas a pagar.
                    agente = next(a for a in self.agentes if a.nome == "contas_a_pagar")
                agente.caixa_postal.append(caso)

    def _registrar(self, rodada: Rodada, dia, agente, resultado: Resultado):
        resposta = resultado.resposta
        caso = resultado.dados.get("caso") or self.ctx.caso_do_processo.get(
            int(resultado.ref.split(":")[1]) if resultado.ref.startswith("processo:") else -1, "")
        rodada.registros.append(Registro(
            dia=str(dia), agente=agente.balcao.chave, papel=agente.nome, acao=resultado.acao, ref=resultado.ref,
            caso=caso, ok=resultado.ok, estado_antes=resultado.estado_antes, estado_depois=resultado.estado_depois,
            resposta=resposta.resumo() if resposta else "", mensagens=list(resposta.mensagens) if resposta else [],
            erro_servidor=resposta.erro_servidor if resposta else "", sem_tela=resposta.sem_tela if resposta else "",
            observacao=resultado.observacao, dados={k: v for k, v in resultado.dados.items() if k != "caso"},
        ))

    def _processos_dos_casos(self):
        ids = [pk for pks in self.ctx.processos_do_caso.values() for pk in pks]
        return list(Processo.objects.filter(pk__in=ids))

    def _tudo_terminado(self) -> bool:
        casos_processo = [c for c in self.casos if c.fluxo == "processo"]
        if any(c.id not in self.ctx.processos_do_caso for c in casos_processo):
            return False
        return all(p.estado_def.final for p in self._processos_dos_casos())

    def executar(self) -> Rodada:
        rodada = Rodada(casos=self.casos, contexto=self.ctx)
        inicio = min(c.data_chegada for c in self.casos)
        ultima_chegada = max(c.data_chegada for c in self.casos)
        parados = 0
        for dia in _dias_uteis(inicio):
            if len(rodada.dias) >= self.max_dias:
                rodada.motivo_parada = f"limite de {self.max_dias} dias úteis"
                break
            self.ctx.dia = dia
            rodada.dias.append(dia)
            self._entregar_chegadas(dia)
            mudou = False
            for agente in self.agentes:
                for resultado in agente.trabalhar():
                    self._registrar(rodada, dia, agente, resultado)
                    mudou |= resultado.mudou_estado or resultado.acao == "criar_processo"
            if dia >= ultima_chegada and self._tudo_terminado():
                rodada.motivo_parada = "todos os processos dos casos chegaram a um estado final"
                break
            parados = 0 if mudou else parados + 1
            if dia >= ultima_chegada and parados >= self.dias_sem_progresso:
                rodada.motivo_parada = f"{parados} dias úteis seguidos sem nenhuma mudança (travamento)"
                break
        rodada.diagnosticos = self.diagnosticar(rodada)
        return rodada

    # ----------------------------------------------------------- travamento
    def diagnosticar(self, rodada: Rodada) -> list[dict]:
        """Para cada processo não finalizado: o que sai do estado, quem poderia agir e o que bloqueia."""
        diagnosticos = []
        for processo in self._processos_dos_casos():
            if processo.estado_def.final:
                continue
            wf = get_workflow(processo)
            saidas = []
            for t in wf.definicao.transicoes_de(processo.estado):
                if t.automatica:
                    continue
                quem = [a.balcao.chave for a in self.agentes if wf.usuario_tem_papel(a.balcao.usuario, t.papel)]
                try:
                    bloqueios = wf.verificar(processo, t.codigo)
                except Exception as exc:  # noqa: BLE001
                    bloqueios = [str(exc)]
                saidas.append({"transicao": t.codigo, "acao": t.acao, "papel": t.papel, "quem_pode": quem,
                               "bloqueios": bloqueios, "tela_mapeada": t.acao in Balcao.ACOES_MAPEADAS})
            ultimas_falhas = [r for r in rodada.registros if r.ref == f"processo:{processo.pk}" and not r.ok][-3:]
            notas_sem_ateste = [
                {"nota": n.numero_nota_fiscal,
                 "fiscal": getattr(getattr(n, "liquidacao", None), "fiscal_contrato", None) and
                 n.liquidacao.fiscal_contrato.username}
                for n in processo.notas_fiscais.filter(atestada=False)
            ]
            diagnosticos.append({
                "ref": f"processo:{processo.pk}", "caso": self.ctx.caso_do_processo.get(processo.pk, ""),
                "estado": processo.estado, "rotulo": processo.rotulo_estado, "saidas": saidas,
                "notas_sem_ateste": notas_sem_ateste,
                "ultimas_falhas": [f"{r.dia} {r.agente} {r.acao}: {r.resposta or r.observacao}" for r in ultimas_falhas],
            })
        for caso in self.casos:
            if caso.fluxo == "processo" and caso.id not in self.ctx.processos_do_caso:
                diagnosticos.append({"ref": "", "caso": caso.id, "estado": "(sem processo)",
                                     "rotulo": "o caso não virou processo", "saidas": [], "notas_sem_ateste": [],
                                     "ultimas_falhas": []})
        return diagnosticos


def gravar_trace(rodada: Rodada, caminho):
    with open(caminho, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r.__dict__, ensure_ascii=False, default=str) + "\n" for r in rodada.registros)
