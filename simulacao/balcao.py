"""Balcão: o que um usuário pode ver e fazer no GeCap, pelas mesmas telas do sistema.

Leitura pelo motor de workflow (caixa de entrada = transições disponíveis para o usuário).
Escrita pelas views reais (``Sessao``), para que as regras que só existem na tela também valham.

Cobre o processo de pagamento, as diárias (com reembolso de combustível e prestação de contas)
e o suprimento de fundos (operações de verbas em ``balcao_verbas``, de suprimento em ``balcao_suprimento``).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from decimal import Decimal

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.pagamentos.domain_models import Processo, ReuniaoConselho, TiposDePendencias
from apps.pagamentos.forms import DocumentoFormSet
from apps.pagamentos.services.revisao_fluxo import obter_tipos_documento_para_processo
from apps.retencoes.models import DocumentoFiscal, LiquidacaoDocumentoFiscal
from commons.workflow.api import get_workflow

from .balcao_retencoes import BalcaoRetencoes
from .balcao_suprimento import BalcaoSuprimento
from .balcao_verbas import BalcaoVerbas
from .navegacao import Resposta, Sessao

# Transições que não fazem o processo andar para a frente: não contam como "trabalho pendente".
PREFIXOS_DE_EXCECAO = ("cancelar", "recusar", "desfazer", "retornar", "converter")


@dataclass
class Item:
    ref: str
    titulo: str
    estado: str
    rotulo_estado: str
    acoes: list[str]
    motivo: str = ""


@dataclass
class Resultado:
    agente: str
    acao: str
    ref: str = ""
    ok: bool = False
    estado_antes: str = ""
    estado_depois: str = ""
    resposta: Resposta | None = None
    observacao: str = ""
    dados: dict = field(default_factory=dict)

    @property
    def mudou_estado(self) -> bool:
        return bool(self.estado_antes) and self.estado_antes != self.estado_depois

    @property
    def erro_servidor(self) -> bool:
        return bool(self.resposta and self.resposta.erro_servidor)

    @property
    def sem_tela(self) -> bool:
        return bool(self.resposta and self.resposta.sem_tela)

    def como_texto(self) -> str:
        partes = [f"{self.acao} {self.ref}".strip(), "OK" if self.ok else "FALHOU"]
        if self.mudou_estado:
            partes.append(f"{self.estado_antes} → {self.estado_depois}")
        if self.resposta:
            partes.append(self.resposta.resumo())
        if self.observacao:
            partes.append(self.observacao)
        return " | ".join(partes)


def ref_processo(processo) -> str:
    return f"processo:{processo.pk}"


def processo_da_ref(ref: str) -> Processo:
    tipo, _, pk = ref.partition(":")
    if tipo != "processo":
        raise ValueError(f"Referência não suportada na Fase 0: {ref}")
    return Processo.objects.get(pk=int(pk))


def _pdf_upload(nome: str, conteudo: bytes) -> SimpleUploadedFile:
    return SimpleUploadedFile(nome, conteudo, content_type="application/pdf")


class Balcao(BalcaoVerbas, BalcaoSuprimento, BalcaoRetencoes):
    def __init__(self, chave: str, usuario):
        self.chave = chave
        self.usuario = usuario
        self.sessao = Sessao(usuario)

    # ------------------------------------------------------------------ leitura
    def caixa_de_entrada(self) -> list[Item]:
        itens = []
        for processo in Processo.objects.exclude(estado__in=self._estados_finais()).order_by("pk"):
            wf = get_workflow(processo)
            acoes = [t.acao for t in wf.transicoes_disponiveis(processo, self.usuario)
                     if not t.codigo.startswith(PREFIXOS_DE_EXCECAO)]
            motivo = ""
            notas = self.notas_a_atestar(processo)
            if notas:
                motivo = f"{len(notas)} nota(s) aguardando seu ateste"
            if acoes or notas:
                itens.append(Item(ref_processo(processo), self._titulo(processo), processo.estado,
                                  processo.rotulo_estado, acoes, motivo))
        return itens

    def notas_a_atestar(self, processo) -> list[DocumentoFiscal]:
        if processo.estado != "aguardando_liquidacao":
            return []
        liquidacoes = LiquidacaoDocumentoFiscal.objects.filter(
            documento_fiscal__processo=processo, documento_fiscal__atestada=False, fiscal_contrato=self.usuario,
        ).select_related("documento_fiscal")
        return [liq.documento_fiscal for liq in liquidacoes]

    def bloqueios(self, ref: str, acao: str) -> list[str]:
        processo = processo_da_ref(ref)
        try:
            return get_workflow(processo).verificar(processo, acao, self.usuario)
        except Exception as exc:  # noqa: BLE001
            return [str(exc)]

    @staticmethod
    def _estados_finais() -> list[str]:
        definicao = get_workflow("processo_pagamento").definicao
        return [codigo for codigo, estado in definicao.estados.items() if estado.final]

    @staticmethod
    def _titulo(processo) -> str:
        return f"Processo #{processo.pk} - {processo.credor} - {processo.tipo_pagamento} - R$ {processo.valor_liquido}"

    # ------------------------------------------------------------ utilidades
    def _resultado(self, acao, processo=None, resposta=None, estado_antes="", **kwargs) -> Resultado:
        estado_depois = ""
        if processo is not None:
            processo.refresh_from_db()
            estado_depois = processo.estado
        ok = resposta.ok if resposta is not None else True
        return Resultado(self.chave, acao, ref_processo(processo) if processo else "", ok,
                         estado_antes, estado_depois, resposta, **kwargs)

    def _transicao(self, acao, processo, chamada, *, esperado_mudar=True) -> Resultado:
        antes = processo.estado
        resposta = chamada()
        resultado = self._resultado(acao, processo, resposta, antes)
        if not resultado.ok and resultado.mudou_estado and resposta is not None and resposta.so_avisos:
            resultado.ok = True  # a transição aconteceu; a tela só avisou
        if esperado_mudar and resultado.ok and not resultado.mudou_estado:
            resultado.ok = False
            resultado.observacao = "a tela respondeu sem erro, mas o processo não mudou de estado"
        return resultado

    # ------------------------------------------------------- cadastro (operador)
    def criar_processo(self, *, credor, tipo_pagamento, forma_pagamento, data_vencimento=None,
                       detalhamento="", com_empenho=True) -> Resultado:
        dados = {
            "processo-credor": credor.pk,
            "processo-tipo_pagamento": tipo_pagamento.pk,
            "processo-forma_pagamento": forma_pagamento.pk,
            "processo-data_vencimento": data_vencimento.isoformat() if data_vencimento else "",
            "processo-detalhamento": detalhamento[:200],
        }
        if com_empenho:
            dados["trigger_a_empenhar"] = "on"
        resposta = self.sessao.post(reverse("pagamentos:add_process_action"), dados)
        achado = re.search(r"/processo/(\d+)/", resposta.url_final or "")
        processo = Processo.objects.filter(pk=int(achado.group(1))).first() if achado else None
        if processo is None and resposta.ok:
            resposta.mensagens.append(("error", "processo criado não encontrado após o cadastro"))
        return self._resultado("criar_processo", processo, resposta)

    def corrigir_capa(self, processo, *, tipo_pagamento=None, forma_pagamento=None) -> Resultado:
        """Tela "Editar capa": o formulário vem preenchido com o que está gravado; muda só o pedido."""
        from django import forms as djforms

        from apps.pagamentos.forms import ProcessoCapaEdicaoForm

        form = ProcessoCapaEdicaoForm(instance=processo, prefix="processo")
        dados = {}
        for nome, campo in form.fields.items():
            if isinstance(campo, djforms.FileField):
                continue
            valor = form[nome].value()
            if isinstance(campo, djforms.BooleanField):
                if valor:
                    dados[f"processo-{nome}"] = "on"
                continue
            if valor is None:
                valor = ""
            elif hasattr(valor, "isoformat"):
                valor = valor.isoformat()
            dados[f"processo-{nome}"] = valor
        if tipo_pagamento is not None:
            dados["processo-tipo_pagamento"] = tipo_pagamento.pk
        if forma_pagamento is not None:
            dados["processo-forma_pagamento"] = forma_pagamento.pk
        resposta = self.sessao.submeter(reverse("pagamentos:processo_capa_detail", args=[processo.pk]),
                                        reverse("pagamentos:editar_processo_capa_action", args=[processo.pk]), dados)
        return self._resultado("corrigir_capa", processo, resposta)

    def anexar_documento(self, processo, tipo_documento: str, nome: str, conteudo: bytes) -> Resultado:
        """Acrescenta um documento pela tela de documentos (formset), como o operador."""
        tipos = obter_tipos_documento_para_processo(processo)
        tipo = tipos.filter(tipo_documento__iexact=tipo_documento).first()
        if tipo is None:
            r = Resposta(status=200, sem_tela=(f"tipo de documento '{tipo_documento}' não é oferecido para "
                                               f"{processo.tipo_pagamento}"))
            return self._resultado("anexar_documento", processo, r, dados={"tipo": tipo_documento, "arquivo": nome})
        formset = DocumentoFormSet(instance=processo, prefix="documento", form_kwargs={"tipo_queryset": tipos})
        existentes = [f for f in formset.forms if f.instance.pk]
        dados = {
            "documento-TOTAL_FORMS": str(len(existentes) + 1),
            "documento-INITIAL_FORMS": str(len(existentes)),
            "documento-MIN_NUM_FORMS": "0",
            "documento-MAX_NUM_FORMS": "1000",
        }
        for i, form in enumerate(existentes):
            dados[f"documento-{i}-id"] = form.instance.pk
            dados[f"documento-{i}-tipo"] = form.instance.tipo_id
            dados[f"documento-{i}-ordem"] = form.instance.ordem
        n = len(existentes)
        dados[f"documento-{n}-tipo"] = tipo.pk
        dados[f"documento-{n}-ordem"] = n + 1
        dados[f"documento-{n}-arquivo"] = _pdf_upload(nome, conteudo)
        resposta = self.sessao.post(reverse("pagamentos:editar_processo_documentos_action", args=[processo.pk]), dados)
        return self._resultado("anexar_documento", processo, resposta, dados={"tipo": tipo_documento, "arquivo": nome})

    def remover_documento(self, processo, documento_id: int) -> Resultado:
        """Exclui um documento pela tela de documentos (formset, "excluir"), como o operador."""
        tipos = obter_tipos_documento_para_processo(processo)
        formset = DocumentoFormSet(instance=processo, prefix="documento", form_kwargs={"tipo_queryset": tipos})
        existentes = [f for f in formset.forms if f.instance.pk]
        dados = {
            "documento-TOTAL_FORMS": str(len(existentes)),
            "documento-INITIAL_FORMS": str(len(existentes)),
            "documento-MIN_NUM_FORMS": "0",
            "documento-MAX_NUM_FORMS": "1000",
        }
        for i, form in enumerate(existentes):
            dados[f"documento-{i}-id"] = form.instance.pk
            dados[f"documento-{i}-tipo"] = form.instance.tipo_id
            dados[f"documento-{i}-ordem"] = form.instance.ordem
            if form.instance.pk == int(documento_id):
                dados[f"documento-{i}-DELETE"] = "on"
        resposta = self.sessao.post(reverse("pagamentos:editar_processo_documentos_action", args=[processo.pk]), dados)
        resultado = self._resultado("remover_documento", processo, resposta, dados={"documento": documento_id})
        if resultado.ok and processo.documentos.filter(pk=documento_id).exists():
            resultado.ok, resultado.observacao = False, "o documento continua no processo"
        return resultado

    def registrar_nota_fiscal(self, processo, documento, *, emitente=None, cnpj_emitente="", numero, serie="",
                              data_emissao, valor_bruto: Decimal, fiscal=None,
                              retencoes: list[tuple] = ()) -> Resultado:
        """Marca o documento como fiscal e preenche a nota (gestão fiscal). retencoes: (codigo, base, valor)."""
        r = self.sessao.post(reverse("pagamentos:toggle_documento_fiscal_action",
                                     kwargs={"processo_pk": processo.pk, "documento_pk": documento.pk}), seguir=False)
        if not r.ok or not (r.json or {}).get("nota_id"):
            return self._resultado("registrar_nota_fiscal", processo, r)
        nota_id = r.json["nota_id"]
        corpo = {
            "nome_emitente": str(emitente.pk) if emitente else "",
            "serie_nota_fiscal": serie, "numero_nota_fiscal": numero,
            "data_emissao": data_emissao.isoformat(), "valor_bruto": str(valor_bruto), "atestada": False,
            "fiscal_contrato": str(fiscal.pk) if fiscal else "",
            "imposto_codes": [str(c.pk) for c, _, _ in retencoes],
            "imposto_rendimentos": [str(b) for _, b, _ in retencoes],
            "imposto_values": [str(v) for _, _, v in retencoes],
            "imposto_beneficiarios": ["" for _ in retencoes],
        }
        if cnpj_emitente:
            corpo["cnpj_emitente"] = cnpj_emitente
        resposta = self.sessao.post_json(
            reverse("pagamentos:salvar_nota_fiscal_action", kwargs={"processo_pk": processo.pk, "nota_pk": nota_id}),
            corpo,
        )
        return self._resultado("registrar_nota_fiscal", processo, resposta, dados={"nota_id": nota_id})

    # ------------------------------------------------------------- transições
    def empenhar(self, processo, *, numero, data, ano, pdf: bytes) -> Resultado:
        return self._transicao("empenhar", processo, lambda: self.sessao.post(
            reverse("pagamentos:registrar_empenho_action"),
            {"processo_id": processo.pk, "n_nota_empenho": numero, "data_empenho": data.isoformat(),
             "ano_exercicio": str(ano), "siscac_file": _pdf_upload("nota_empenho.pdf", pdf)},
        ))

    def atestar_nota(self, nota) -> Resultado:
        processo = nota.processo
        resposta = self.sessao.post(reverse("pagamentos:alternar_ateste_nota_action", args=[nota.pk]),
                                    {"estado_alvo": "true"})
        nota.refresh_from_db()
        resultado = self._resultado("atestar_nota", processo, resposta, processo.estado)
        if resultado.ok and not nota.atestada:
            resultado.ok, resultado.observacao = False, "a nota continua sem ateste"
        return resultado

    def avancar_para_pagamento(self, processo) -> Resultado:
        return self._transicao("avancar_para_pagamento", processo, lambda: self.sessao.submeter(
            reverse("pagamentos:process_detail", args=[processo.pk]),
            reverse("pagamentos:avancar_para_pagamento_action", args=[processo.pk]),
        ))

    def enviar_para_autorizacao(self, processo) -> Resultado:
        return self._transicao("enviar_para_autorizacao", processo, lambda: self.sessao.post(
            reverse("pagamentos:enviar_para_autorizacao_action"), {"processos_selecionados": [processo.pk]},
        ))

    def autorizar(self, processo) -> Resultado:
        return self._transicao("autorizar", processo, lambda: self.sessao.submeter(
            reverse("pagamentos:painel_autorizacao"), reverse("pagamentos:autorizar_pagamento_action"),
            {"processos_selecionados": [processo.pk]},
        ))

    def recusar_autorizacao(self, processo, justificativa: str) -> Resultado:
        return self._recusar("recusar_autorizacao", "pagamentos:recusar_autorizacao_action", processo, justificativa)

    def recusar_contabilizacao(self, processo, justificativa: str) -> Resultado:
        return self._recusar("recusar_contabilizacao", "pagamentos:recusar_contabilizacao_action", processo,
                             justificativa)

    def recusar_conselho(self, processo, justificativa: str) -> Resultado:
        return self._recusar("recusar_conselho", "pagamentos:recusar_conselho_action", processo, justificativa)

    def _recusar(self, acao, rota, processo, justificativa: str) -> Resultado:
        """Recusa com pendência (tipo + descrição), como o formulário de recusa das telas."""
        tipo, _ = TiposDePendencias.objects.get_or_create(tipo_pendencia="DOCUMENTAÇÃO INCOMPLETA")
        resultado = self._transicao(acao, processo, lambda: self.sessao.post(
            reverse(rota, args=[processo.pk]), {"tipo": tipo.pk, "descricao": justificativa},
        ))
        # A tela confirma a recusa com mensagem vermelha ("não autorizado e devolvido"): vale o estado.
        if resultado.mudou_estado:
            resultado.ok = True
        return resultado

    def revogar_autorizacao(self, processo, justificativa: str) -> Resultado:
        """Botão "Revogar envio (nova autorização)" do Hub do processo (tela genérica do fluxo)."""
        return self._transicao("revogar_autorizacao", processo, lambda: self.sessao.submeter(
            reverse("pagamentos:process_detail", args=[processo.pk]),
            reverse("pagamentos:executar_transicao_action", args=[processo.pk, "revogar_autorizacao"]),
            {"justificativa": justificativa},
        ))

    def lancar(self, processo) -> Resultado:
        def chamada():
            # Como na tela: separa o processo para o painel de lançamento e marca como lançado lá.
            separar = self.sessao.post(reverse("pagamentos:separar_para_lancamento_bancario_action"),
                                       {"processos_selecionados": [processo.pk]}, seguir=False)
            if not separar.ok:
                return separar
            return self.sessao.submeter(reverse("pagamentos:lancamento_bancario_list"),
                                        reverse("pagamentos:marcar_como_lancado_action"),
                                        {"processo_id": processo.pk})
        return self._transicao("lancar", processo, chamada)

    def desfazer_lancamento(self, processo) -> Resultado:
        """Botão "Desfazer lançamento" do painel de lançamento bancário.

        O painel só lista os processos da rodada guardada na sessão; se o operador já separou
        outra rodada, ele precisa separar o processo de novo para ver o botão (fica anotado).
        """
        painel = reverse("pagamentos:lancamento_bancario_list")
        acao = reverse("pagamentos:desmarcar_lancamento_action")
        observacao = ""

        def chamada():
            nonlocal observacao
            tela = self.sessao.get(painel, follow=True)
            lancados = getattr(tela, "_html", "").partition("Lançados (")[2]
            if f'name="processo_id" value="{processo.pk}"' not in lancados:
                observacao = ("o painel de lançamento não mostrava o processo (rodada da sessão era outra); "
                              "foi preciso separá-lo de novo para desfazer")
                self.sessao.post(reverse("pagamentos:separar_para_lancamento_bancario_action"),
                                 {"processos_selecionados": [processo.pk]}, seguir=False)
            return self.sessao.submeter(painel, acao, {"processo_id": processo.pk})

        resultado = self._transicao("desfazer_lancamento", processo, chamada)
        if observacao and not resultado.observacao:
            resultado.observacao = observacao
        return resultado

    def cancelar(self, processo, justificativa: str) -> Resultado:
        """Card "Cancelar" do processo: tela de confirmação com justificativa obrigatória."""
        return self._transicao("cancelar", processo, lambda: self.sessao.submeter(
            reverse("pagamentos:cancelar_processo_spoke_detail", args=[processo.pk]),
            reverse("pagamentos:cancelar_processo_action", args=[processo.pk]),
            {"justificativa": justificativa},
        ))

    def registrar_comprovante(self, processo, *, pdf: bytes, valor_pago: Decimal, data_pagamento) -> Resultado:
        temp = default_storage.save(f"temp/temp_comprovante_sim{uuid.uuid4().hex[:6]}_pag1.pdf", ContentFile(pdf))
        return self._transicao("registrar_comprovante", processo, lambda: self.sessao.post_json(
            reverse("pagamentos:api_vincular_comprovantes"),
            {"processo_id": processo.pk, "comprovantes": [{
                "temp_path": temp, "valor_pago": str(valor_pago), "data_pagamento": data_pagamento.isoformat(),
                "credor_nome": processo.credor.nome, "numero_comprovante": f"SIM{processo.pk}",
            }]},
        ))

    def _fila_e_aprovar(self, acao, processo, iniciar_url, aprovar_url, dados_iniciar) -> Resultado:
        def chamada():
            inicio = self.sessao.post(iniciar_url, dados_iniciar, seguir=False)
            if not inicio.location:
                return inicio
            return self.sessao.submeter(inicio.location, aprovar_url)
        return self._transicao(acao, processo, chamada)

    def conferir(self, processo) -> Resultado:
        return self._fila_e_aprovar("conferir", processo, reverse("pagamentos:iniciar_conferencia_action"),
                                    reverse("pagamentos:aprovar_conferencia_action", args=[processo.pk]),
                                    {"processo_ids": [processo.pk]})

    def contabilizar(self, processo) -> Resultado:
        return self._fila_e_aprovar("contabilizar", processo, reverse("pagamentos:iniciar_contabilizacao_action"),
                                    reverse("pagamentos:aprovar_contabilizacao_action", args=[processo.pk]),
                                    {"processo_ids": [processo.pk]})

    def criar_reuniao(self, numero: int, trimestre: str, data) -> Resposta:
        return self.sessao.submeter(
            reverse("pagamentos:reunioes_list"), reverse("pagamentos:gerenciar_reunioes_action"),
            {"numero": str(numero), "trimestre_referencia": trimestre, "data_reuniao": data.isoformat()},
        )

    def _montar_pauta(self, processos: list, reuniao):
        fora = [p.pk for p in processos if p.reuniao_conselho_id != reuniao.pk]
        if not fora:
            return None
        return self.sessao.submeter(
            reverse("pagamentos:montar_pauta_reuniao_detail", args=[reuniao.pk]),
            reverse("pagamentos:montar_pauta_reuniao_action", args=[reuniao.pk]),
            {"processos_selecionados": fora},
        )

    def pautar_no_conselho(self, processos: list, reuniao) -> list[Resultado]:
        """Só põe os processos na pauta da reunião (tela Montar pauta), sem deliberar."""
        antes = {p.pk: p.estado for p in processos}
        pauta = self._montar_pauta(processos, reuniao)
        resultados = []
        for p in processos:
            resultado = self._resultado("pautar_conselho", p, pauta, antes[p.pk])
            p.refresh_from_db()
            if p.reuniao_conselho_id != reuniao.pk:
                resultado.ok = False
                resultado.observacao = "o processo não entrou na pauta"
            resultados.append(resultado)
        return resultados

    def aprovar_conselho_em_reuniao(self, processos: list, reuniao) -> list[Resultado]:
        """Monta a pauta com os processos (os que ainda não estão nela), inicia a análise e aprova cada um."""
        antes = {p.pk: p.estado for p in processos}
        pauta = self._montar_pauta(processos, reuniao)
        if pauta is not None and not pauta.ok:
            return [self._resultado("aprovar_conselho", p, pauta, antes[p.pk]) for p in processos]
        inicio = self.sessao.post(reverse("pagamentos:iniciar_conselho_reuniao_action", args=[reuniao.pk]),
                                  {"processo_ids": [p.pk for p in processos]}, seguir=False)
        resultados = []
        for p in processos:
            if not inicio.location:
                resultados.append(self._resultado("aprovar_conselho", p, inicio, antes[p.pk]))
                continue
            pagina = reverse("pagamentos:conselho_processo_detail", args=[p.pk])
            resposta = self.sessao.submeter(pagina, reverse("pagamentos:aprovar_conselho_action", args=[p.pk]))
            resultados.append(self._resultado("aprovar_conselho", p, resposta, antes[p.pk]))
        return resultados

    def arquivar(self, processo) -> Resultado:
        return self._transicao("arquivar", processo, lambda: self.sessao.submeter(
            reverse("pagamentos:arquivar_processo_detail", args=[processo.pk]),
            reverse("pagamentos:arquivar_processo_action", args=[processo.pk]),
        ))

    # Transições do YAML que o Balcão sabe executar pela tela. Uma ação disponível que não está
    # aqui vira achado "transição sem tela mapeada".
    ACOES_MAPEADAS = {
        "empenhar", "avancar_para_pagamento", "enviar_para_autorizacao", "autorizar", "recusar_autorizacao",
        "lancar", "desfazer_lancamento", "registrar_comprovante", "cancelar", "conferir", "contabilizar", "aprovar_conselho", "arquivar",
        "recusar_contabilizacao", "recusar_conselho", "revogar_autorizacao",
    }


def reuniao_aberta():
    return ReuniaoConselho.objects.filter(status="AGENDADA").order_by("-numero").first()
