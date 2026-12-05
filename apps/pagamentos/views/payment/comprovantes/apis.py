"""Endpoints API da etapa de comprovantes de pagamento."""

import logging
import re

import magic
from django.conf import settings
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.http import Http404, JsonResponse
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from apps.pagamentos.views.security import resposta_x_accel
from commons.shared.pdf_tools import split_pdf_to_temp_pages

from .actions import vincular_comprovantes_action as api_vincular_comprovantes
from .helpers import processar_pdf_comprovantes

logger = logging.getLogger(__name__)

# Nome dos arquivos gerados por split_pdf_to_temp_pages (o storage pode acrescentar sufixo).
_RE_NOME_TEMPORARIO = re.compile(r"temp_comprovante_[A-Za-z0-9_-]+\.pdf")


@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
@xframe_options_sameorigin
def comprovante_temporario_view(request, nome):
    """Entrega uma página fatiada de temp/ para pré-visualização antes do vínculo."""
    if not _RE_NOME_TEMPORARIO.fullmatch(nome):
        raise Http404("Arquivo temporário inválido.")
    caminho = f"temp/{nome}"
    if not default_storage.exists(caminho):
        raise Http404("Arquivo temporário não encontrado (expirado ou já vinculado).")
    return resposta_x_accel(caminho, nome)


def serializar_comprovante(comp):
    """Converte o resultado de um comprovante para estrutura serializável em JSON."""
    return {
        **comp,
        "cpf_cnpj_encontrados": [
            {"cpf_cnpj": item["cpf_cnpj"], "credor": getattr(item["credor"], "nome", None)}
            for item in comp.get("cpf_cnpj_encontrados", [])
        ],
        "contas_encontradas": [
            {
                "agencia": item["agencia"],
                "conta": item["conta"],
                "credor": getattr(item["credor"], "nome", None),
            }
            for item in comp.get("contas_encontradas", [])
        ],
    }


# Limites do PDF do banco (BUG-041): cada página vira um arquivo e passa pelo pdfplumber na requisição.
COMPROVANTES_MAX_BYTES_PADRAO = 20 * 1024 * 1024
COMPROVANTES_MAX_PAGINAS_PADRAO = 200


def validar_pdf_banco(arquivo):
    """Recusa o PDF do banco que não seja PDF de fato ou exceda os limites de tamanho e páginas."""
    max_bytes = getattr(settings, "COMPROVANTES_MAX_BYTES", COMPROVANTES_MAX_BYTES_PADRAO)
    max_paginas = getattr(settings, "COMPROVANTES_MAX_PAGINAS", COMPROVANTES_MAX_PAGINAS_PADRAO)
    if arquivo.size > max_bytes:
        raise ValidationError(f"Arquivo excede o limite de {max_bytes // (1024 * 1024)} MB.")
    try:
        mime = magic.from_buffer(arquivo.read(2048), mime=True)
    except (magic.MagicException, OSError, TypeError, ValueError):
        mime = None
    finally:
        arquivo.seek(0)
    if mime != "application/pdf":
        raise ValidationError("O arquivo enviado não é um PDF válido.")
    try:
        paginas = len(PdfReader(arquivo).pages)
    except (PdfReadError, OSError, TypeError, ValueError):
        raise ValidationError("Não foi possível ler o PDF enviado.")
    finally:
        arquivo.seek(0)
    if paginas > max_paginas:
        raise ValidationError(f"PDF com {paginas} páginas excede o limite de {max_paginas}; divida o arquivo.")


@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
@require_POST
def api_fatiar_comprovantes(request):
    if request.FILES.get("pdf_banco"):
        modo = request.POST.get("modo", "auto")

        try:
            validar_pdf_banco(request.FILES["pdf_banco"])
        except ValidationError as exc:
            return JsonResponse({"sucesso": False, "erro": " ".join(exc.messages)})

        try:
            if modo == "manual":
                resultados = split_pdf_to_temp_pages(request.FILES["pdf_banco"])
            else:
                resultados = processar_pdf_comprovantes(request.FILES["pdf_banco"])

            resultados_json = [serializar_comprovante(resultado) for resultado in resultados]
            return JsonResponse({"sucesso": True, "comprovantes": resultados_json, "modo": modo})
        except (PdfReadError, OSError, TypeError, ValueError) as exc:
            logger.exception("Erro ao fatiar comprovantes (modo=%s)", modo)
            return JsonResponse({"sucesso": False, "erro": str(exc)})
    return JsonResponse({"sucesso": False, "erro": "Arquivo não enviado."})


__all__ = ["api_fatiar_comprovantes", "api_vincular_comprovantes", "serializar_comprovante"]
