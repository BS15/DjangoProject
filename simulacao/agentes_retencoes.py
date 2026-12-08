"""Agente Claude do operador de retenções: agrupa, registra o recolhimento e gera o lote da EFD-Reinf.

Mesma regra dos outros agentes: cada ferramenta só faz o que a tela da pessoa oferece (painel de impostos,
revisão do agrupamento, modal de guia e comprovante, painel da EFD-Reinf), pelas views reais.
A guia e o comprovante são gerados pelo "mundo" (o agente emite a guia e o banco a paga).
"""

from __future__ import annotations

import datetime as dt
import re

from apps.retencoes.models import DocumentoPagamentoImposto, RetencaoImposto

from .agentes import Kit, _rs
from .documentos import pdf_do_documento
from .politicas_retencoes import (
    configuracao,
    guia_do_codigo,
    inicio_do_mes,
    mes_seguinte,
    prazo_do_recolhimento,
    rotulo_competencia,
    rotulo_recolhimento,
)


def _texto_xml(xml: str) -> str:
    """Resumo legível de um evento: CNPJs, notas, naturezas e valores (o operador confere antes de enviar)."""
    campos = ("cnpjPrestador", "nrNF", "dtEmiNF", "vrBruto", "vrBaseRet", "vrRet", "natRend", "perApur")
    partes = []
    for campo in campos:
        valores = re.findall(rf"<{campo}>([^<]*)</{campo}>", xml)
        if valores:
            partes.append(f"{campo}={','.join(valores)}")
    return "; ".join(partes)


