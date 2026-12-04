"""Acoes POST da etapa de documentos fiscais do cadastro."""

import json
import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import permission_required
from django.contrib.contenttypes.models import ContentType
from django.db import DatabaseError, transaction
from django.db.models import Sum
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST
from pypdf.errors import PdfReadError

from apps.cadastros.models import Credor
from apps.pagamentos.domain_models import (
    Boleto_Bancario,
    DocumentoProcesso,
    Pendencia,
    Processo,
    ProcessoStatus,
    StatusChoicesPendencias,
    TiposDePendencias,
)
from apps.retencoes.models import (
    CodigosImposto,
    DocumentoFiscal,
    LiquidacaoDocumentoFiscal,
    RetencaoImposto,
    StatusChoicesRetencoes,
)
from commons.shared.text_tools import normalize_text

from ..helpers import (
    _redirect_seguro_ou_fallback,
    _salvar_processo_completo,
)
from .forms import (
    DocumentoFormSet,
    PendenciaFormSet,
    ProcessoCapaEdicaoForm,
    ProcessoForm,
)
from .helpers import obter_contexto_edicao, processar_pdf_boleto

logger = logging.getLogger(__name__)

PENDENCIA_ACAO_STATUS = {
    "resolver": "RESOLVIDO",
    "excluir": "EXCLUÍDO",
}


def _documento_eh_boleto_bancario(documento: DocumentoProcesso) -> bool:
    """Indica se o tipo documental corresponde a BOLETO BANCÁRIO."""
    if not documento.tipo:
        return False
    return normalize_text(documento.tipo.tipo_documento) == "BOLETO BANCARIO"


def _mensagens_validacao_formset_documentos(documento_formset: DocumentoFormSet) -> list[str]:
    """Consolida erros do formset em mensagens amigáveis por linha/campo."""
    mensagens = []

    non_form_errors = [str(err) for err in documento_formset.non_form_errors()]
    mensagens.extend(non_form_errors)

    for idx, form in enumerate(documento_formset.forms, start=1):
        if not form.errors:
            continue

        for campo, erros in form.errors.items():
            rotulo_campo = "linha" if campo == "__all__" else campo
            erros_linha = "; ".join(str(erro) for erro in erros)
            mensagens.append(f"Documento {idx} - {rotulo_campo}: {erros_linha}")

    return mensagens
def _salvar_formsets_em_transacao(*formsets):
    with transaction.atomic():
        for formset in formsets:
            formset.save()


def _status_bloqueia_gestao_fiscal(processo):
    """Bloqueia gestão fiscal no pós-pagamento, exceto quando há contingência ativa."""
    if processo.em_contingencia:
        return False

    if not processo.status:
        return False

    status_atual = (processo.status.opcao_status or "").upper()
    return status_atual in {
        ProcessoStatus.PAGO_EM_CONFERENCIA,
        ProcessoStatus.PAGO_A_CONTABILIZAR,
        ProcessoStatus.CONTABILIZADO_CONSELHO,
        ProcessoStatus.APROVADO_PENDENTE_ARQUIVAMENTO,
        ProcessoStatus.ARQUIVADO,
    }


def _atualizar_status_pendencia(pendencia: Pendencia, status_destino: str) -> None:
    """Atualiza o status da pendência com criação lazy do catálogo quando necessário."""
    status_obj, _ = StatusChoicesPendencias.objects.get_or_create(
        opcao_status__iexact=status_destino,
        defaults={"opcao_status": status_destino},
    )
    pendencia.status = status_obj
    pendencia.save(update_fields=["status"])


def _parse_bool(value, default=False):
    """Converte entradas comuns de frontend em booleano."""
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "on", "yes"}


def _erro_fiscal(mensagem, status=400):
    """Resposta de erro da gestão fiscal; o frontend exibe a chave ``message``."""
    return JsonResponse({"status": "error", "message": mensagem, "error": mensagem}, status=status)


def _id_opcional(valor):
    """Converte um id vindo do frontend; vazio vira None e texto inválido levanta ValueError."""
    if valor is None or not str(valor).strip():
        return None
    return int(str(valor).strip())


