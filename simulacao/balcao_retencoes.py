"""Operações do Balcão sobre as retenções de imposto: agrupar, guia, comprovante e a EFD-Reinf.

Mesma regra do resto do Balcão: tudo pelas telas reais (painel de impostos, revisão do agrupamento,
modais "Anexar guia" e "Anexar comprovante", painel da EFD-Reinf). O que a tela não oferece vira ``sem_tela``.
"""

from __future__ import annotations

import io
import re
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.retencoes.models import DocumentoPagamentoImposto, RetencaoImposto

from .navegacao import Resposta


def ref_retencao(retencao) -> str:
    return f"retencao:{retencao.pk}"


def ref_recolhimento(recolhimento) -> str:
    return f"recolhimento:{recolhimento.pk}"


class BalcaoRetencoes:
    """Mixin do Balcão (precisa de ``self.sessao``, ``self.chave``, ``self.usuario``)."""

    PAINEL_IMPOSTOS = "retencoes:impostos_list"

    # ------------------------------------------------------------- leitura
    def retencoes_agrupaveis_na_tela(self) -> list[RetencaoImposto]:
        """Retenções que o painel de impostos (visão individual) deixa marcar para agrupar."""
        tela = self.sessao.get(reverse(self.PAINEL_IMPOSTOS), follow=True)
        html = getattr(tela, "_html", "")
        ids = [int(i) for i in re.findall(r'name="retencao_ids" value="(\d+)"', html)]
        retencoes = RetencaoImposto.objects.filter(pk__in=ids).select_related("codigo", "nota_fiscal__processo")
        # Só as que a tela trata como agrupáveis (o checkbox aparece para todas; a revisão filtra).
        from apps.retencoes import fluxo

        agrupaveis = set(fluxo.estados_com_etiqueta(fluxo.AGRUPAVEL))
        return [r for r in retencoes.order_by("pk") if r.estado in agrupaveis and not r.processo_pagamento_id]

    def recolhimentos_na_tela(self) -> list[DocumentoPagamentoImposto]:
        """Visão Recolhimentos do painel. Marca em cada um o que a tela oferece: ``tela_guia`` (modal
        "Anexar/Trocar guia"), ``tela_comprovante`` (modal "Anexar comprovante") e ``tela_prazo_vencido``
        (selo "Prazo legal vencido" na linha)."""
        tela = self.sessao.get(reverse(self.PAINEL_IMPOSTOS) + "?visao=recolhimento", follow=True)
        if tela.status != 200:
            return []
        html = getattr(tela, "_html", "")
        recolhimentos = list(DocumentoPagamentoImposto.objects.select_related("codigo_imposto", "processo_recolhimento")
                             .order_by("competencia", "codigo_imposto__codigo"))
        for rec in recolhimentos:
            rec.tela_guia = f'id="modalAnexarGuia{rec.pk}"' in html
            rec.tela_comprovante = f'id="modalAnexarRecolhimento{rec.pk}"' in html
            rec.tela_prazo_vencido = bool(rec.prazo_legal_vencido and "Prazo legal vencido" in html)
        return recolhimentos

    # ------------------------------------------------------------- escrita
    def agrupar_retencoes(self, retencoes: list[RetencaoImposto]):
        """Marca as retenções no painel, abre a revisão do agrupamento e confirma."""
        from .balcao import Resultado

        ids = [str(r.pk) for r in retencoes]
        antes = {r.pk: r.estado for r in retencoes}
        revisao = self.sessao.submeter(reverse(self.PAINEL_IMPOSTOS),
                                       reverse("retencoes:preparar_revisao_agrupamento_action"),
                                       {"retencao_ids": ids})
        if not revisao.ok or "revisar-agrupamento" not in (revisao.url_final or ""):
            return Resultado(self.chave, "agrupar_retencoes", ok=False, resposta=revisao,
                             observacao="a revisão do agrupamento não abriu", dados={"retencoes": ids})
        pagina = revisao.url_final
        resposta = self.sessao.submeter(pagina, reverse("retencoes:agrupar_retencoes_action"))
        criados = [int(n) for n in re.findall(r"#(\d+)", " ".join(t for _, t in resposta.mensagens))]
        mudaram = [r for r in RetencaoImposto.objects.filter(pk__in=antes) if r.estado != antes[r.pk]]
        resultado = Resultado(self.chave, "agrupar_retencoes", ref=f"processo:{criados[0]}" if criados else "",
                              ok=resposta.ok or bool(mudaram), resposta=resposta,
                              estado_antes="a_reter" if mudaram else "", estado_depois="agrupada" if mudaram else "",
                              dados={"retencoes": ids, "agrupadas": [r.pk for r in mudaram], "processos": criados})
        if resposta.ok is False and mudaram:
            resultado.observacao = "parte das retenções foi agrupada; a tela recusou o resto"
        return resultado

    def anexar_guia(self, recolhimento: DocumentoPagamentoImposto, *, guia: bytes, valor, vencimento):
        """Modal "Anexar guia" da visão Recolhimentos: arquivo, valor total e vencimento da guia."""
        from .balcao import Resultado

        dados = {"recolhimento_id": str(recolhimento.pk), "valor_guia": f"{valor:.2f}",
                 "vencimento_guia": vencimento.isoformat(),
                 "guia_arquivo": SimpleUploadedFile(f"guia_{recolhimento.pk}.pdf", guia, "application/pdf")}
        resposta = self.sessao.submeter(reverse(self.PAINEL_IMPOSTOS) + "?visao=recolhimento",
                                        reverse("retencoes:anexar_guia_recolhimento_action"), dados)
        antes = recolhimento.guia_id
        recolhimento.refresh_from_db()
        ok = bool(resposta.ok and recolhimento.guia_id and recolhimento.guia_id != antes)
        return Resultado(self.chave, "anexar_guia", ref=ref_recolhimento(recolhimento), ok=ok, resposta=resposta,
                         dados={"processo": recolhimento.processo_recolhimento_id, "valor": f"{valor:.2f}",
                                "vencimento": vencimento.isoformat()})

    def registrar_recolhimento(self, recolhimento: DocumentoPagamentoImposto, *, guia: bytes | None = None,
                               comprovante: bytes | None):
        """Modal "Anexar comprovante" da visão Recolhimentos (a guia já entrou antes da autorização)."""
        from .balcao import Resultado

        processo = recolhimento.processo_recolhimento
        antes = list(processo.impostos_recolhidos.values_list("pk", "estado"))
        dados = {"recolhimento_id": str(recolhimento.pk)}
        if guia:
            dados["guia_arquivo"] = SimpleUploadedFile(f"guia_{recolhimento.pk}.pdf", guia, "application/pdf")
        if comprovante:
            dados["comprovante_arquivo"] = SimpleUploadedFile(f"comprovante_{recolhimento.pk}.pdf", comprovante,
                                                              "application/pdf")
        resposta = self.sessao.submeter(reverse(self.PAINEL_IMPOSTOS) + "?visao=recolhimento",
                                        reverse("retencoes:anexar_documentos_retencoes_action"), dados)
        recolhimento.refresh_from_db()
        depois = dict(processo.impostos_recolhidos.values_list("pk", "estado"))
        mudou = any(depois.get(pk) != estado for pk, estado in antes)
        ok = resposta.ok and recolhimento.guia_e_comprovante_anexados
        return Resultado(self.chave, "registrar_recolhimento", ref=ref_recolhimento(recolhimento), ok=ok,
                         estado_antes="agrupada" if mudou else "", estado_depois="recolhida" if mudou else "",
                         resposta=resposta, dados={"processo": processo.pk, "sem_guia": not guia,
                                                   "sem_comprovante": not comprovante})

    def gerar_lote_reinf(self, mes: int, ano: int):
        """Painel da EFD-Reinf da competência → "Gerar Lote XML". Devolve (Resultado, {arquivo: xml})."""
        from .balcao import Resultado

        painel = reverse("retencoes:reinf_list") + f"?mes={mes}&ano={ano}"
        resposta = self.sessao.submeter(painel, reverse("retencoes:gerar_lote_reinf_action"))
        xmls: dict[str, str] = {}
        conteudo = getattr(resposta, "conteudo", b"")
        if resposta.ok and conteudo[:2] == b"PK":
            with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
                xmls = {n: z.read(n).decode("utf-8") for n in z.namelist()}
        elif not resposta.sem_tela and resposta.status >= 400:
            # A view devolve texto puro com o motivo (400/404) quando não gera o lote.
            texto = conteudo.decode("utf-8", errors="replace") if conteudo else getattr(resposta, "_html", "")
            resposta.mensagens.append(("error", texto.strip()[:500] or f"HTTP {resposta.status}"))
        ok = bool(xmls)
        return Resultado(self.chave, "gerar_lote_reinf", ref=f"reinf:{ano}-{mes:02d}", ok=ok, resposta=resposta,
                         dados={"arquivos": sorted(xmls)}), xmls

    def transmitir_reinf(self, mes: int, ano: int):
        from .balcao import Resultado

        painel = reverse("retencoes:reinf_list") + f"?mes={mes}&ano={ano}"
        resposta = self.sessao.submeter(painel, reverse("retencoes:transmitir_lote_reinf_action"))
        return Resultado(self.chave, "transmitir_reinf", ref=f"reinf:{ano}-{mes:02d}", ok=resposta.ok,
                         resposta=resposta)


def resposta_vazia() -> Resposta:
    return Resposta(status=200)
