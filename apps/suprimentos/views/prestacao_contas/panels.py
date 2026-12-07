"""Views de leitura da etapa de prestacao de contas de suprimentos."""

from typing import Any

from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from apps.pagamentos.views.shared import render_filtered_list
from apps.suprimentos.filters import (
    PrestacaoSuprimentoReviewFilter,
    SuprimentoPainelFilter,
)
from apps.suprimentos.forms import DespesaSuprimentoForm, EnviarPrestacaoSuprimentoForm
from apps.suprimentos.models import PrestacaoContasSuprimento, SuprimentoDeFundos
from apps.suprimentos.ui import SUPRIMENTOS
from commons.shared.access_utils import any_permission_required

from ..helpers import (
    _e_backoffice_suprimentos,
    _e_suprido,
    _pode_acessar_suprimento,
    _prestacao_aberta,
    _suprimento_encerrado,
)


@require_GET
@login_required
@any_permission_required("suprimentos.acesso_backoffice", "suprimentos.pode_adicionar_despesas_suprimento")
def painel_suprimentos_view(request: HttpRequest) -> HttpResponse:
    """Painel de suprimentos: o backoffice vê todos; o suprido, apenas os seus."""
    queryset = SuprimentoDeFundos.objects.select_related("suprido", "status")
    if not request.user.has_perm("suprimentos.acesso_backoffice"):
        queryset = queryset.filter(suprido__usuario=request.user)
    return render_filtered_list(
        request,
        queryset=queryset,
        filter_class=SuprimentoPainelFilter,
        template_name="suprimentos/suprimentos_list.html",
        items_key="suprimentos",
        filter_key="filter",
        sort_fields=SUPRIMENTOS.campos_ordenacao,
        extra_context={"spec": SUPRIMENTOS},
        default_ordem="id",
        default_direcao="desc",
        tie_breaker="-id",
    )


@require_GET
@login_required
@any_permission_required(
    "suprimentos.pode_adicionar_despesas_suprimento",
    "suprimentos.pode_gerenciar_concessao_suprimento",
    "suprimentos.pode_gerir_prestacao_contas_suprimento",
)
def gerenciar_suprimento_view(request: HttpRequest, pk: int) -> HttpResponse:
    """Hub do suprimento: o suprido acompanha e lança; o backoffice acompanha, revisa e cancela."""
    suprimento: Any = get_object_or_404(SuprimentoDeFundos.objects.select_related("suprido", "status"), id=pk)
    user = request.user
    e_suprido = _e_suprido(user, suprimento) and user.has_perm("suprimentos.pode_adicionar_despesas_suprimento")
    if not e_suprido and not _e_backoffice_suprimentos(user):
        raise PermissionDenied
    despesas = suprimento.despesas.all().order_by("data", "id")
    prestacao = PrestacaoContasSuprimento.objects.filter(suprimento=suprimento).first()
    if prestacao is None:
        prestacao = PrestacaoContasSuprimento(
            suprimento=suprimento,
            status=PrestacaoContasSuprimento.STATUS_ABERTA,
        )

    prestacao_aberta = (
        not _suprimento_encerrado(suprimento)
        and prestacao.status == PrestacaoContasSuprimento.STATUS_ABERTA
    )
    # Lançar despesa e enviar a prestação exigem a permissão de despesas e acesso ao suprimento.
    pode_editar = (
        prestacao_aberta
        and user.has_perm("suprimentos.pode_adicionar_despesas_suprimento")
        and _pode_acessar_suprimento(user, suprimento)
    )
    status_choice = (suprimento.status.status_choice.upper() if suprimento.status else "")

    context: dict[str, Any] = {
        "suprimento": suprimento,
        "despesas": despesas,
        "pode_editar": pode_editar,
        "prestacao_aberta": prestacao_aberta,
        "pode_cancelar": (
            user.has_perm("suprimentos.acesso_backoffice")
            and user.has_perm("suprimentos.pode_gerenciar_concessao_suprimento")
            and status_choice != "CANCELADO / ANULADO"
        ),
        "pode_registrar_devolucao": bool(suprimento.processo_id) and user.has_perm("pagamentos.operador_contas_a_pagar"),
        "pode_revisar": (
            prestacao.pk is not None
            and prestacao.status == PrestacaoContasSuprimento.STATUS_ENVIADA
            and user.has_perm("suprimentos.pode_gerir_prestacao_contas_suprimento")
        ),
        "prestacao": prestacao,
        "form_enviar_prestacao": EnviarPrestacaoSuprimentoForm(),
        "STATUS_ABERTA": PrestacaoContasSuprimento.STATUS_ABERTA,
        "STATUS_ENVIADA": PrestacaoContasSuprimento.STATUS_ENVIADA,
        "STATUS_ENCERRADA": PrestacaoContasSuprimento.STATUS_ENCERRADA,
    }
    return render(request, "suprimentos/gerenciar_suprimento.html", context)