TIPOS_ISENCAO_VALIDOS = {"01", "02", "03", "99"}


def _atualizar_campos_nota(nota, body):
    """Atualiza campos básicos da nota e o fiscal de contrato da liquidação."""
    numero_nota = (body.get("numero_nota_fiscal") or "").strip()
    data_emissao = (body.get("data_emissao") or "").strip()
    valor_bruto_raw = body.get("valor_bruto")

    if not numero_nota:
        return _erro_fiscal("Número da nota fiscal é obrigatório.")
    if not data_emissao:
        return _erro_fiscal("Data de emissão é obrigatória.")

    try:
        nota.data_emissao = datetime.strptime(data_emissao, "%Y-%m-%d").date()  # noqa: DTZ007 — data sem horário, fuso irrelevante
    except ValueError:
        return _erro_fiscal("Data de emissão inválida.")

    try:
        valor_bruto = Decimal(str(valor_bruto_raw).replace(",", "."))
    except (TypeError, InvalidOperation):
        return _erro_fiscal("Valor bruto inválido.")

    if not valor_bruto.is_finite() or valor_bruto <= 0:
        return _erro_fiscal("Valor bruto deve ser maior que zero.")

    try:
        emitente_id = _id_opcional(body.get("nome_emitente"))
        fiscal_contrato_id = _id_opcional(body.get("fiscal_contrato"))
    except ValueError:
        return _erro_fiscal("Emitente ou fiscal do contrato inválido.")
    if emitente_id is not None and not Credor.objects.filter(pk=emitente_id).exists():
        return _erro_fiscal("Emitente não encontrado.")
    if fiscal_contrato_id is not None and not get_user_model().objects.filter(pk=fiscal_contrato_id).exists():
        return _erro_fiscal("Fiscal do contrato não encontrado.")

    is_isento = _parse_bool(body.get("is_rendimento_isento"), default=nota.is_rendimento_isento)
    tp_isencao = (body.get("tpIsencao") or "").strip() or None
    if is_isento and tp_isencao not in TIPOS_ISENCAO_VALIDOS:
        return _erro_fiscal("Informe o tipo de isenção do rendimento isento/imune.")

    nota.nome_emitente_id = emitente_id
    nota.serie_nota_fiscal = (body.get("serie_nota_fiscal") or "").strip() or None
    nota.numero_nota_fiscal = numero_nota
    nota.valor_bruto = valor_bruto
    nota.atestada = _parse_bool(body.get("atestada"), default=nota.atestada)
    nota.codigo_servico_inss = (body.get("codigo_servico_inss") or "").strip() or None
    nota.is_rendimento_isento = is_isento
    nota.tpIsencao = tp_isencao if is_isento else None
    nota.descIsencao = ((body.get("descIsencao") or "").strip() or None) if is_isento else None

    liquidacao, _ = LiquidacaoDocumentoFiscal.objects.get_or_create(documento_fiscal=nota)
    liquidacao.fiscal_contrato_id = fiscal_contrato_id
    liquidacao.save(update_fields=["fiscal_contrato", "updated_at"])

    return None


@require_POST
@permission_required("pagamentos.pode_editar_processos_pagamento", raise_exception=True)
def add_process_action(request: HttpRequest) -> HttpResponse:
    """Persiste a capa inicial do processo."""
    processo_form = ProcessoForm(request.POST, prefix="processo")
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER", "")
    trigger_a_empenhar = request.POST.get("trigger_a_empenhar") == "on"

    if not processo_form.is_valid():
        for field_errors in processo_form.errors.values():
            for err in field_errors:
                messages.error(request, err)
        messages.error(request, "Verifique os erros no formulário da capa do processo.")
        return redirect("pagamentos:processo_create")

    try:
        def mutator(processo_instancia):
            processo_instancia.definir_status_inicial(trigger_a_empenhar)

        processo = _salvar_processo_completo(processo_form, mutator_func=mutator)
        messages.success(
            request,
            f"Processo #{processo.id} inserido com sucesso! Complete documentos, fiscais e pendências na etapa de edição.",
        )
        return _redirect_seguro_ou_fallback(request, next_url, "pagamentos:processo_edit_detail", processo.id)
    except (DatabaseError, TypeError, ValueError):
        logger.exception("Erro crítico ao salvar processo na criação")
        messages.error(request, "Ocorreu um erro interno ao salvar no banco de dados.")
        return redirect("pagamentos:processo_create")


