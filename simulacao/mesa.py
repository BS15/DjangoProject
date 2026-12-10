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
from apps.suprimentos.models import PrestacaoContasSuprimento, SuprimentoDeFundos
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import (
    Diaria,
    PrestacaoContasDiaria,
    ReembolsoCombustivel,
)
from commons.workflow.api import get_workflow

from .balcao import Balcao, Resultado
from .balcao_verbas import ACOES_VERBAS_MAPEADAS, objeto_da_ref, ref_de
from .carga import Acervo, Caso
from .ia import ParadaDaIA
from .politicas import POLITICAS, Contexto, politica_para
from .progresso import NULO
from .relogio import no_dia
from .semente import Mundo

# Ações que fazem o trabalho andar sem mudar o estado de nada (criação, anexos, despesas, cálculo).
ACOES_DE_PROGRESSO = {"criar_processo", "gerar_lote_reinf", "cadastrar_diaria", "pedir_reembolso", "conceder_suprimento",
                      "lancar_despesa", "anexar_comprovantes", "informar_calculo", "anexar_documento"}


def _datas_agendadas(caso: Caso) -> list[dt.date]:
    datas = [caso.data_chegada]
    depois = caso.dados.get("depois_da_viagem") or {}
    if depois.get("data"):
        datas.append(depois["data"])
    datas += [d.get("campos", {}).get("data") for d in caso.dados.get("despesas_do_suprido", [])
              if d.get("campos", {}).get("data")]
    datas += [e["data"] for e in caso.dados.get("eventos", []) if e.get("data")]
    fim = ((caso.dados.get("concessao") or {}).get("periodo_aplicacao") or {}).get("fim")
    if fim:
        datas.append(fim + dt.timedelta(days=1))
    return datas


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
    # Chegadas e eventos do mundo como a mesa os entregou (vão para cena.json, lido pelo visualizador).
    entregas: list[dict] = field(default_factory=list)


def _dias_uteis(inicio: dt.date):
    dia = inicio
    while True:
        if dia.weekday() < 5:
            yield dia
        dia += dt.timedelta(days=1)