@require_GET
@permission_required(
    ["suprimentos.acesso_backoffice", "suprimentos.pode_gerenciar_concessao_suprimento"], raise_exception=True
)
def cancelar_suprimento_spoke_view(request: HttpRequest, pk: int) -> HttpResponse:
    """Exibe spoke dedicada para cancelamento formal do suprimento."""
    suprimento: Any = get_object_or_404(SuprimentoDeFundos.objects.select_related("status", "processo"), id=pk)
    from apps.pagamentos.domain_models import ESTADOS_PROCESSO_PAGOS_E_POSTERIORES

    status_choice = (getattr(getattr(suprimento, "status", None), "status_choice", "") or "").upper()
    processo_pago = bool(suprimento.processo and suprimento.processo.estado in ESTADOS_PROCESSO_PAGOS_E_POSTERIORES)
    return render(request, "suprimentos/cancelar_suprimento_spoke.html", {
        "suprimento": suprimento,
        "entidade_paga": status_choice == "ENCERRADO" or processo_pago,
    })


@require_GET
@permission_required("suprimentos.pode_adicionar_despesas_suprimento", raise_exception=True)
def adicionar_despesa_view(request: HttpRequest, pk: int) -> HttpResponse:
    """Exibe spoke dedicada para registro de nova despesa de suprimento."""
    suprimento: Any = get_object_or_404(SuprimentoDeFundos.objects.select_related("suprido"), id=pk)
    if not _pode_acessar_suprimento(request.user, suprimento):
        raise PermissionDenied
    if _suprimento_encerrado(suprimento) or not _prestacao_aberta(suprimento):
        return render(
            request,
            "suprimentos/add_despesa_suprimento.html",
            {
                "suprimento": suprimento,
                "pode_editar": False,
                "form": DespesaSuprimentoForm(),
            },
        )

    return render(
        request,
        "suprimentos/add_despesa_suprimento.html",
        {
            "suprimento": suprimento,
            "pode_editar": True,
            "form": DespesaSuprimentoForm(),
        },
    )


@require_GET
@permission_required("suprimentos.pode_gerir_prestacao_contas_suprimento", raise_exception=True)
def revisar_prestacoes_suprimento_view(request: HttpRequest) -> HttpResponse:
    """Painel do operador listando prestações de suprimento aguardando revisão."""
    return render_filtered_list(
        request,
        queryset=(
            PrestacaoContasSuprimento.objects.select_related("suprimento__suprido", "submetido_por")
            .filter(status=PrestacaoContasSuprimento.STATUS_ENVIADA)
        ),
        filter_class=PrestacaoSuprimentoReviewFilter,
        template_name="suprimentos/revisar_prestacoes_suprimento.html",
        items_key="prestacoes",
        filter_key="filter",
        extra_context={"STATUS_ENVIADA": PrestacaoContasSuprimento.STATUS_ENVIADA},
        sort_fields={
            "suprimento": "suprimento__id",
            "suprido": "suprimento__suprido__nome",
            "lotacao": "suprimento__lotacao",
            "valor_liquido": "suprimento__valor_liquido",
            "valor_gasto": "suprimento__valor_gasto",
            "saldo": "suprimento__saldo_remanescente",
            "submetido_em": "submetido_em",
            "submetido_por": "submetido_por__username",
        },
        default_ordem="submetido_em",
        default_direcao="asc",
        tie_breaker="id",
    )


@require_GET
@permission_required("suprimentos.pode_gerir_prestacao_contas_suprimento", raise_exception=True)
def revisar_prestacao_suprimento_view(request: HttpRequest, pk: int) -> HttpResponse:
    """Exibe detalhes de uma prestação de suprimento para revisão do operador."""
    prestacao: Any = get_object_or_404(
        PrestacaoContasSuprimento.objects.select_related(
            "suprimento__suprido",
            "suprimento__processo",
            "submetido_por",
        ),
        pk=pk,
    )
    suprimento = prestacao.suprimento
    despesas = suprimento.despesas.all().order_by("data", "id")

    context: dict[str, Any] = {
        "prestacao": prestacao,
        "suprimento": suprimento,
        "despesas": despesas,
        "pode_aprovar": (
            prestacao.status == PrestacaoContasSuprimento.STATUS_ENVIADA
            and not _e_suprido(request.user, suprimento)
            and prestacao.submetido_por_id != request.user.pk
        ),
        "STATUS_ENVIADA": PrestacaoContasSuprimento.STATUS_ENVIADA,
    }
    return render(request, "suprimentos/revisar_prestacao_suprimento.html", context)


__all__ = [
    "adicionar_despesa_view",
    "cancelar_suprimento_spoke_view",
    "gerenciar_suprimento_view",
    "painel_suprimentos_view",
    "revisar_prestacao_suprimento_view",
    "revisar_prestacoes_suprimento_view",
]