@require_POST
@permission_required("pagamentos.pode_editar_processos_pagamento", raise_exception=True)
def editar_processo_capa_action(request: HttpRequest, pk: int) -> HttpResponse:
    """Persiste alterações da capa do processo."""
    processo, _status_inicial, redirecionamento, somente_documentos = obter_contexto_edicao(request, pk)
    if redirecionamento:
        return redirecionamento
    if somente_documentos:
        messages.error(request, "Neste status, apenas documentos podem ser alterados. Use a tela específica de documentos.")
        return redirect("pagamentos:editar_processo_documentos_action", pk=pk)

    processo_form = ProcessoCapaEdicaoForm(request.POST, instance=processo, prefix="processo")
    next_url = request.POST.get("next") or ""

    if not processo_form.is_valid():
        messages.error(request, "Verifique os erros na capa do processo.")
        return redirect("pagamentos:processo_capa_detail", pk=pk)

    confirmar_extra = request.POST.get("confirmar_extra_orcamentario") == "on"
    try:
        def _mutator(proc):
            proc.converter_para_extraorcamentario(confirmar_extra)

        processo_saved = _salvar_processo_completo(processo_form, mutator_func=_mutator)
        messages.success(request, f"Capa do Processo #{processo_saved.id} atualizada com sucesso!")
        return _redirect_seguro_ou_fallback(request, next_url, "pagamentos:processo_edit_detail", processo_saved.id)
    except (DatabaseError, TypeError, ValueError):
        logger.exception("Erro ao atualizar capa do processo %s", pk)
        messages.error(request, "Erro interno ao salvar a capa do processo.")
        return redirect("pagamentos:processo_capa_detail", pk=pk)


@require_POST
@permission_required("pagamentos.pode_editar_processos_pagamento", raise_exception=True)
def editar_processo_documentos_action(request: HttpRequest, pk: int) -> HttpResponse:
    """Persiste anexos e documentos orçamentários do processo."""
    processo, _, redirecionamento, _ = obter_contexto_edicao(request, pk)
    if redirecionamento:
        return redirecionamento

    documento_formset = DocumentoFormSet(request.POST, request.FILES, instance=processo, prefix="documento")
    next_url = request.POST.get("next") or ""

    if not documento_formset.is_valid():
        erros_validacao = _mensagens_validacao_formset_documentos(documento_formset)
        if erros_validacao:
            for erro in erros_validacao[:5]:
                messages.error(request, erro)
            if len(erros_validacao) > 5:
                messages.error(
                    request,
                    f"Existem mais {len(erros_validacao) - 5} erro(s) de validação nos documentos.",
                )
        else:
            messages.error(request, "Verifique os erros nos documentos.")

        logger.warning(
            "Validação do formset de documentos falhou para processo_id=%s erros=%s",
            pk,
            documento_formset.errors,
        )
        return redirect("pagamentos:processo_documentos_detail", pk=pk)

    try:
        _salvar_formsets_em_transacao(documento_formset)
        messages.success(request, f"Documentos do Processo #{pk} atualizados com sucesso!")
        return _redirect_seguro_ou_fallback(request, next_url, "pagamentos:processo_edit_detail", pk)
    except (DatabaseError, TypeError, ValueError, OSError):
        logger.exception("Erro ao atualizar documentos do processo %s", pk)
        messages.error(request, "Erro interno ao salvar os documentos.")
        return redirect("pagamentos:processo_documentos_detail", pk=pk)


