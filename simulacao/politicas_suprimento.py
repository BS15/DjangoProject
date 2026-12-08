"""Políticas determinísticas do suprimento de fundos.

Contas a pagar concede o que veio no protocolo e aprova a prestação como veio (ingênuo). O suprido
lança cada despesa quando ela acontece e, terminado o período de aplicação, envia a prestação com
a devolução do saldo.
"""

from __future__ import annotations

import re
from decimal import Decimal

from apps.suprimentos.models import PrestacaoContasSuprimento, SuprimentoDeFundos

from .balcao_verbas import ref_de
from .carga import Caso, dinheiro
from .documentos import pdf_do_documento


def _valor(campos: dict) -> Decimal:
    return dinheiro(campos.get("valor") or campos.get("valor_total") or campos.get("valor_servicos") or 0)


class RotinasDoSuprido:
    def rotinas_do_suprido(self) -> list:
        resultados = []
        for suprimento in SuprimentoDeFundos.objects.filter(suprido__usuario=self.balcao.usuario, estado="aberto"):
            caso = self.ctx.acervo.casos.get(self.ctx.caso_da_ref.get(ref_de(suprimento), ""))
            if caso is None or suprimento.processo is None or not suprimento.processo.estado_def.selado:
                continue  # só gasta depois que o dinheiro caiu na conta
            prestacao = PrestacaoContasSuprimento.objects.filter(suprimento=suprimento).first()
            if prestacao is not None and prestacao.estado != "aberta":
                continue
            if prestacao is not None and prestacao.ja_enviada:
                resultados.extend(self._reenviar_com_acrescimos(suprimento, prestacao, caso))
                continue  # depois do envio o suprido não lança nem altera despesas
            lancadas = self.despesas_lancadas.setdefault(suprimento.pk, set())
            for doc in caso.dados.get("despesas_do_suprido", []):
                campos = doc.get("campos", {})
                if doc["arquivo"] in lancadas or (campos.get("data") and self.ctx.dia < campos["data"]):
                    continue
                emitente = campos.get("emitente") or {}
                detalhamento = campos.get("discriminacao") or "; ".join(campos.get("itens", [])) or doc["modelo"]
                r = self.balcao.lancar_despesa(
                    suprimento, data=campos.get("data") or self.ctx.dia, estabelecimento=emitente.get("nome", ""),
                    cnpj_cpf=re.sub(r"\D", "", emitente.get("cnpj", "")), nota_fiscal=str(campos.get("numero", "")),
                    detalhamento=detalhamento[:200], valor=_valor(campos), nome_arquivo=doc["arquivo"],
                    pdf=pdf_do_documento(doc["modelo"], campos, caso.id))
                r.dados.update({"caso": caso.id, "arquivo": doc["arquivo"]})
                resultados.append(r)
                lancadas.add(doc["arquivo"])
            fim = (caso.dados.get("concessao", {}).get("periodo_aplicacao") or {}).get("fim")
            todas = len(lancadas) >= len(caso.dados.get("despesas_do_suprido", []))
            if todas and (fim is None or self.ctx.dia > fim):
                gasto = sum((d.valor or 0 for d in suprimento.despesas.all()), Decimal(0))
                saldo = suprimento.valor_liquido - gasto
                comprovante = None
                if saldo > 0:
                    comprovante = pdf_do_documento("Comprovante de devolução de saldo (GRU/depósito)",
                                                   {"valor": float(saldo), "data": self.ctx.dia}, caso.id)
                r = self.balcao.enviar_prestacao_suprimento(suprimento, data_devolucao=self.ctx.dia,
                                                            comprovante=comprovante)
                r.dados.update({"caso": caso.id, "saldo_devolvido": str(saldo)})
                resultados.append(r)
        return resultados

    def _reenviar_com_acrescimos(self, suprimento, prestacao, caso) -> list:
        """Devolvida para correção: as despesas não mudam. Se a glosa aumentou o valor a recolher, o suprido
        deposita a diferença e anexa o comprovante complementar; senão, anexa uma declaração respondendo ao
        motivo (o documento de correção que ele tem à mão)."""
        marca = (prestacao.pk, str(prestacao.devolvido_em))
        atendidas = getattr(self, "devolucoes_de_suprimento_atendidas", None)
        if atendidas is None:
            atendidas = self.devolucoes_de_suprimento_atendidas = set()
        if marca in atendidas:
            return []
        atendidas.add(marca)
        falta = prestacao.valor_a_comprovar
        comprovante = documento = None
        if falta > 0:
            comprovante = pdf_do_documento("Comprovante de devolução de saldo (GRU/depósito)",
                                           {"valor": float(falta), "data": self.ctx.dia}, caso.id)
        else:
            documento = pdf_do_documento("Declaração do suprido", {
                "texto": f"Em resposta à devolução: {prestacao.motivo_devolucao}", "data": self.ctx.dia}, caso.id)
        r = self.balcao.enviar_prestacao_suprimento(suprimento, data_devolucao=self.ctx.dia, comprovante=comprovante,
                                                    documento_correcao=documento)
        r.dados.update({"caso": caso.id, "saldo_devolvido": str(falta), "reenvio": True})
        return [r]


class TrabalhoDeSuprimento:
    """Contas a pagar no suprimento: concessão (caixa postal) e revisão da prestação."""

    def conceder(self, caso: Caso) -> list:
        concessao = caso.dados.get("concessao", {})
        credor = self.ctx.mundo.credores.get(caso.dados.get("suprido"))
        if credor is None:
            self.ctx.achado("dado_ausente", "Suprido sem cadastro de credor", caso.id, agente=self.balcao.chave)
            return []
        periodo = concessao.get("periodo_aplicacao", {})
        pessoa = self.ctx.acervo.pessoas.get(caso.dados.get("suprido"), {})
        r = self.balcao.conceder_suprimento(
            suprido=credor, lotacao=pessoa.get("lotacao", ""), valor=dinheiro(concessao.get("valor")),
            taxa=dinheiro(concessao.get("taxa_saque", 0)), inicio=periodo.get("inicio", self.ctx.dia),
            fim=periodo.get("fim", self.ctx.dia), data_recibo=self.ctx.dia)
        r.dados["caso"] = caso.id
        if r.ok and r.ref:
            suprimento = SuprimentoDeFundos.objects.get(pk=int(r.ref.split(":")[1]))
            self.ctx.vincular_ref(caso, suprimento)
            if suprimento.processo_id:
                self.ctx.vincular(caso, suprimento.processo)
        return [r]

    def revisar_prestacoes_suprimento(self) -> list:
        resultados = []
        for prestacao in PrestacaoContasSuprimento.objects.filter(estado="enviada"):
            if "aprovar" in self.balcao.acoes_disponiveis(prestacao):
                r = self.balcao.aprovar_prestacao_suprimento(prestacao)
                r.dados["caso"] = self.ctx.caso_da_ref.get(ref_de(prestacao.suprimento), "")
                resultados.append(r)
        return resultados
