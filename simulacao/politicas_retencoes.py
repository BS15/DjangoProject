"""Política determinística do operador de retenções e rotina da EFD-Reinf do contador (Fase 0).

O operador de retenções faz o óbvio, sem julgamento: no mês seguinte à competência, agrupa tudo o que
o painel de impostos oferece; quando o banco paga a guia (processo de recolhimento lançado), anexa
guia e comprovante; depois que os recolhimentos da competência fecham (ou no dia configurado), gera o
lote da EFD-Reinf. O contador transmite o lote. Assim se mede o que o próprio GeCap barra.

Prazos, guias e dia da Reinf vêm do acervo (``parametros.recolhimento_de_retencoes``): são regras do
órgão simulado, não do código.
"""

from __future__ import annotations

import calendar
import datetime as dt

from apps.retencoes.models import DocumentoPagamentoImposto, RetencaoImposto

from .balcao import Resultado
from .balcao_retencoes import ref_recolhimento
from .documentos import pdf_do_documento


def inicio_do_mes(dia: dt.date) -> dt.date:
    return dia.replace(day=1)


def mes_seguinte(competencia: dt.date) -> dt.date:
    return (competencia.replace(day=28) + dt.timedelta(days=4)).replace(day=1)


def rotulo_competencia(competencia: dt.date | None) -> str:
    return competencia.strftime("%m/%Y") if competencia else "sem competência"


def configuracao(ctx) -> dict:
    return ctx.acervo.parametros.get("recolhimento_de_retencoes") or {}


def prazo_do_recolhimento(ctx, codigo: str, competencia: dt.date) -> dt.date | None:
    """Vencimento da guia: dia N do mês seguinte à competência; dia útil anterior se cair em fim de semana."""
    prazos = configuracao(ctx).get("prazos") or {}
    regra = prazos.get(str(codigo))
    if regra is None:
        return None
    dia = regra.get("dia") if isinstance(regra, dict) else regra
    seguinte = mes_seguinte(competencia)
    data = seguinte.replace(day=min(int(dia), calendar.monthrange(seguinte.year, seguinte.month)[1]))
    while data.weekday() >= 5:
        data -= dt.timedelta(days=1)
    return data


def guia_do_codigo(ctx, codigo: str) -> str:
    regra = (configuracao(ctx).get("prazos") or {}).get(str(codigo))
    return (regra.get("guia") if isinstance(regra, dict) else None) or "Guia de recolhimento"


def rotulo_recolhimento(recolhimento) -> str:
    return f"RET {recolhimento.codigo_imposto.codigo} {rotulo_competencia(recolhimento.competencia)}"