@require_POST
@permission_required("pagamentos.pode_editar_processos_pagamento", raise_exception=True)
def extrair_codigo_barras_documento_action(request: HttpRequest, pk: int, documento_id: int) -> HttpResponse:
    """Extrai e persiste o código de barras de um documento já anexado ao processo."""
    processo, _, redirecionamento, _ = obter_contexto_edicao(request, pk)
    if redirecionamento:
        return redirecionamento

    documento = get_object_or_404(DocumentoProcesso, id=documento_id, processo=processo)

    if not _documento_eh_boleto_bancario(documento):
        messages.warning(request, "Extração permitida apenas para documentos do tipo BOLETO BANCÁRIO.")
        return redirect("pagamentos:editar_processo_documentos_action", pk=pk)

    if not documento.arquivo:
        messages.error(request, "Documento sem arquivo para extração de código de barras.")
        return redirect("pagamentos:editar_processo_documentos_action", pk=pk)

    try:
        with documento.arquivo.open("rb") as arquivo_pdf:
            dados = processar_pdf_boleto(arquivo_pdf) or {}
        codigo_barras = (dados.get("codigo_barras") or "").strip()
        if not codigo_barras:
            messages.warning(request, "Não foi possível localizar linha digitável válida neste documento.")
            return redirect("pagamentos:processo_documentos_detail", pk=pk)

        with transaction.atomic():
            boleto = Boleto_Bancario.objects.filter(pk=documento.pk).first()
            if boleto is None:
                boleto = Boleto_Bancario(
                    pk=documento.pk,
                    documentoprocesso_ptr=documento,
                    processo=documento.processo,
                    tipo=documento.tipo,
                    ordem=documento.ordem,
                    arquivo=documento.arquivo,
                    imutavel=documento.imutavel,
                    codigo_barras=codigo_barras,
                )
                boleto.save(force_insert=True)
            else:
                boleto.codigo_barras = codigo_barras
                boleto.save(update_fields=["codigo_barras"])

        messages.success(request, "Código de barras extraído com sucesso.")
    except (PdfReadError, OSError, TypeError, ValueError):
        logger.exception(
            "Erro ao extrair código de barras do documento %s do processo %s",
            documento_id,
            pk,
        )
        messages.error(request, "Erro ao processar o PDF para extração do código de barras.")

    return redirect("pagamentos:processo_documentos_detail", pk=pk)


def _extrair_e_persistir_barcode(documento: DocumentoProcesso) -> bool:
    """Extrai e persiste código de barras de um único DocumentoProcesso do tipo boleto.

    Retorna True em caso de sucesso, False se não foi possível extrair ou salvar.
    Não propaga exceções — o chamador decide como contabilizar.
    """
    if not documento.arquivo:
        return False
    try:
        with documento.arquivo.open("rb") as arquivo_pdf:
            dados = processar_pdf_boleto(arquivo_pdf) or {}
        codigo_barras = (dados.get("codigo_barras") or "").strip()
        if not codigo_barras:
            return False
        with transaction.atomic():
            boleto = Boleto_Bancario.objects.filter(pk=documento.pk).first()
            if boleto is None:
                boleto = Boleto_Bancario(
                    pk=documento.pk,
                    documentoprocesso_ptr=documento,
                    processo=documento.processo,
                    tipo=documento.tipo,
                    ordem=documento.ordem,
                    arquivo=documento.arquivo,
                    imutavel=documento.imutavel,
                    codigo_barras=codigo_barras,
                )
                boleto.save(force_insert=True)
            else:
                boleto.codigo_barras = codigo_barras
                boleto.save(update_fields=["codigo_barras"])
        return True
    except (PdfReadError, OSError, TypeError, ValueError):
        logger.exception("Falha ao extrair código de barras do documento %s", documento.pk)
        return False


