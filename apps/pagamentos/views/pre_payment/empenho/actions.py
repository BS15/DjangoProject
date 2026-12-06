"""Acoes POST da etapa de empenho."""

import logging

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from apps.pagamentos.domain_models import Processo, ProcessoStatus
from apps.pagamentos.services.revisao_fluxo import exigir_status_origem

from ..helpers import _registrar_empenho_e_anexar_siscac

logger = logging.getLogger(__name__)


@require_POST
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def registrar_empenho_action(request: HttpRequest) -> HttpResponse:
    """Registra empenho e avanca o processo para AGUARDANDO LIQUIDACAO."""
    processo_id = request.POST.get("processo_id")
    n_nota_empenho = request.POST.get("n_nota_empenho")
    data_empenho_str = request.POST.get("data_empenho")
    ano_exercicio = request.POST.get("ano_exercicio")
    siscac_file = request.FILES.get("siscac_file")

    if not (processo_id and n_nota_empenho and data_empenho_str):
        messages.error(request, "Por favor, preencha o número e a data da nota de empenho para avançar.")
        return redirect("pagamentos:a_empenhar_list")

    try:
        with transaction.atomic():
            processo = Processo.objects.select_for_update().select_related("status").get(id=processo_id)
            # Só processos em A EMPENHAR recebem empenho (BUG-058): fora da etapa, nada é gravado.
            exigir_status_origem(processo, ProcessoStatus.A_EMPENHAR)
            ano_exercicio_int = int(ano_exercicio) if ano_exercicio and ano_exercicio.isdigit() else None
            _registrar_empenho_e_anexar_siscac(
                processo,
                n_nota_empenho,
                data_empenho_str,
                siscac_file,
                ano_exercicio=ano_exercicio_int,
            )
            processo.avancar_status(ProcessoStatus.AGUARDANDO_LIQUIDACAO, usuario=request.user)

        messages.success(
            request,
            f"Empenho registrado com sucesso! Processo #{processo.id} avançou para Aguardando Liquidação.",
        )
    except Processo.DoesNotExist:
        messages.error(request, "Processo não encontrado.")
    except ValidationError as ve:
        messages.error(request, " ".join(ve.messages))
    except (DatabaseError, OSError, TypeError, ValueError):
        logger.exception("Erro inesperado ao salvar empenho do processo %s", processo_id)
        messages.error(request, "Erro interno ao salvar empenho. Tente novamente.")

    return redirect("pagamentos:a_empenhar_list")


__all__ = ["registrar_empenho_action"]
