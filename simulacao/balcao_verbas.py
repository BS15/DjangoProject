"""Balcão das verbas indenizatórias: diária, reembolso de combustível e prestação de contas.

Mesma regra do Balcão do processo: lê pelo motor de workflow e escreve pelas telas reais.
O beneficiário não tem grupo: age pelo vínculo do credor com o seu usuário.
"""

from __future__ import annotations

import re
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.pagamentos.models import TiposDocumento
from apps.verbas_indenizatorias.models import (
    Diaria,
    PrestacaoContasDiaria,
    ReembolsoCombustivel,
)
from commons.workflow.api import get_workflow

from .navegacao import Resposta

VERBAS = "verbas_indenizatorias"

# Transições de verbas, prestação e suprimento que o Balcão sabe fazer pela tela.
ACOES_VERBAS_MAPEADAS = {"solicitar", "autorizar", "revisar", "enviar_para_pagamento", "encerrar", "aceitar",
                         "devolver_para_correcao", "enviar", "aprovar"}


def ref_de(obj) -> str:
    """Referência curta de um objeto tramitável (aparece no trace e no relatório)."""
    nomes = {"diaria": "diaria", "reembolsocombustivel": "reembolso", "prestacaocontasdiaria": "prestacao",
             "suprimentodefundos": "suprimento", "prestacaocontassuprimento": "prestacao_suprimento"}
    return f"{nomes.get(obj._meta.model_name, obj._meta.model_name)}:{obj.pk}"


def objeto_da_ref(ref: str):
    from apps.pagamentos.domain_models import Processo
    from apps.suprimentos.models import PrestacaoContasSuprimento, SuprimentoDeFundos

    modelos = {"processo": Processo, "diaria": Diaria, "reembolso": ReembolsoCombustivel,
               "prestacao": PrestacaoContasDiaria, "suprimento": SuprimentoDeFundos,
               "prestacao_suprimento": PrestacaoContasSuprimento}
    tipo, _, pk = ref.partition(":")
    return modelos[tipo].objects.get(pk=int(pk))


def quantidade_de_diarias(saida, retorno) -> Decimal:
    """Como a tela calcula (add_diaria.html): dias entre saída e retorno + meia diária do retorno."""
    return Decimal((retorno - saida).days) + Decimal("0.5")


