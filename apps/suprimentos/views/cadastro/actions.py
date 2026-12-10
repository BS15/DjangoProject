import logging
from typing import Any

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.suprimentos.forms import SuprimentoForm
from apps.suprimentos.services.processo_integration import (
    criar_processo_para_suprimento,
)
from apps.suprimentos.validators import avisos_da_concessao
from commons.workflow.avisos import registrar_avisos

logger = logging.getLogger(__name__)


def _persistir_suprimento_com_processo(form_suprimento: SuprimentoForm, usuario=None, avisos=()) -> Any:
    """Persiste suprimento (no estado inicial do fluxo) e cria o processo vinculado, atomicamente."""
    with transaction.atomic():
        suprimento: Any = form_suprimento.save(commit=False)
        suprimento.iniciar_fluxo(usuario)

        nome_lotacao = suprimento.lotacao or "Unidade Não Especificada"
        detalhamento = (
            f"Referente a suprimento de fundos da {nome_lotacao} "
            f"- mês {suprimento.inicio_periodo.month}/{suprimento.inicio_periodo.year}"
        )

        criar_processo_para_suprimento(suprimento, detalhamento)
        if avisos:
            # Avisos reconhecidos ("Estou ciente"): auditoria e painel de risco do Conselho Fiscal.
            registrar_avisos(suprimento, avisos, usuario, contexto="concessão de suprimento",
                             codigo_padrao="suprimento_concessao")
            processo = getattr(suprimento, "processo", None)
            registrar_avisos(processo, avisos, usuario, contexto=f"suprimento #{suprimento.pk}",
                             codigo_padrao="suprimento_concessao")
        return suprimento


@require_POST
@permission_required(
    ["suprimentos.acesso_backoffice", "suprimentos.pode_gerenciar_concessao_suprimento"], raise_exception=True
)
def add_suprimento_action(request: HttpRequest) -> HttpResponse:
    """Cria um suprimento e o processo financeiro vinculado."""
    form = SuprimentoForm(request.POST)

    if not form.is_valid():
        messages.error(request, "Verifique os erros no formulário.")
        return redirect("suprimentos:suprimento_create")

    # Regras do manual da instalação que só avisam: a tela mostra e pede confirmação para seguir.
    avisos = avisos_da_concessao(form.cleaned_data)
    if avisos and not request.POST.get("confirmar_avisos"):
        return render(request, "suprimentos/add_suprimento.html", {"form": form, "avisos": avisos})

    try:
        suprimento = _persistir_suprimento_com_processo(form, request.user, avisos)
        logger.info("mutation=add_suprimento suprimento_id=%s user_id=%s avisos_confirmados=%s",
                    suprimento.id, request.user.pk, len(avisos))
        messages.success(request, "Suprimento de Fundos cadastrado com sucesso!")
    except (ValidationError, DatabaseError, TypeError, ValueError):
        logger.exception("Erro ao cadastrar suprimento de fundos")
        messages.error(request, "Erro interno ao salvar suprimento. Tente novamente.")

    return redirect("suprimentos:suprimentos_list")


__all__ = ["add_suprimento_action"]