class Mesa:
    def __init__(self, acervo: Acervo, mundo: Mundo, casos: list[Caso], *, max_dias=60, dias_sem_progresso=4,
                 ia=None, progresso=None):
        self.progresso = progresso or NULO
        self.acervo = acervo
        self.mundo = mundo
        self.casos = casos
        self.max_dias = max_dias
        self.dias_sem_progresso = dias_sem_progresso
        self.ctx = Contexto(acervo, mundo)
        self.ctx.ia = ia
        self._entregues: set[str] = set()
        self.entregas: list[dict] = []
        self.agentes = []
        for chave, pessoa in acervo.pessoas.items():
            classe = POLITICAS[politica_para(pessoa)]
            self.agentes.append(classe(Balcao(chave, mundo.usuario(chave)), self.ctx))

    def _agente(self, chave):
        return next((a for a in self.agentes if a.balcao.chave == chave), None)

    def _entregar_eventos(self, dia):
        """Acontecimentos do mundo depois da chegada (ex.: o credor cancela a NF): vão ao contas a pagar."""
        for caso in self.casos:
            for i, evento in enumerate(caso.dados.get("eventos", [])):
                chave = f"{caso.id}#evento{i}"
                if evento.get("data") and evento["data"] <= dia and chave not in self._entregues:
                    self._entregues.add(chave)
                    agente = self._agente(evento.get("para")) or next(
                        a for a in self.agentes if a.nome == "contas_a_pagar")
                    agente.eventos.append((caso, evento))
                    self._anotar_entrega(dia, "evento", caso, agente.balcao.chave, de=evento.get("de", ""),
                                         evento=evento.get("tipo", ""),
                                         mensagem=evento.get("mensagem") or evento.get("descricao") or "")
                    self.progresso.aviso(f"{caso.id}: {evento.get('tipo')} ({evento.get('de', '')}) → "
                                         f"{agente.balcao.chave}")

    def _entregar_chegadas(self, dia):
        self._entregar_eventos(dia)
        for caso in self.casos:
            # Chegada em fim de semana ou feriado entra no próximo dia útil.
            if caso.data_chegada <= dia and caso.id not in self._entregues:
                self._entregues.add(caso.id)
                if caso.fluxo == "verbas":
                    # Diária: quem pede é o próprio servidor (ou a secretaria por ele); sem persona, o beneficiário.
                    agente = self._agente(caso.chegada.get("de")) or self._agente(caso.dados.get("beneficiario"))
                    if agente is not None:
                        agente.caixa_postal.append(caso)
                        self.progresso.chegada(caso, agente.balcao.chave)
                        self._anotar_chegada(dia, caso, agente.balcao.chave)
                        continue
                agente = self._agente(caso.destinatario)
                if agente is None or agente.nome == "ociosa" and caso.fluxo == "processo":
                    # Quem recebe e não tem política (ex.: credor, recepção): vai para contas a pagar.
                    agente = next(a for a in self.agentes if a.nome == "contas_a_pagar")
                agente.caixa_postal.append(caso)
                self.progresso.chegada(caso, agente.balcao.chave)
                self._anotar_chegada(dia, caso, agente.balcao.chave)

    def _anotar_chegada(self, dia, caso: Caso, para: str):
        self._anotar_entrega(dia, "chegada", caso, para, canal=caso.chegada.get("canal", ""),
                             de=caso.chegada.get("de", ""), mensagem=caso.chegada.get("mensagem", ""))

    def _anotar_entrega(self, dia, tipo: str, caso: Caso, para: str, **extra):
        """Registra a entrega como aconteceu: ``para`` é quem de fato recebeu (depois dos redirecionamentos)."""
        self.entregas.append({"ordem": len(self.entregas), "dia": str(dia), "tipo": tipo, "caso": caso.id,
                              "para": para, **{k: str(v) for k, v in extra.items() if v}})

    def _registrar(self, rodada: Rodada, dia, agente, resultado: Resultado):
        resposta = resultado.resposta
        caso = resultado.dados.get("caso") or self.ctx.caso_da_ref.get(resultado.ref) or self.ctx.caso_do_processo.get(
            int(resultado.ref.split(":")[1]) if resultado.ref.startswith("processo:") else -1, "")
        rodada.registros.append(Registro(
            dia=str(dia), agente=agente.balcao.chave, papel=agente.nome, acao=resultado.acao, ref=resultado.ref,
            caso=caso, ok=resultado.ok, estado_antes=resultado.estado_antes, estado_depois=resultado.estado_depois,
            resposta=resposta.resumo() if resposta else "", mensagens=list(resposta.mensagens) if resposta else [],
            erro_servidor=resposta.erro_servidor if resposta else "", sem_tela=resposta.sem_tela if resposta else "",
            observacao=resultado.observacao, dados={k: v for k, v in resultado.dados.items() if k != "caso"},
        ))
        self.progresso.resultado(agente.nome, agente.balcao.chave, resultado, caso)

    def _processos_dos_casos(self):
        """Processos dos casos e os de recolhimento que recolhem retenções das notas deles."""
        ids = [pk for pks in self.ctx.processos_do_caso.values() for pk in pks]
        return list(Processo.objects.filter(pk__in=ids)) + list(
            Processo.objects.filter(impostos_recolhidos__nota_fiscal__processo__in=ids).exclude(pk__in=ids).distinct())

    def _retencoes_dos_casos(self):
        from apps.retencoes.models import RetencaoImposto

        ids = [pk for pks in self.ctx.processos_do_caso.values() for pk in pks]
        return list(RetencaoImposto.objects.filter(nota_fiscal__processo__in=ids).select_related(
            "codigo", "nota_fiscal__processo"))

    def _esperando_o_mes(self, dia) -> bool:
        """Retenção de competência ainda aberta (o operador só agrupa no mês seguinte) ou competência já fechada
        cujo lote da EFD-Reinf ainda não saiu (sai até o dia configurado): os dias parados são espera."""
        from .politicas_retencoes import configuracao, inicio_do_mes, mes_seguinte

        inicio = inicio_do_mes(dia)
        retencoes = self._retencoes_dos_casos()
        if any(r.competencia and r.competencia >= inicio and not r.estado_def.final for r in retencoes):
            return True
        limite = int(configuracao(self.ctx).get("reinf_ate_o_dia", 15))
        competencias = {r.competencia for r in retencoes
                        if r.competencia and r.codigo.serie_reinf in ("S2000", "S4000")}
        return any(c < inicio and c.strftime("%Y-%m") not in self.ctx.lotes_reinf
                   and dia <= mes_seguinte(c).replace(day=limite) for c in competencias)

    def _objetos_dos_casos(self):
        """Verbas e suprimentos tramitados pelos casos (além dos processos)."""
        return [objeto_da_ref(ref) for refs in self.ctx.refs_do_caso.values() for ref in refs]

    @staticmethod
    def _objeto_terminado(obj) -> bool:
        """Final no workflow; diária paga só termina com a prestação aceita; reembolso termina pago."""
        if obj.estado_def.final:
            return True
        if isinstance(obj, SuprimentoDeFundos):
            return obj.estado == "encerrado"
        if isinstance(obj, Diaria) and obj.estado == EstadoVerba.PAGA:
            prestacao = PrestacaoContasDiaria.objects.filter(diaria=obj).first()
            return prestacao is None or prestacao.estado == PrestacaoContasDiaria.ESTADO_ACEITA
        return isinstance(obj, ReembolsoCombustivel) and obj.estado == EstadoVerba.PAGA

    def _tudo_terminado(self) -> bool:
        for caso in self.casos:
            if caso.id in self.ctx.expedientes_descartados:
                continue
            sem_nada = (caso.id not in self.ctx.processos_do_caso if caso.fluxo == "processo"
                        else caso.id not in self.ctx.refs_do_caso)
            if sem_nada:
                return False
            if caso.fluxo != "processo" and caso.id not in self.ctx.refs_do_caso:
                return False
        return (all(p.estado_def.final for p in self._processos_dos_casos())
                and all(self._objeto_terminado(o) for o in self._objetos_dos_casos())
                and all(self._retencao_terminada(r) for r in self._retencoes_dos_casos())
                and not self._esperando_o_mes(self.ctx.dia))

    @staticmethod
    def _retencao_terminada(retencao) -> bool:
        """Recolhida, ou de processo que terminou sem pagamento (não há o que recolher)."""
        processo = retencao.nota_fiscal.processo
        return retencao.estado_def.final or (processo.estado_def.final and not processo.estado_def.selado)

    def executar(self) -> Rodada:
        rodada = Rodada(casos=self.casos, contexto=self.ctx, entregas=self.entregas)
        inicio = min(c.data_chegada for c in self.casos)
        # Último acontecimento agendado nos casos (chegada, volta da viagem, despesa, fim do período):
        # antes dele, dias parados são espera, não travamento.
        ultima_chegada = max(d for c in self.casos for d in _datas_agendadas(c))
        parados = 0
        self.progresso.rodada(self.casos, self.max_dias)
        try:
            for dia in _dias_uteis(inicio):
                if len(rodada.dias) >= self.max_dias:
                    rodada.motivo_parada = f"limite de {self.max_dias} dias úteis"
                    break
                self.ctx.dia = dia
                rodada.dias.append(dia)
                self.progresso.dia(dia, len(rodada.dias), self.max_dias)
                mudou = False
                try:
                    with no_dia(dia):  # o sistema enxerga o dia simulado como "hoje"
                        self._entregar_chegadas(dia)
                        for agente in self.agentes:
                            for resultado in agente.rotinas_pessoais() + agente.trabalhar():
                                self._registrar(rodada, dia, agente, resultado)
                                mudou |= resultado.mudou_estado or (
                                    resultado.ok and resultado.acao in ACOES_DE_PROGRESSO)
                except ParadaDaIA as exc:
                    rodada.motivo_parada = f"agentes Claude: {exc}"
                    self.progresso.aviso(f"Agentes Claude parados ({exc}): escrevendo o relatório parcial")
                    break
                if dia >= ultima_chegada and self._tudo_terminado():
                    rodada.motivo_parada = "todos os processos dos casos chegaram a um estado final"
                    break
                parados = 0 if mudou or self._esperando_o_mes(dia) else parados + 1
                if dia >= ultima_chegada and parados >= self.dias_sem_progresso:
                    rodada.motivo_parada = f"{parados} dias úteis seguidos sem nenhuma mudança (travamento)"
                    break
        except KeyboardInterrupt:
            # Ctrl+C: para a mesa e segue para o relatório parcial (um segundo Ctrl+C sai sem relatório).
            rodada.motivo_parada = "interrompida pelo usuário (Ctrl+C); resultado parcial"
            self.progresso.aviso("Ctrl+C: parando a mesa e escrevendo o relatório parcial "
                                 "(Ctrl+C de novo sai sem relatório)")
        # O diagnóstico avalia as guardas de prazo no último dia simulado, não na data real.
        if rodada.dias:
            with no_dia(rodada.dias[-1]):
                rodada.diagnosticos = self.diagnosticar(rodada)
        else:
            rodada.diagnosticos = self.diagnosticar(rodada)
        return rodada

    # ----------------------------------------------------------- travamento
    def diagnosticar(self, rodada: Rodada) -> list[dict]:
        """Para cada processo não finalizado: o que sai do estado, quem poderia agir e o que bloqueia."""
        diagnosticos = []
        for processo in self._processos_dos_casos() + self._objetos_dos_casos():
            if processo.estado_def.final or self._objeto_terminado(processo):
                continue
            ref = ref_de(processo)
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
                               "bloqueios": bloqueios, "tela_mapeada": t.acao in (
                                   Balcao.ACOES_MAPEADAS if isinstance(processo, Processo) else ACOES_VERBAS_MAPEADAS)})
            ultimas_falhas = [r for r in rodada.registros if r.ref == ref and not r.ok][-3:]
            notas_sem_ateste = [
                {"nota": n.numero_nota_fiscal,
                 "fiscal": getattr(getattr(n, "liquidacao", None), "fiscal_contrato", None) and
                 n.liquidacao.fiscal_contrato.username}
                for n in processo.notas_fiscais.filter(atestada=False)
            ] if isinstance(processo, Processo) else []
            if isinstance(processo, Diaria) and processo.estado == EstadoVerba.PAGA:
                prestacao = PrestacaoContasDiaria.objects.filter(diaria=processo).first()
                if prestacao is not None:  # a diária está paga: o que falta é a prestação
                    processo, ref = prestacao, ref_de(prestacao)
                    wf = get_workflow(processo)
                    saidas = []
                    for t in wf.definicao.transicoes_de(processo.estado):
                        quem = [a.balcao.chave for a in self.agentes if wf.usuario_tem_papel(a.balcao.usuario, t.papel)]
                        saidas.append({"transicao": t.codigo, "acao": t.acao, "papel": t.papel, "quem_pode": quem,
                                       "bloqueios": wf.verificar(processo, t.codigo),
                                       "tela_mapeada": t.acao in ACOES_VERBAS_MAPEADAS})
            if isinstance(processo, SuprimentoDeFundos):
                prestacao = PrestacaoContasSuprimento.objects.filter(suprimento=processo).first()
                if prestacao is not None:  # o suprimento fica aberto até a prestação ser aprovada
                    suprimento, processo, ref = processo, prestacao, ref_de(prestacao)
                    wf = get_workflow(processo)
                    saidas = []
                    for t in wf.definicao.transicoes_de(processo.estado):
                        quem = [a.balcao.chave for a in self.agentes if wf.usuario_tem_papel(a.balcao.usuario, t.papel)]
                        saidas.append({"transicao": t.codigo, "acao": t.acao, "papel": t.papel, "quem_pode": quem,
                                       "bloqueios": wf.verificar(processo, t.codigo),
                                       "tela_mapeada": t.acao in ACOES_VERBAS_MAPEADAS})
                    ultimas_falhas = [r for r in rodada.registros
                                      if r.ref in (ref, ref_de(suprimento)) and not r.ok][-3:]
            caso_id = (self.ctx.caso_do_processo.get(processo.pk, "") if isinstance(processo, Processo)
                       else self.ctx.caso_da_ref.get(ref) or self.ctx.caso_da_ref.get(
                           ref_de(processo.diaria) if isinstance(processo, PrestacaoContasDiaria)
                           else ref_de(processo.suprimento) if isinstance(processo, PrestacaoContasSuprimento)
                           else "", ""))
            diagnosticos.append({
                "ref": ref, "caso": caso_id,
                "estado": processo.estado, "rotulo": processo.rotulo_estado, "saidas": saidas,
                "notas_sem_ateste": notas_sem_ateste,
                "ultimas_falhas": [f"{r.dia} {r.agente} {r.acao}: {r.resposta or r.observacao}" for r in ultimas_falhas],
            })
        for caso in self.casos:
            if caso.id in self.ctx.expedientes_descartados:
                continue
            sem_nada = (caso.id not in self.ctx.processos_do_caso if caso.fluxo == "processo"
                        else caso.id not in self.ctx.refs_do_caso)
            if sem_nada:
                diagnosticos.append({"ref": "", "caso": caso.id, "estado": "(sem processo)",
                                     "rotulo": "o caso não virou processo", "saidas": [], "notas_sem_ateste": [],
                                     "ultimas_falhas": []})
        return diagnosticos