class KitOperadorRetencoes(Kit):
    papel = "operador_retencoes"
    cabecalho = "Retenções e recolhimentos aguardando você:"

    def funcoes(self):
        return [self.ver_retencoes, self.ver_recolhimentos, self.agrupar_retencoes, self.registrar_recolhimento,
                self.gerar_lote_reinf, self.registrar_observacao]

    # -------------------------------------------------------------- apoio
    def _caso(self, ref: str) -> str:
        if ref.startswith("processo:"):
            return self.ctx.caso_do_processo.get(int(ref.split(":")[1]), "")
        if ref.startswith("retencao:"):
            r = RetencaoImposto.objects.filter(pk=int(ref.split(":")[1])).select_related("nota_fiscal").first()
            return self.ctx.caso_do_processo.get(r.nota_fiscal.processo_id, "") if r else ""
        if ref.startswith("recolhimento:"):
            rec = DocumentoPagamentoImposto.objects.filter(pk=int(ref.split(":")[1])).first()
            return rotulo_recolhimento(rec) if rec else ""
        return "REINF" if ref.startswith("reinf:") else ""

    def _agrupaveis(self):
        return self.balcao.retencoes_agrupaveis_na_tela()

    def _recolhimentos_a_registrar(self):
        return [r for r in self.balcao.recolhimentos_na_tela()
                if not r.guia_e_comprovante_anexados and r.processo_recolhimento
                and r.processo_recolhimento.estado == "lancado_aguardando_comprovante"]

    def _competencias_sem_lote(self):
        hoje = self.ctx.dia
        comps = sorted(set(RetencaoImposto.objects.filter(
            competencia__lt=inicio_do_mes(hoje), codigo__serie_reinf__in=["S2000", "S4000"],
        ).values_list("competencia", flat=True)))
        return [c for c in comps if c.strftime("%Y-%m") not in self.ctx.lotes_reinf]

    def refs_visiveis(self):
        return set()

    def pendencias(self):
        hoje = self.ctx.dia
        linhas = []
        fechadas = [r for r in self._agrupaveis() if r.competencia and r.competencia < inicio_do_mes(hoje)]
        abertas = [r for r in self._agrupaveis() if not r.competencia or r.competencia >= inicio_do_mes(hoje)]
        if fechadas:
            linhas.append((f"agrupar@{','.join(str(r.pk) for r in fechadas)}",
                           f"{len(fechadas)} retenção(ões) A RETER de competência já encerrada"))
        if abertas and hoje.day >= 25:  # fim do mês: o setor dá uma olhada no que vem por aí
            linhas.append((f"conferir@{','.join(str(r.pk) for r in abertas)}",
                           f"{len(abertas)} retenção(ões) A RETER do mês corrente ou sem competência"))
        for rec in self._recolhimentos_a_registrar():
            linhas.append((f"recolhimento:{rec.pk}@{rec.processo_recolhimento.estado}",
                           (f"recolhimento:{rec.pk} {rotulo_recolhimento(rec)[4:]}: guia paga pelo banco "
                            f"(processo:{rec.processo_recolhimento_id}), falta anexar guia e comprovante")))
        dia_geracao = int(configuracao(self.ctx).get("reinf_gera_a_partir_do_dia", 10))
        for comp in self._competencias_sem_lote():
            pendentes = DocumentoPagamentoImposto.objects.filter(competencia=comp).exclude(
                guia__isnull=False, comprovante__isnull=False).exists()
            if pendentes and hoje < mes_seguinte(comp).replace(day=dia_geracao):
                continue
            linhas.append((f"reinf:{comp:%Y-%m}@{hoje:%Y-%m-%d}" if not pendentes else f"reinf:{comp:%Y-%m}@aberta",
                           f"EFD-Reinf {rotulo_competencia(comp)}: lote ainda não gerado"))
        return linhas

    # --------------------------------------------------------- ferramentas
    def ver_retencoes(self) -> str:
        """Painel de impostos (visão individual): retenções A RETER que você pode agrupar."""
        linhas = []
        for r in self._agrupaveis():
            p = r.nota_fiscal.processo
            linhas.append(
                f"- retencao:{r.pk} · código {r.codigo.codigo} · competência {rotulo_competencia(r.competencia)} · "
                f"base {_rs(r.rendimento_tributavel)} · retido {_rs(r.valor)} · NF {r.nota_fiscal.numero_nota_fiscal} "
                f"de {r.nota_fiscal.nome_emitente} (emissão {r.nota_fiscal.data_emissao:%d/%m/%Y}) · "
                f"processo de origem #{p.pk} {p.rotulo_estado}"
                + (f", pago em {p.data_pagamento}" if p.data_pagamento else ""))
        return "\n".join(linhas) or "Nenhuma retenção A RETER no painel."

    def ver_recolhimentos(self) -> str:
        """Painel de impostos (visão Recolhimentos): um por código × competência, com o processo de pagamento."""
        linhas = []
        for rec in self.balcao.recolhimentos_na_tela():
            p = rec.processo_recolhimento
            prazo = prazo_do_recolhimento(self.ctx, rec.codigo_imposto.codigo, rec.competencia)
            linhas.append(
                f"- recolhimento:{rec.pk} · {rec.codigo_imposto.codigo} {rotulo_competencia(rec.competencia)} · "
                f"processo:{p.pk} {p.rotulo_estado} · {_rs(p.valor_liquido)} · guia "
                f"{'sim' if rec.guia_id else 'não'} / comprovante {'sim' if rec.comprovante_id else 'não'}"
                + (f" · vencimento da guia (calendário do setor) {prazo:%d/%m/%Y}" if prazo else ""))
        return "\n".join(linhas) or "Nenhum recolhimento gerado."

    def agrupar_retencoes(self, retencoes: list[int]) -> str:
        """Marca retenções no painel e confirma o agrupamento: o GeCap cria (ou completa) um processo de
        recolhimento por código × competência.

        Args:
            retencoes: Números das retenções (retencao:<número>) a agrupar.
        """
        visiveis = {r.pk: r for r in self._agrupaveis()}
        fora = [n for n in retencoes if int(n) not in visiveis]
        if fora:
            return f"Retenções fora do painel de agrupáveis: {fora}"
        resultado = self.balcao.agrupar_retencoes([visiveis[int(n)] for n in retencoes])
        for pk in resultado.dados.get("agrupadas", []):
            self.ctx.vincular_recolhimento(RetencaoImposto.objects.select_related("codigo", "nota_fiscal").get(pk=pk))
        for n in retencoes:
            if int(n) not in resultado.dados.get("agrupadas", []):
                self.ctx.retencoes_recusadas[int(n)] = resultado.resposta.resumo() if resultado.resposta else ""
        resultado.dados["caso"] = "RET"
        self.decididos.add("agrupar")
        return self._acao(resultado, "agrupar")

    def registrar_recolhimento(self, recolhimento: int) -> str:
        """Emite a guia (DARF/DAM) do recolhimento, que o banco já pagou, e anexa guia + comprovante.

        Args:
            recolhimento: Número do recolhimento (recolhimento:<número>).
        """
        rec = next((r for r in self.balcao.recolhimentos_na_tela() if r.pk == int(recolhimento)), None)
        if rec is None:
            return f"recolhimento:{recolhimento} não aparece no painel."
        p = rec.processo_recolhimento
        if p.estado != "lancado_aguardando_comprovante":
            return (f"O banco ainda não pagou a guia do recolhimento:{recolhimento} (processo:{p.pk} está "
                    f"{p.rotulo_estado}); não há comprovante para anexar.")
        codigo = rec.codigo_imposto.codigo
        prazo = prazo_do_recolhimento(self.ctx, codigo, rec.competencia)
        caso = rotulo_recolhimento(rec)
        if prazo and self.ctx.dia > prazo:
            self.ctx.achado("recolhimento_em_atraso",
                            f"{caso}: guia paga em {self.ctx.dia:%d/%m/%Y}, vencimento {prazo:%d/%m/%Y}",
                            caso, f"processo:{p.pk}", self.balcao.chave)
        guia = pdf_do_documento(guia_do_codigo(self.ctx, codigo), {
            "codigo_receita": codigo, "competencia": rotulo_competencia(rec.competencia),
            "valor": float(p.valor_liquido), "vencimento": prazo or "—"}, caso)
        comprovante = pdf_do_documento("Comprovante de pagamento", {
            "favorecido": guia_do_codigo(self.ctx, codigo), "valor": float(p.valor_liquido), "data": self.ctx.dia},
            caso)
        resultado = self.balcao.registrar_recolhimento(rec, guia=guia, comprovante=comprovante)
        resultado.dados["caso"] = caso
        return self._acao(resultado, f"recolhimento:{rec.pk}")

    def gerar_lote_reinf(self, competencia: str) -> str:
        """Painel da EFD-Reinf → "Gerar Lote XML" da competência. Mostra o que cada evento traz.

        Args:
            competencia: MM/AAAA (ex.: 01/2027).
        """
        mes, _, ano = competencia.strip().partition("/")
        mes, ano = int(mes), int(ano)
        resultado, xmls = self.balcao.gerar_lote_reinf(mes, ano)
        chave = f"{ano}-{mes:02d}"
        resultado.dados["caso"] = "REINF"
        if xmls:
            limite = int(configuracao(self.ctx).get("reinf_ate_o_dia", 15))
            self.ctx.lotes_reinf[chave] = {"dia": str(self.ctx.dia), "xmls": xmls, "por": self.balcao.chave,
                                           "no_prazo": self.ctx.dia <= mes_seguinte(dt.date(ano, mes, 1)).replace(
                                               day=limite)}
        texto = self._acao(resultado, f"reinf:{chave}")
        detalhes = [f"- {nome.split('/')[-1]}: {_texto_xml(xml)}" for nome, xml in sorted(xmls.items())
                    if "CNPJ" in nome]
        return "\n".join([texto, *detalhes])


def trabalho_por_kit(politica, kit_cls):
    from .agentes import executar

    return executar(politica, kit_cls(politica))