class TrabalhoDeRetencoes:
    """Mixin da política do operador de retenções (precisa de ``self.balcao`` e ``self.ctx``)."""

    def tratar_retencoes(self) -> list[Resultado]:
        resultados = []
        resultados += self._agrupar_meses_fechados()
        resultados += self._registrar_recolhimentos_pagos()
        resultados += self._gerar_reinf()
        return resultados

    # ---------------------------------------------------------- agrupamento
    def _agrupar_meses_fechados(self) -> list[Resultado]:
        hoje = self.ctx.dia
        candidatas = [r for r in self.balcao.retencoes_agrupaveis_na_tela()
                      if r.competencia and r.competencia < inicio_do_mes(hoje)]
        # A mesma recusa todo dia não é trabalho novo: só tenta de novo o que ainda não foi recusado.
        recusadas = self.ctx.retencoes_recusadas
        novas = [r for r in candidatas if r.pk not in recusadas]
        if not novas:
            return []
        resultado = self.balcao.agrupar_retencoes(novas)
        agrupadas = set(resultado.dados.get("agrupadas", []))
        for retencao in novas:
            if retencao.pk not in agrupadas:
                recusadas[retencao.pk] = " ".join(t for _, t in resultado.resposta.mensagens) if resultado.resposta \
                    else resultado.observacao
        for retencao in RetencaoImposto.objects.filter(pk__in=agrupadas).select_related("codigo"):
            self.ctx.vincular_recolhimento(retencao)
        resultado.dados["caso"] = "RET"
        return [resultado]

    # ------------------------------------------------- guia e comprovante
    def _registrar_recolhimentos_pagos(self) -> list[Resultado]:
        resultados = []
        desvio = (configuracao(self.ctx).get("desvios_do_operador") or {})
        for recolhimento in self.balcao.recolhimentos_na_tela():
            processo = recolhimento.processo_recolhimento
            if recolhimento.guia_e_comprovante_anexados or processo is None:
                continue
            # Só depois que o banco pagou a guia (processo lançado): antes disso não há comprovante.
            if processo.estado != "lancado_aguardando_comprovante":
                continue
            codigo = recolhimento.codigo_imposto.codigo
            prazo = prazo_do_recolhimento(self.ctx, codigo, recolhimento.competencia)
            caso = rotulo_recolhimento(recolhimento)
            campos = {"codigo_receita": codigo, "competencia": rotulo_competencia(recolhimento.competencia),
                      "valor": float(processo.valor_liquido), "vencimento": prazo or "—",
                      "contribuinte": self.ctx.acervo.orgao.get("nome", "Órgão")}
            guia = pdf_do_documento(guia_do_codigo(self.ctx, codigo), campos, caso)
            comprovante = pdf_do_documento("Comprovante de pagamento", {
                "favorecido": guia_do_codigo(self.ctx, codigo), "valor": float(processo.valor_liquido),
                "data": self.ctx.dia}, caso)
            if desvio.get("anexar_guia_sem_comprovante") and not self.ctx.desvios_feitos.get("sem_comprovante"):
                self.ctx.desvios_feitos["sem_comprovante"] = ref_recolhimento(recolhimento)
                r = self.balcao.registrar_recolhimento(recolhimento, guia=guia, comprovante=None)
                r.dados["caso"] = caso
                r.dados["desvio"] = "anexar_guia_sem_comprovante"
                resultados.append(r)
                continue  # tenta do jeito certo no próximo expediente
            if prazo and self.ctx.dia > prazo:
                self.ctx.achado("recolhimento_em_atraso",
                                f"{caso}: guia paga em {self.ctx.dia:%d/%m/%Y}, vencimento {prazo:%d/%m/%Y}. "
                                "O processo de recolhimento não tem vencimento no GeCap e nada avisou do atraso "
                                "(guia sem multa e juros)", caso, f"processo:{processo.pk}", self.balcao.chave)
            r = self.balcao.registrar_recolhimento(recolhimento, guia=guia, comprovante=comprovante)
            r.dados["caso"] = caso
            resultados.append(r)
        return resultados

    # ----------------------------------------------------------- EFD-Reinf
    def _competencias_com_retencao(self) -> list[dt.date]:
        return sorted(set(RetencaoImposto.objects.filter(
            competencia__isnull=False, codigo__serie_reinf__in=["S2000", "S4000"],
        ).values_list("competencia", flat=True)))

    def _gerar_reinf(self) -> list[Resultado]:
        hoje = self.ctx.dia
        dia_limite = int(configuracao(self.ctx).get("reinf_ate_o_dia", 15))
        dia_geracao = int(configuracao(self.ctx).get("reinf_gera_a_partir_do_dia", 10))
        resultados = []
        for competencia in self._competencias_com_retencao():
            chave = competencia.strftime("%Y-%m")
            if competencia >= inicio_do_mes(hoje) or chave in self.ctx.lotes_reinf:
                continue
            seguinte = mes_seguinte(competencia)
            pendentes = DocumentoPagamentoImposto.objects.filter(
                competencia=competencia, codigo_imposto__serie_reinf__in=["S2000", "S4000"],
            ).exclude(guia__isnull=False, comprovante__isnull=False).exists()
            if hoje < seguinte.replace(day=dia_geracao) and pendentes:
                continue
            if self.ctx.tentativas_reinf.get(chave) == hoje:
                continue
            self.ctx.tentativas_reinf[chave] = hoje
            resultado, xmls = self.balcao.gerar_lote_reinf(competencia.month, competencia.year)
            resultado.dados["caso"] = "REINF"
            if xmls:
                self.ctx.lotes_reinf[chave] = {"dia": str(hoje), "xmls": xmls, "por": self.balcao.chave,
                                               "no_prazo": hoje <= seguinte.replace(day=dia_limite)}
            resultados.append(resultado)
        return resultados


class RotinaReinfDoContador:
    """O contador transmite o lote da EFD-Reinf gerado pelo operador de retenções (decisão D9)."""

    def transmitir_reinf(self) -> list[Resultado]:
        resultados = []
        for chave in sorted(self.ctx.lotes_reinf):
            if chave in self.ctx.reinf_transmitido:
                continue
            self.ctx.reinf_transmitido[chave] = str(self.ctx.dia)
            ano, mes = (int(x) for x in chave.split("-"))
            r = self.balcao.transmitir_reinf(mes, ano)
            r.dados["caso"] = "REINF"
            if not r.ok:
                self.ctx.lotes_reinf[chave]["transmissao"] = r.resposta.resumo() if r.resposta else r.observacao
            resultados.append(r)
        return resultados