@require_POST
@permission_required("pagamentos.pode_editar_processos_pagamento", raise_exception=True)
def extrair_codigos_barras_lote_action(request: HttpRequest, pk: int) -> HttpResponse:
    """Extrai e persiste códigos de barras de todos os documentos BOLETO BANCÁRIO do processo."""
    processo, _, redirecionamento, _ = obter_contexto_edicao(request, pk)
    if redirecionamento:
        return redirecionamento

    boletos = (
        processo.documentos.select_related("tipo")
        .filter(arquivo__isnull=False)
        .exclude(arquivo="")
    )
    boletos = [doc for doc in boletos if _documento_eh_boleto_bancario(doc)]

    total = len(boletos)
    if total == 0:
        messages.warning(request, "Nenhum documento do tipo BOLETO BANCÁRIO com arquivo encontrado neste processo.")
        return redirect("pagamentos:editar_processo_documentos_action", pk=pk)

    sucessos = sum(1 for doc in boletos if _extrair_e_persistir_barcode(doc))
    falhas = total - sucessos

    if falhas == 0:
        messages.success(
            request,
            f"{total} boleto(s) processado(s): {sucessos} extraído(s) com sucesso, {falhas} falha(s).",
        )
    elif sucessos == 0:
        messages.error(
            request,
            f"{total} boleto(s) processado(s): {sucessos} extraído(s) com sucesso, {falhas} falha(s).",
        )
    else:
        messages.warning(
            request,
            f"{total} boleto(s) processado(s): {sucessos} extraído(s) com sucesso, {falhas} falha(s).",
        )

    return redirect("pagamentos:editar_processo_documentos_action", pk=pk)


@require_POST
@permission_required("pagamentos.pode_editar_processos_pagamento", raise_exception=True)
def editar_processo_pendencias_action(request: HttpRequest, pk: int) -> HttpResponse:
    """Persiste pendências administrativas do processo."""
    processo, _, redirecionamento, somente_documentos = obter_contexto_edicao(request, pk)
    if redirecionamento:
        return redirecionamento
    if somente_documentos:
        messages.error(request, "Neste status, apenas documentos podem ser alterados.")
        return redirect("pagamentos:processo_documentos_detail", pk=pk)

    row_action = (request.POST.get("pendencia_action") or "").strip().lower()
    pendencia_id = request.POST.get("pendencia_id")

    if row_action in PENDENCIA_ACAO_STATUS and not pendencia_id:
        messages.error(request, "Não foi possível identificar a pendência selecionada.")
        return redirect("pagamentos:processo_pendencias_detail", pk=pk)

    if row_action in PENDENCIA_ACAO_STATUS and pendencia_id:
        pendencia = get_object_or_404(Pendencia, id=pendencia_id, processo=processo)
        status_destino = PENDENCIA_ACAO_STATUS[row_action]

        try:
            _atualizar_status_pendencia(pendencia, status_destino)
            messages.success(request, f"Pendência #{pendencia.id} marcada como {status_destino}.")
        except (DatabaseError, TypeError, ValueError):
            logger.exception("Erro ao atualizar status da pendência %s do processo %s", pendencia_id, pk)
            messages.error(request, "Erro interno ao atualizar o status da pendência.")

        return redirect("pagamentos:processo_pendencias_detail", pk=pk)

    pendencia_formset = PendenciaFormSet(request.POST, instance=processo, prefix="pendencia")
    next_url = request.POST.get("next") or ""

    if not pendencia_formset.is_valid():
        messages.error(request, "Verifique os erros nas pendências.")
        return redirect("pagamentos:processo_pendencias_detail", pk=pk)

    try:
        _salvar_formsets_em_transacao(pendencia_formset)
        messages.success(request, f"Pendências do Processo #{pk} atualizadas com sucesso!")
        return _redirect_seguro_ou_fallback(request, next_url, "pagamentos:processo_edit_detail", pk)
    except (DatabaseError, TypeError, ValueError):
        logger.exception("Erro ao atualizar pendências do processo %s", pk)
        messages.error(request, "Erro interno ao salvar as pendências.")
        return redirect("pagamentos:processo_pendencias_detail", pk=pk)


def _content_types_documento():
    """ContentTypes sob os quais um documento do processo pode estar vinculado a uma nota fiscal.

    ``BoletoBancario`` herda de ``DocumentoProcesso`` (mesma pk); notas antigas podem ter sido
    vinculadas ao boleto, as novas são vinculadas ao documento genérico.
    """
    return [ContentType.objects.get_for_model(DocumentoProcesso), ContentType.objects.get_for_model(Boleto_Bancario)]


