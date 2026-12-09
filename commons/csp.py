"""Recebe relatórios de violação da Content-Security-Policy (modo report-only) e os registra no log."""

import json
import logging

from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)

_LIMITE_BYTES = 16 * 1024


@csrf_exempt
@require_POST
def relatorio_csp(request):
    """Registra o relatório enviado pelo navegador; corpo grande ou inválido é descartado."""
    corpo = request.body[:_LIMITE_BYTES]
    try:
        dados = json.loads(corpo or b"{}")
    except ValueError:
        return HttpResponse(status=400)
    relatorio = dados.get("csp-report", dados) if isinstance(dados, dict) else {}
    logger.warning(
        "csp_violacao diretiva=%s bloqueado=%s pagina=%s",
        str(relatorio.get("violated-directive") or relatorio.get("effective-directive") or "")[:200],
        str(relatorio.get("blocked-uri") or "")[:300],
        str(relatorio.get("document-uri") or "")[:300],
    )
    return HttpResponse(status=204)
