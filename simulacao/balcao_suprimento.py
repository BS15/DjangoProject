"""Balcão do suprimento de fundos: concessão, despesas e prestação de contas do suprido, revisão.

O pagamento da concessão segue a esteira do processo (Balcão do processo).
"""

from __future__ import annotations

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.suprimentos.models import PrestacaoContasSuprimento, SuprimentoDeFundos

SUPRIMENTOS = "suprimentos"


class BalcaoSuprimento:
    """Operações de suprimento do Balcão (misturado na classe ``Balcao``)."""

    def conceder_suprimento(self, *, suprido, lotacao, valor, taxa, inicio, fim, data_recibo):
        dados = {"suprido": suprido.pk, "lotacao": lotacao, "valor_liquido": str(valor), "taxa_saque": str(taxa),
                 "inicio_periodo": inicio.isoformat(), "fim_periodo": fim.isoformat(),
                 "data_recibo": data_recibo.isoformat()}
        antes = set(SuprimentoDeFundos.objects.filter(suprido=suprido).values_list("pk", flat=True))
        resposta = self.sessao.submeter(reverse(f"{SUPRIMENTOS}:suprimento_create"),
                                        reverse(f"{SUPRIMENTOS}:add_suprimento_action"), dados)
        suprimento = SuprimentoDeFundos.objects.filter(suprido=suprido).exclude(pk__in=antes).first()
        if suprimento is None and resposta.ok:
            resposta.mensagens.append(("error", "suprimento concedido não encontrado após o cadastro"))
        return self._resultado_obj("conceder_suprimento", suprimento, resposta, "")

    def lancar_despesa(self, suprimento, *, data, estabelecimento, cnpj_cpf, nota_fiscal, detalhamento, valor,
                       nome_arquivo, pdf):
        dados = {"data": data.isoformat(), "estabelecimento": estabelecimento, "cnpj_cpf": cnpj_cpf,
                 "nota_fiscal": nota_fiscal, "detalhamento": detalhamento, "valor": str(valor),
                 "arquivo": SimpleUploadedFile(nome_arquivo, pdf, content_type="application/pdf")}
        antes = suprimento.despesas.count()
        resposta = self.sessao.submeter(
            reverse(f"{SUPRIMENTOS}:adicionar_despesa_create", args=[suprimento.pk]),
            reverse(f"{SUPRIMENTOS}:adicionar_despesa_action", args=[suprimento.pk]), dados)
        resultado = self._resultado_obj("lancar_despesa", suprimento, resposta, suprimento.estado)
        if resultado.ok and suprimento.despesas.count() == antes:
            resultado.ok = False
            resultado.observacao = "a tela respondeu sem erro, mas a despesa não foi gravada"
        return resultado

    def enviar_prestacao_suprimento(self, suprimento, *, data_devolucao, comprovante: bytes | None):
        dados = {"confirma_fidedignidade": "on"}
        if comprovante is not None:
            dados.update({"data_devolucao": data_devolucao.isoformat(),
                          "comprovante_devolucao": SimpleUploadedFile("devolucao_saldo.pdf", comprovante,
                                                                      content_type="application/pdf")})
        # A prestação nasce no primeiro envio (ABERTA → AGUARDANDO REVISÃO).
        prestacao = PrestacaoContasSuprimento.objects.filter(suprimento=suprimento).first()
        antes = prestacao.estado if prestacao else "aberta"
        resposta = self.sessao.submeter(
            reverse(f"{SUPRIMENTOS}:suprimento_detail", args=[suprimento.pk]),
            reverse(f"{SUPRIMENTOS}:enviar_prestacao_suprimento_action", args=[suprimento.pk]), dados)
        prestacao = PrestacaoContasSuprimento.objects.filter(suprimento=suprimento).first()
        resultado = self._resultado_obj("enviar", prestacao or suprimento, resposta, antes)
        if resultado.ok and not resultado.mudou_estado:
            resultado.ok = False
            resultado.observacao = "a tela respondeu sem erro, mas a prestação não foi enviada"
        return resultado

    def aprovar_prestacao_suprimento(self, prestacao):
        return self._transicao_obj("aprovar", prestacao, lambda: self.sessao.submeter(
            reverse(f"{SUPRIMENTOS}:revisar_prestacao_detail", args=[prestacao.pk]),
            reverse(f"{SUPRIMENTOS}:aprovar_prestacao_suprimento_action", args=[prestacao.pk])))