def notas_fiscais_por_documento(processo):
    """Mapeia ``documento_id -> DocumentoFiscal`` das notas vinculadas a documentos do processo."""
    notas = (
        DocumentoFiscal.objects.filter(processo=processo, content_type__in=_content_types_documento())
        .select_related("nome_emitente", "liquidacao__fiscal_contrato")
        .prefetch_related("retencoes__codigo", "retencoes__beneficiario")
        .order_by("id")
    )
    mapa = {}
    for nota in notas:
        mapa.setdefault(nota.object_id, nota)
    return mapa


MENSAGEM_FISCAL_BLOQUEADO = "Gestão fiscal bloqueada no pós-pagamento. Use contingência para ajustes auditáveis."
MENSAGEM_RETENCAO_AGRUPADA = (
    "Há retenções desta nota já agrupadas em processo de recolhimento de impostos; "
    "elas não podem ser alteradas nem removidas por aqui."
)


@permission_required("pagamentos.pode_editar_processos_pagamento", raise_exception=True)
@require_POST
@transaction.atomic
def toggle_documento_fiscal_action(request, processo_pk, documento_pk):
    """Alterna o vínculo fiscal de um documento do processo."""
    processo = get_object_or_404(Processo.objects.select_for_update(), id=processo_pk)

    if _status_bloqueia_gestao_fiscal(processo):
        return JsonResponse({"status": "blocked", "message": MENSAGEM_FISCAL_BLOQUEADO}, status=409)

    doc = get_object_or_404(DocumentoProcesso, id=documento_pk, processo=processo)

    nota = DocumentoFiscal.objects.filter(
        processo=processo, content_type__in=_content_types_documento(), object_id=doc.id
    ).first()

    if nota is not None:
        if nota.retencoes.filter(processo_pagamento__isnull=False).exists():
            return JsonResponse({"status": "blocked", "message": MENSAGEM_RETENCAO_AGRUPADA}, status=409)
        nota.retencoes.all().delete()
        nota.delete()
        _sincronizar_totais_processo_fiscal(processo)
        logger.info(
            "mutation=remove_documento_fiscal processo_id=%s documento_pk=%s user_id=%s",
            processo.pk, documento_pk, request.user.pk
        )
        return JsonResponse({"status": "removed", "message": "Documento fiscal removido."})

    nota = DocumentoFiscal.objects.create(
        processo=processo,
        content_type=ContentType.objects.get_for_model(DocumentoProcesso),
        object_id=doc.id,
        numero_nota_fiscal=f"DOC-{doc.ordem}",
        data_emissao=timezone.localdate(),
        valor_bruto=Decimal(0),
        valor_liquido=Decimal(0),
    )
    _sincronizar_totais_processo_fiscal(processo)
    logger.info(
        "mutation=create_documento_fiscal processo_id=%s documento_pk=%s user_id=%s nota_id=%s",
        processo.pk, documento_pk, request.user.pk, nota.pk
    )
    return JsonResponse(
        {
            "status": "created",
            "nota_id": nota.id,
            "message": "Documento marcado como fiscal.",
        }
    )


class _ErroGestaoFiscal(Exception):
    """Interrompe a gravação fiscal e desfaz a transação, devolvendo a resposta de erro."""

    def __init__(self, resposta):
        super().__init__(resposta)
        self.resposta = resposta


@permission_required("pagamentos.pode_editar_processos_pagamento", raise_exception=True)
@require_POST
def salvar_nota_fiscal_action(request, processo_pk, nota_pk):
    """Salva os dados da nota fiscal, retenções e pendência de ateste."""
    try:
        body = json.loads(request.body)
    except (ValueError, AttributeError):
        return _erro_fiscal("JSON inválido.")
    if not isinstance(body, dict):
        return _erro_fiscal("JSON inválido.")

    try:
        with transaction.atomic():
            processo = get_object_or_404(Processo.objects.select_for_update(), id=processo_pk)
            if _status_bloqueia_gestao_fiscal(processo):
                return JsonResponse({"status": "blocked", "message": MENSAGEM_FISCAL_BLOQUEADO}, status=409)

            nota = get_object_or_404(DocumentoFiscal.objects.select_for_update(), id=nota_pk, processo=processo)

            erro = _atualizar_campos_nota(nota, body)
            if erro:
                raise _ErroGestaoFiscal(erro)
            nota.save()

            erro = _salvar_retencoes(nota, body)
            if erro:
                raise _ErroGestaoFiscal(erro)

            _sincronizar_totais_processo_fiscal(processo)
            _atualizar_pendencia_ateste(processo, nota)
    except _ErroGestaoFiscal as exc:
        # Nada do que foi alterado antes do erro (nota, liquidação) é persistido.
        return exc.resposta

    logger.info(
        "mutation=salvar_nota_fiscal processo_id=%s nota_id=%s user_id=%s",
        processo.pk, nota.pk, request.user.pk
    )
    return JsonResponse({"status": "ok", "message": "Nota fiscal salva com sucesso."})


