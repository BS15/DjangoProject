"""Ações POST da etapa de comprovantes de pagamento."""

import logging

logger = logging.getLogger(__name__)

import json
import re

from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from apps.pagamentos.domain_models import (
    DocumentoProcesso,
    Processo,
    ProcessoStatus,
    TiposDeDocumento,
)
from apps.pagamentos.domain_models.documentos import ComprovanteDePagamento

__all__ = []


# Páginas geradas por commons.shared.pdf_tools.split_pdf_to_temp_pages. Qualquer outro caminho
# vindo do navegador é recusado: o storage guarda documentos de todos os processos (BUG-032).
_RE_TEMP_COMPROVANTE = re.compile(r"temp/temp_comprovante_[A-Za-z0-9_-]+\.pdf")


def _erro(mensagem):
    return JsonResponse({"sucesso": False, "erro": mensagem})


def _validar_comprovantes(comprovantes):
    """Confere cada comprovante confirmado antes de gravar qualquer coisa.

    Devolve a mensagem de erro, ou None. Nenhum item é descartado em silêncio (BUG-037).
    """
    if not isinstance(comprovantes, list) or not all(isinstance(c, dict) for c in comprovantes):
        return "Formato de comprovantes inválido."
    invalidos, ausentes = [], []
    for idx, comprovante in enumerate(comprovantes, start=1):
        temp_path = str(comprovante.get("temp_path") or "")
        if not _RE_TEMP_COMPROVANTE.fullmatch(temp_path):
            invalidos.append(temp_path or f"item {idx}")
        elif not default_storage.exists(temp_path):
            ausentes.append(temp_path)
    if invalidos:
        return "Arquivo de comprovante inválido: " + ", ".join(invalidos) + "."
    if ausentes:
        return (
            "Arquivo de comprovante não encontrado (reenvie o PDF do banco): " + ", ".join(ausentes) + "."
        )
    return None


@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
@require_POST
def vincular_comprovantes_action(request):
    """Anexa os comprovantes confirmados ao processo e o avança para PAGO - EM CONFERÊNCIA.

    Toda resposta é JSON (o painel lê ``sucesso``/``erro``); uma recusa do turnpike desfaz
    a gravação inteira.
    """
    try:
        dados = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _erro("JSON inválido no corpo da requisição.")
    if not isinstance(dados, dict):
        return _erro("JSON inválido no corpo da requisição.")

    processo_id = dados.get("processo_id")
    comprovantes = dados.get("comprovantes") or []
    if not processo_id:
        return _erro("ID do processo não informado.")
    if not comprovantes:
        return _erro("Nenhum comprovante enviado.")

    processo = None
    if str(processo_id).isdigit():
        processo = Processo.objects.select_related("status").filter(pk=processo_id).first()
    if processo is None:
        return _erro(f"Processo #{processo_id} não encontrado.")
    if not processo.status or processo.status.opcao_status.upper() != ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE:
        return _erro(f"Processo #{processo_id} não está no status correto. Status atual: {processo.status}")

    erro = _validar_comprovantes(comprovantes)
    if erro:
        return _erro(erro)

    tipo_comprovante, _ = TiposDeDocumento.objects.get_or_create(
        tipo_documento__iexact="Comprovante de Pagamento",
        defaults={"tipo_documento": "Comprovante de Pagamento"},
    )
    data_pagamento_processo = next((c.get("data_pagamento") for c in comprovantes if c.get("data_pagamento")), None)

    try:
        with transaction.atomic():
            # Revalida sob lock: duas submissões simultâneas não podem baixar o processo duas vezes (BUG-035).
            processo = Processo.objects.select_for_update().select_related("status").get(pk=processo.pk)
            if (processo.status.opcao_status or "").upper() != ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE:
                return _erro(
                    f"Processo #{processo_id} já foi baixado ou mudou de status. Status atual: {processo.status}"
                )
            for idx, comprovante in enumerate(comprovantes, start=1):
                with default_storage.open(comprovante["temp_path"]) as temp_file:
                    conteudo_arquivo = temp_file.read()
                nome_arquivo = f"Comprovante_Proc_{processo.id}_{idx}.pdf"
                DocumentoProcesso.objects.create(
                    processo=processo,
                    arquivo=ContentFile(conteudo_arquivo, name=nome_arquivo),
                    tipo=tipo_comprovante,
                    ordem=99,
                )
                ComprovanteDePagamento.objects.create(
                    processo=processo,
                    credor_nome=comprovante.get("credor_nome") or "",
                    valor_pago=comprovante.get("valor_pago"),
                    data_pagamento=comprovante.get("data_pagamento") or None,
                    numero_comprovante=comprovante.get("numero_comprovante") or None,
                    arquivo=ContentFile(conteudo_arquivo, name=nome_arquivo),
                    tipo=tipo_comprovante,
                )

            # Antes da transição: depois dela o processo está selado (pós-pagamento).
            if data_pagamento_processo:
                processo.data_pagamento = data_pagamento_processo
                processo.save(update_fields=["data_pagamento"])
                for nota in processo.notas_fiscais.all():
                    for retencao in nota.retencoes.filter(codigo__regra_competencia="pagamento"):
                        retencao.save(update_fields=["competencia"])

            processo.avancar_status(ProcessoStatus.PAGO_EM_CONFERENCIA, usuario=request.user)
    except ValidationError as exc:
        # Turnpike (ex.: soma dos comprovantes ≠ valor líquido) ou dado inválido: nada foi gravado.
        return _erro(" ".join(exc.messages))
    except (OSError, TypeError, ValueError) as exc:
        logger.exception("Erro ao vincular comprovantes no processo %s", processo_id)
        return _erro(str(exc))

    logger.info("mutation=vincular_comprovantes processo_id=%s user_id=%s", processo_id, request.user.pk)
    for comprovante in comprovantes:
        try:
            default_storage.delete(comprovante["temp_path"])
        except (FileNotFoundError, OSError) as exc:
            logger.warning("Falha ao remover arquivo temporário %s: %s", comprovante["temp_path"], exc)
    return JsonResponse(
        {
            "sucesso": True,
            "mensagem": f'Processo #{processo_id} baixado com sucesso! Status alterado para "PAGO - EM CONFERÊNCIA".',
        }
    )
