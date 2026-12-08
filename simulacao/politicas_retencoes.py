"""Política determinística do operador de retenções e rotina da EFD-Reinf do contador (Fase 0).

O operador de retenções faz o óbvio, sem julgamento: no mês seguinte à competência, agrupa tudo o que
o painel de impostos oferece; emite e anexa a guia (valor e vencimento; multa e juros se o prazo legal
já passou) para o processo de recolhimento poder ir para autorização; quando o banco paga a guia
(processo lançado), anexa o comprovante; depois que os recolhimentos da competência fecham (ou no dia configurado), gera o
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


def ultimo_dia_util_do_mes(dia: dt.date) -> dt.date:
    data = dia.replace(day=calendar.monthrange(dia.year, dia.month)[1])
    while data.weekday() >= 5:
        data -= dt.timedelta(days=1)
    return data


def emitir_guia(ctx, recolhimento) -> dict:
    """O "mundo" emite a guia do recolhimento (DARF/DAM) no dia de hoje.

    No prazo: valor = total retido, vencimento = prazo do calendário do setor. Fora do prazo: a guia sai
    com multa e juros (``encargos_de_atraso`` do acervo, ilustrativo) e vence no último dia útil do mês,
    como o DARF calculado no Sicalc.
    """
    from decimal import ROUND_HALF_UP, Decimal

    codigo = recolhimento.codigo_imposto.codigo
    total = recolhimento.total_retido
    prazo = prazo_do_recolhimento(ctx, codigo, recolhimento.competencia)
    hoje = ctx.dia
    atrasada = bool(prazo and hoje > prazo)
    valor, vencimento, encargos = total, prazo or ultimo_dia_util_do_mes(hoje), Decimal(0)
    if atrasada:
        regra = configuracao(ctx).get("encargos_de_atraso") or {}
        dias = (hoje - prazo).days
        multa = min(Decimal(str(regra.get("multa_por_dia_pct", 0.33))) * dias, Decimal(str(regra.get("multa_max_pct", 20))))
        juros = Decimal(str(regra.get("juros_pct", 1)))
        encargos = (total * (multa + juros) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        valor, vencimento = total + encargos, ultimo_dia_util_do_mes(hoje)
    caso = rotulo_recolhimento(recolhimento)
    pdf = pdf_do_documento(guia_do_codigo(ctx, codigo), {
        "codigo_receita": codigo, "competencia": rotulo_competencia(recolhimento.competencia),
        "valor_principal": float(total), "multa_e_juros": float(encargos), "valor_total": float(valor),
        "vencimento": vencimento, "contribuinte": ctx.acervo.orgao.get("nome", "Órgão")}, caso)
    return {"pdf": pdf, "valor": valor, "vencimento": vencimento, "prazo": prazo, "atrasada": atrasada,
            "encargos": encargos, "caso": caso}


def comprovante_da_guia(ctx, recolhimento) -> bytes:
    codigo = recolhimento.codigo_imposto.codigo
    return pdf_do_documento("Comprovante de pagamento", {
        "favorecido": guia_do_codigo(ctx, codigo), "valor": float(recolhimento.processo_recolhimento.valor_liquido),
        "data": ctx.dia}, rotulo_recolhimento(recolhimento))


def registrar_atraso(ctx, recolhimento, guia: dict, chave_balcao: str, avisado: bool) -> None:
    """Achado (não bloqueio): guia emitida depois do prazo legal; anota se o GeCap avisou."""
    processo = recolhimento.processo_recolhimento
    aviso = ("o GeCap avisou (prazo legal vencido no painel)" if avisado
             else "o GeCap NÃO avisou do prazo vencido")
    ctx.achado("recolhimento_em_atraso",
               f"{guia['caso']}: guia emitida em {ctx.dia:%d/%m/%Y}, prazo legal {guia['prazo']:%d/%m/%Y}; "
               f"saiu com R$ {guia['encargos']:.2f} de multa e juros, vencimento {guia['vencimento']:%d/%m/%Y}; "
               + aviso, guia["caso"], f"processo:{processo.pk}", chave_balcao)


def rotulo_recolhimento(recolhimento) -> str:
    return f"RET {recolhimento.codigo_imposto.codigo} {rotulo_competencia(recolhimento.competencia)}"


class TrabalhoDeRetencoes:
    """Mixin da política do operador de retenções (precisa de ``self.balcao`` e ``self.ctx``)."""

    def tratar_retencoes(self) -> list[Resultado]:
        resultados = []
        resultados += self._agrupar_meses_fechados()
        resultados += self._cuidar_dos_recolhimentos()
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
    def _precisa_de_guia(self, recolhimento) -> bool:
        """Sem guia, ou com guia vencida, enquanto a tela ainda deixa anexar (antes da autorização)."""
        if not recolhimento.tela_guia:
            return False
        if not recolhimento.guia_id:
            return True
        return bool(recolhimento.vencimento_guia and recolhimento.vencimento_guia < self.ctx.dia)

    def _cuidar_dos_recolhimentos(self) -> list[Resultado]:
        resultados = []
        desvio = (configuracao(self.ctx).get("desvios_do_operador") or {})
        for recolhimento in self.balcao.recolhimentos_na_tela():
            if recolhimento.processo_recolhimento is None or recolhimento.comprovante_id:
                continue
            caso = rotulo_recolhimento(recolhimento)
            if self._precisa_de_guia(recolhimento):
                guia = emitir_guia(self.ctx, recolhimento)
                if guia["atrasada"]:
                    registrar_atraso(self.ctx, recolhimento, guia, self.balcao.chave, recolhimento.tela_prazo_vencido)
                r = self.balcao.anexar_guia(recolhimento, guia=guia["pdf"], valor=guia["valor"],
                                            vencimento=guia["vencimento"])
                r.dados["caso"] = caso
                resultados.append(r)
                if r.ok and desvio.get("anexar_comprovante_antes_do_pagamento") \
                        and not self.ctx.desvios_feitos.get("comprovante_antes_do_pagamento"):
                    # Desvio plantado: o comprovante antes de o banco pagar a guia (o GeCap deve recusar).
                    self.ctx.desvios_feitos["comprovante_antes_do_pagamento"] = ref_recolhimento(recolhimento)
                    d = self.balcao.registrar_recolhimento(recolhimento, comprovante=comprovante_da_guia(
                        self.ctx, recolhimento))
                    d.dados["caso"] = caso
                    d.dados["desvio"] = "anexar_comprovante_antes_do_pagamento"
                    resultados.append(d)
                continue
            # Só depois que o banco pagou a guia (processo lançado) a tela oferece o comprovante.
            if recolhimento.tela_comprovante:
                r = self.balcao.registrar_recolhimento(recolhimento, comprovante=comprovante_da_guia(
                    self.ctx, recolhimento))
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