def _decimal_opcional(valor):
    if valor is None or not str(valor).strip():
        return None
    numero = Decimal(str(valor).replace(",", "."))
    if not numero.is_finite():
        raise InvalidOperation
    return numero


def _ler_retencoes_do_payload(body):
    """Valida as linhas de retenção do payload; devolve (linhas, resposta_de_erro)."""
    colunas = [body.get(chave) or [] for chave in
               ("imposto_codes", "imposto_rendimentos", "imposto_values", "imposto_beneficiarios")]
    if not all(isinstance(coluna, list) for coluna in colunas):
        return None, _erro_fiscal("Formato das retenções inválido.")
    tamanho = max(len(coluna) for coluna in colunas)
    colunas = [coluna + [""] * (tamanho - len(coluna)) for coluna in colunas]

    linhas = []
    for codigo_raw, rendimento_raw, valor_raw, beneficiario_raw in zip(*colunas):
        if not str(codigo_raw or "").strip() and not str(valor_raw or "").strip():
            continue  # linha em branco no formulário
        if not str(codigo_raw or "").strip() or not str(valor_raw or "").strip():
            return None, _erro_fiscal("Cada retenção precisa de código de imposto e valor retido.")
        try:
            codigo_id = int(str(codigo_raw).strip())
            beneficiario_id = _id_opcional(beneficiario_raw)
            rendimento = _decimal_opcional(rendimento_raw)
            valor = _decimal_opcional(valor_raw)
        except (ValueError, TypeError, InvalidOperation):
            return None, _erro_fiscal(
                f"Erro ao processar o imposto {codigo_raw}: verifique se os valores numéricos são válidos."
            )
        if valor < 0 or (rendimento is not None and rendimento < 0):
            return None, _erro_fiscal("Valores de retenção e base de cálculo não podem ser negativos.")
        linhas.append((codigo_id, rendimento, valor, beneficiario_id))

    codigos = {linha[0] for linha in linhas}
    if len(CodigosImposto.objects.filter(pk__in=codigos)) != len(codigos):
        return None, _erro_fiscal("Código de imposto não encontrado.")
    beneficiarios = {linha[3] for linha in linhas if linha[3] is not None}
    if Credor.objects.filter(pk__in=beneficiarios).count() != len(beneficiarios):
        return None, _erro_fiscal("Beneficiário da retenção não encontrado.")
    return linhas, None