def gravar_trace(rodada: Rodada, caminho):
    with open(caminho, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r.__dict__, ensure_ascii=False, default=str) + "\n" for r in rodada.registros)


def gravar_cena(rodada: Rodada, caminho):
    """cena.json: elenco, casos e entregas da rodada, para o visualizador (simulacao/visualizador/PLANO.md).

    Arquivo aditivo: nenhum outro artefato muda e o corretor não o lê."""
    if rodada.contexto is None:
        return
    acervo = rodada.contexto.acervo
    elenco = {chave: {"nome": p.get("nome", chave), "cargo": p.get("cargo", ""), "grupos": list(p.get("grupos") or []),
                      "politica": politica_para(p)} for chave, p in acervo.pessoas.items()}
    casos = {c.id: {"titulo": c.titulo, "fluxo": c.fluxo, "tipo_pagamento": c.tipo_pagamento} for c in rodada.casos}
    cena = {"versao": 1, "elenco": elenco, "casos": casos, "entregas": rodada.entregas}
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(cena, f, ensure_ascii=False, indent=1, default=str)


def gravar_conversas(rodada: Rodada, caminho):
    """agentes.jsonl: cada conversa de agente Claude (pedido, ferramentas chamadas, resposta, tokens, custo)."""
    import dataclasses

    ia = rodada.contexto.ia if rodada.contexto else None
    if not ia:
        return
    with open(caminho, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(dataclasses.asdict(c), ensure_ascii=False, default=str) + "\n" for c in ia.conversas)