class BalcaoVerbas:
    """Operações de verbas do Balcão (misturado na classe ``Balcao``)."""

    def acoes_disponiveis(self, obj) -> list[str]:
        return [t.acao for t in get_workflow(obj).transicoes_disponiveis(obj, self.usuario)]

    def _resultado_obj(self, acao, obj, resposta: Resposta, antes: str, **kwargs):
        from .balcao import Resultado

        depois = ""
        if obj is not None:
            obj.refresh_from_db()
            depois = obj.estado
        return Resultado(self.chave, acao, ref_de(obj) if obj is not None else "",
                         resposta.ok if resposta is not None else True, antes, depois, resposta, **kwargs)

    def _transicao_obj(self, acao, obj, chamada, *, esperado_mudar=True, **kwargs):
        antes = obj.estado
        resposta = chamada()
        resultado = self._resultado_obj(acao, obj, resposta, antes, **kwargs)
        if not resultado.ok and resultado.mudou_estado and resposta is not None and resposta.so_avisos:
            resultado.ok = True  # a transição aconteceu; a tela só avisou (ex.: "Reembolso cancelado")
        if esperado_mudar and resultado.ok and not resultado.mudou_estado:
            resultado.ok = False
            resultado.observacao = "a tela respondeu sem erro, mas a verba não mudou de estado"
        return resultado

    # ------------------------------------------------------------- solicitação
    def cadastrar_diaria(self, *, beneficiario, proponente, data_solicitacao, saida, retorno, origem, destino,
                         objetivo, meio, fora_da_jurisdicao=False):
        dados = {
            "data_solicitacao": data_solicitacao.isoformat(), "beneficiario": beneficiario.pk,
            "proponente": proponente.pk if proponente else "", "tipo_solicitacao": "INICIAL",
            "data_saida": saida.isoformat(), "data_retorno": retorno.isoformat(), "cidade_origem": origem,
            "cidade_destino": destino, "objetivo": objetivo, "meio_de_transporte": meio.pk if meio else "",
            "quantidade_diarias": str(quantidade_de_diarias(saida, retorno)), "valor_total": "",
        }
        if fora_da_jurisdicao:
            dados["fora_da_jurisdicao"] = "on"
        resposta = self.sessao.submeter(reverse(f"{VERBAS}:diaria_create"), reverse(f"{VERBAS}:add_diaria_action"),
                                        dados)
        achado = re.search(r"/diarias/(\d+)/gerenciar/", resposta.url_final or "")
        diaria = Diaria.objects.filter(pk=int(achado.group(1))).first() if achado else None
        if diaria is None and resposta.ok:
            resposta.mensagens.append(("error", "diária cadastrada não encontrada após o cadastro"))
        return self._resultado_obj("cadastrar_diaria", diaria, resposta, "")

    def pedir_reembolso(self, diaria, trechos: list[dict]):
        """Pedido de reembolso de combustível junto com a diária: os trechos feitos de carro."""
        dados = {"trechos-TOTAL_FORMS": str(len(trechos)), "trechos-INITIAL_FORMS": "0",
                 "trechos-MIN_NUM_FORMS": "0", "trechos-MAX_NUM_FORMS": "1000"}
        for i, t in enumerate(trechos):
            dados.update({f"trechos-{i}-ordem": str(i + 1), f"trechos-{i}-origem": t["origem"],
                          f"trechos-{i}-destino": t["destino"], f"trechos-{i}-data": t["data"].isoformat()})
        resposta = self.sessao.submeter(
            reverse(f"{VERBAS}:solicitar_reembolso_diaria_spoke", args=[diaria.pk]),
            reverse(f"{VERBAS}:solicitar_reembolso_diaria_action", args=[diaria.pk]), dados)
        reembolso = diaria.reembolsos_combustivel.order_by("-pk").first()
        if reembolso is None and resposta.ok:
            resposta.mensagens.append(("error", "reembolso não encontrado após o pedido"))
        return self._resultado_obj("pedir_reembolso", reembolso, resposta, "")

    def solicitar_diaria(self, diaria):
        return self._transicao_obj("solicitar", diaria, lambda: self.sessao.submeter(
            reverse(f"{VERBAS}:diaria_detail", args=[diaria.pk]),
            reverse(f"{VERBAS}:solicitar_autorizacao_diaria_action", args=[diaria.pk])))

    def anexar_documentos_diaria(self, diaria, documentos: list[tuple[str, str, bytes]]):
        """Tela "Documentos da Solicitação" da diária: [(tipo de documento, nome do arquivo, pdf)]."""
        tela = reverse(f"{VERBAS}:diaria_documentos_detail", args=[diaria.pk])
        existentes = diaria.documentos.count()
        dados = {"documento-TOTAL_FORMS": str(existentes + len(documentos)),
                 "documento-INITIAL_FORMS": str(existentes), "documento-MIN_NUM_FORMS": "0",
                 "documento-MAX_NUM_FORMS": "1000"}
        for i, doc in enumerate(diaria.documentos.order_by("ordem", "pk")):
            dados.update({f"documento-{i}-id": doc.pk, f"documento-{i}-tipo": doc.tipo_id,
                          f"documento-{i}-ordem": doc.ordem})
        faltando = []
        for j, (tipo_nome, nome, conteudo) in enumerate(documentos):
            i = existentes + j
            tipo = TiposDocumento.objects.filter(
                ativo=True, tipo_documento__iexact=tipo_nome,
                tipo_pagamento__tipo_pagamento__iexact="VERBAS INDENIZATÓRIAS").first()
            if tipo is None:
                faltando.append(tipo_nome)
                continue
            dados.update({f"documento-{i}-tipo": str(tipo.pk), f"documento-{i}-ordem": str(i + 1),
                          f"documento-{i}-arquivo": SimpleUploadedFile(nome, conteudo,
                                                                         content_type="application/pdf")})
        resposta = self.sessao.submeter(tela, reverse(f"{VERBAS}:diaria_documentos_action", args=[diaria.pk]), dados)
        resultado = self._resultado_obj("anexar_documentos_diaria", diaria, resposta, diaria.estado)
        if faltando:
            resultado.ok = False
            resultado.observacao = f"tipo(s) de documento sem cadastro: {', '.join(faltando)}"
        return resultado

    def devolver_prestacao(self, prestacao, justificativa: str):
        return self._transicao_obj("devolver_para_correcao", prestacao, lambda: self.sessao.submeter(
            reverse(f"{VERBAS}:revisar_prestacao_detail", args=[prestacao.pk]),
            reverse(f"{VERBAS}:devolver_prestacao_action", args=[prestacao.pk]), {"justificativa": justificativa}))

    def diaria_oferece_upload(self, diaria) -> bool:
        """A diária oferece onde anexar arquivos a quem está logado (no hub ou na tela "Documentos", ligada a ele)?"""
        tela = self.sessao.get(reverse(f"{VERBAS}:diaria_detail", args=[diaria.pk]), follow=True)
        html = getattr(tela, "_html", "")
        if 'type="file"' in html:
            return True
        url = reverse(f"{VERBAS}:diaria_documentos_detail", args=[diaria.pk])
        if url not in html:
            return False
        documentos = self.sessao.get(url, follow=True)
        return 'type="file"' in getattr(documentos, "_html", "")

    def autorizar_diaria(self, diaria):
        return self._transicao_obj("autorizar", diaria, lambda: self.sessao.submeter(
            reverse(f"{VERBAS}:painel_autorizacao_diarias"),
            reverse(f"{VERBAS}:autorizar_diaria_action", args=[diaria.pk])))

    # ------------------------------------------------------- contas a pagar
    def informar_calculo_reembolso(self, reembolso, *, preco: Decimal, km: Decimal, nao_limitrofe=True):
        dados = {"preco_combustivel": str(preco), "distancia_km": str(km)}
        if nao_limitrofe:
            dados["destino_nao_limitrofe"] = "on"
        return self._transicao_obj("informar_calculo", reembolso, lambda: self.sessao.submeter(
            reverse(f"{VERBAS}:reembolso_detail", args=[reembolso.pk]),
            reverse(f"{VERBAS}:informar_calculo_reembolso_action", args=[reembolso.pk]), dados),
            esperado_mudar=False)

    def cancelar_reembolso(self, reembolso, justificativa: str):
        """Tela "Cancelar" do reembolso de combustível (justificativa obrigatória)."""
        return self._transicao_obj("cancelar", reembolso, lambda: self.sessao.submeter(
            reverse(f"{VERBAS}:cancelar_reembolso_spoke", args=[reembolso.pk]),
            reverse(f"{VERBAS}:cancelar_reembolso_action", args=[reembolso.pk]), {"justificativa": justificativa}))

    def revisar_verba(self, tipo: str, verba):
        return self._transicao_obj("revisar", verba, lambda: self.sessao.submeter(
            reverse(f"{VERBAS}:revisar_solicitacao_verba_detail", args=[tipo, verba.pk]),
            reverse(f"{VERBAS}:aprovar_revisao_solicitacao_action", args=[tipo, verba.pk])))

    def agrupar_verba(self, tipo: str, verba):
        """Lista da verba (diárias, reembolsos) → marcar a verba → "Agrupar em processo"."""
        lista = {"diaria": "diarias_list", "reembolso": "reembolsos_list"}[tipo]
        return self._transicao_obj("enviar_para_pagamento", verba, lambda: self.sessao.submeter(
            reverse(f"{VERBAS}:{lista}"), reverse(f"{VERBAS}:agrupar_verbas_detail", args=[tipo]),
            {"verbas_selecionadas": [verba.pk]}))

    def aceitar_prestacao(self, prestacao):
        return self._transicao_obj("aceitar", prestacao, lambda: self.sessao.submeter(
            reverse(f"{VERBAS}:revisar_prestacao_detail", args=[prestacao.pk]),
            reverse(f"{VERBAS}:aceitar_prestacao_action", args=[prestacao.pk])))

    # --------------------------------------------------------- beneficiário
    def modelo_relatorio_viagem_disponivel(self, diaria) -> str:
        """A tela da prestação oferece o modelo do relatório de viagem e ele abre? Vazio = sim; senão, o motivo."""
        url = reverse(f"{VERBAS}:relatorio_viagem_pdf", args=[diaria.pk])
        tela = self.sessao.get(reverse(f"{VERBAS}:prestacao_diaria_detail", args=[diaria.pk]), follow=True)
        if url not in getattr(tela, "_html", ""):
            return "a tela da prestação não oferece o modelo de relatório de viagem"
        pdf = self.sessao.get(url)
        return "" if pdf.status == 200 else f"o modelo de relatório de viagem respondeu HTTP {pdf.status}"

    def anexar_comprovantes_prestacao(self, diaria, documentos: list[tuple[str, str, bytes]]):
        """``documentos`` = [(tipo de documento, nome do arquivo, pdf)] pela tela da prestação."""
        prestacao = PrestacaoContasDiaria.objects.filter(diaria=diaria).first()
        tela = self.sessao.get(reverse(f"{VERBAS}:prestacao_diaria_detail", args=[diaria.pk]), follow=True)
        if tela.status != 200:
            tela.sem_tela = f"a tela da prestação respondeu HTTP {tela.status}"
            return self._resultado_obj("anexar_comprovantes", prestacao or diaria, tela, "")
        dados = {"comprovante-TOTAL_FORMS": str(len(documentos)), "comprovante-INITIAL_FORMS": "0",
                 "comprovante-MIN_NUM_FORMS": "0", "comprovante-MAX_NUM_FORMS": "1000"}
        faltando = []
        for i, (tipo_nome, nome, conteudo) in enumerate(documentos):
            tipo = TiposDocumento.objects.filter(
                ativo=True, tipo_documento__iexact=tipo_nome,
                tipo_pagamento__tipo_pagamento__iexact="VERBAS INDENIZATÓRIAS").first()
            if tipo is None:
                faltando.append(tipo_nome)
                continue
            dados.update({f"comprovante-{i}-tipo": str(tipo.pk), f"comprovante-{i}-ordem": str(i + 1),
                          f"comprovante-{i}-arquivo": SimpleUploadedFile(nome, conteudo,
                                                                          content_type="application/pdf")})
        resposta = self.sessao.post(reverse(f"{VERBAS}:registrar_comprovante_action", args=[diaria.pk]), dados)
        prestacao = PrestacaoContasDiaria.objects.filter(diaria=diaria).first()
        resultado = self._resultado_obj("anexar_comprovantes", prestacao or diaria, resposta,
                                        prestacao.estado if prestacao else "")
        if faltando:
            resultado.observacao = f"tipo(s) de documento sem cadastro: {', '.join(faltando)}"
        return resultado

    def encerrar_prestacao(self, diaria):
        prestacao = PrestacaoContasDiaria.objects.get(diaria=diaria)
        return self._transicao_obj("encerrar", prestacao, lambda: self.sessao.submeter(
            reverse(f"{VERBAS}:prestacao_diaria_detail", args=[diaria.pk]),
            reverse(f"{VERBAS}:encerrar_prestacao_action", args=[diaria.pk])))