def _salvar_retencoes(nota, body):
    """Altera retenções existentes em-place e cria/remove conforme o payload recebido.

    Retenções já agrupadas em processo de recolhimento são imutáveis por esta via.
    """
    incoming, erro = _ler_retencoes_do_payload(body)
    if erro:
        return erro

    total_retido = sum((linha[2] for linha in incoming), Decimal(0))
    if total_retido > (nota.valor_bruto or 0):
        return _erro_fiscal("O total retido não pode ser maior que o valor bruto da nota.")

    existing = list(nota.retencoes.select_for_update().order_by("id"))

    def _inalterada(ret, linha):
        codigo_id, rendimento, valor, beneficiario_id = linha
        return (
            ret.codigo_id == codigo_id and ret.rendimento_tributavel == rendimento
            and ret.valor == valor and ret.beneficiario_id == beneficiario_id
        )

    alteradas = [ret for ret, linha in zip(existing, incoming) if not _inalterada(ret, linha)]
    removidas = existing[len(incoming):]
    if any(ret.processo_pagamento_id for ret in alteradas + removidas):
        return _erro_fiscal(MENSAGEM_RETENCAO_AGRUPADA, status=409)

    # Resolve the "A RETER" status once, only if new records will be created.
    status_a_reter = None
    if len(incoming) > len(existing):
        status_a_reter, _ = StatusChoicesRetencoes.objects.get_or_create(
            status_choice__iexact="A RETER",
            defaults={"status_choice": "A RETER"},
        )

    # Update in-place — preserves IDs and HistoricalRecords.
    for ret, (codigo_id, rendimento_valor, imposto_valor, beneficiario_id) in zip(existing, incoming):
        if ret not in alteradas:
            continue
        ret.codigo_id = codigo_id
        ret.rendimento_tributavel = rendimento_valor
        ret.valor = imposto_valor
        ret.beneficiario_id = beneficiario_id
        # save() recalcula a competência pela regra do código e pelas datas da nota.
        ret.save(update_fields=["codigo_id", "rendimento_tributavel", "valor", "beneficiario_id", "competencia"])

    # Os demais campos da nota (ex.: data de emissão) podem ter mudado: recalcula a competência.
    for ret in existing[: len(incoming)]:
        if ret not in alteradas:
            ret.save(update_fields=["competencia"])

    # Create new rows beyond the existing count.
    for codigo_id, rendimento_valor, imposto_valor, beneficiario_id in incoming[len(existing):]:
        RetencaoImposto.objects.create(
            nota_fiscal=nota,
            codigo_id=codigo_id,
            rendimento_tributavel=rendimento_valor,
            valor=imposto_valor,
            beneficiario_id=beneficiario_id,
            status=status_a_reter,
        )

    # Delete rows that were removed on the frontend.
    for ret in removidas:
        ret.delete()

    total_retencoes = nota.retencoes.aggregate(total=Sum("valor"))["total"] or 0
    nota.valor_liquido = (nota.valor_bruto or 0) - total_retencoes
    nota.save(update_fields=["valor_liquido"])

    return None


def _sincronizar_totais_processo_fiscal(processo):
    """Sincroniza valores do processo com base nas notas fiscais e retenções associadas."""
    total_bruto = processo.notas_fiscais.aggregate(total=Sum("valor_bruto"))["total"] or Decimal(0)
    total_retencoes = RetencaoImposto.objects.filter(nota_fiscal__processo=processo).aggregate(total=Sum("valor"))["total"] or Decimal(0)
    processo.valor_bruto = total_bruto
    processo.valor_liquido = total_bruto - total_retencoes
    processo.save(update_fields=["valor_bruto", "valor_liquido"])


def _atualizar_pendencia_ateste(processo, nota):
    """Cria ou remove a pendência de ateste de liquidação conforme o estado da nota."""
    tipo_pendencia, _ = TiposDePendencias.objects.get_or_create(
        tipo_pendencia__iexact="ATESTE DE LIQUIDAÇÃO",
        defaults={"tipo_pendencia": "ATESTE DE LIQUIDAÇÃO"},
    )

    if not nota.atestada:
        status_pendencia, _ = StatusChoicesPendencias.objects.get_or_create(
            opcao_status__iexact="A RESOLVER",
            defaults={"opcao_status": "A RESOLVER"},
        )
        if not processo.pendencias.filter(tipo=tipo_pendencia).exists():
            Pendencia.objects.create(
                processo=processo,
                tipo=tipo_pendencia,
                descricao="DOCUMENTO PENDENTE DE ATESTE DE FISCAL DE CONTRATO",
                status=status_pendencia,
            )
    else:
        outras_nao_atestadas = processo.notas_fiscais.filter(atestada=False).exclude(id=nota.id).exists()
        if not outras_nao_atestadas:
            processo.pendencias.filter(tipo=tipo_pendencia).delete()


__all__ = [
    "_status_bloqueia_gestao_fiscal",
    "add_process_action",
    "editar_processo_capa_action",
    "editar_processo_documentos_action",
    "editar_processo_pendencias_action",
    "notas_fiscais_por_documento",
    "salvar_nota_fiscal_action",
    "toggle_documento_fiscal_action",
]
