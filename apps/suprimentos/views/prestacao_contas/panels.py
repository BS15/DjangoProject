"""Views de leitura da etapa de prestacao de contas de suprimentos."""

from typing import Any

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from apps.pagamentos.views.shared import render_filtered_list
from apps.suprimentos import fluxo
from apps.suprimentos.filters import (
    PrestacaoSuprimentoReviewFilter,
    SuprimentoPainelFilter,
)
from apps.suprimentos.forms import DespesaSuprimentoForm, EnviarPrestacaoSuprimentoForm
from apps.suprimentos.models import PrestacaoContasSuprimento, SuprimentoDeFundos
from apps.suprimentos.services.prestacao import prestou_as_contas
from apps.suprimentos.ui import SUPRIMENTOS
from commons.ui.fluxo import filtro_da_rota

# Permissões Django de sempre; quem não as tem entra pelo papel da definição (views/acesso.py).
PERMISSOES_CONCESSAO = ("suprimentos.acesso_backoffice", "suprimentos.pode_gerenciar_concessao_suprimento")
PERMISSOES_REVISAO = ("suprimentos.pode_gerir_prestacao_contas_suprimento",)

from ..acesso import acao_de_fluxo, pode_acao, tela_de_painel
from ..helpers import (
    _e_backoffice_suprimentos,
    _e_suprido,
    _pode_acessar_suprimento,
    _prestacao_aberta,
    _prestacao_ja_enviada,
    _suprimento_encerrado,
    _ve_suprimentos_alheios,
)


@require_GET
@login_required
def painel_suprimentos_view(request: HttpRequest) -> HttpResponse:
    """Painel de suprimentos: o backoffice vê todos; o suprido, apenas os seus."""
    queryset = SuprimentoDeFundos.objects.select_related("suprido")
    if not _ve_suprimentos_alheios(request.user):
        # Acesso pelo vínculo credor.usuario: sem suprimento próprio, o painel é negado.
        queryset = queryset.filter(suprido__usuario=request.user)
        if not queryset.exists():
            raise PermissionDenied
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
def gerenciar_suprimento_view(request: HttpRequest, pk: int) -> HttpResponse:
    """Hub do suprimento: o suprido acompanha e lança; o backoffice acompanha, revisa e cancela."""
    suprimento: Any = get_object_or_404(SuprimentoDeFundos.objects.select_related("suprido"), id=pk)
    user = request.user
    e_suprido = _e_suprido(user, suprimento)
    if not e_suprido and not _e_backoffice_suprimentos(user):
        raise PermissionDenied
    despesas = suprimento.despesas.all().order_by("data", "id")
    prestacao = PrestacaoContasSuprimento.objects.filter(suprimento=suprimento).first()
    if prestacao is None:
        # Ainda não criada (nasce no primeiro envio): mostrada no estado inicial do fluxo, sem gravar.
        prestacao = PrestacaoContasSuprimento(
            suprimento=suprimento, estado=fluxo.estado_inicial(fluxo.PRESTACAO_SUPRIMENTO),
        )

    prestacao_aberta = not _suprimento_encerrado(suprimento) and prestacao.aberta
    # Enviar (e reenviar com acréscimos) a prestação: só o suprido (vínculo credor.usuario). Lançar despesa,
    # só antes do 1º envio: depois, correção é glosa na revisão ou acréscimo de documentos.
    pode_editar = prestacao_aberta and _pode_acessar_suprimento(user, suprimento)
    pode_lancar = pode_editar and not prestacao.ja_enviada

    context: dict[str, Any] = {
        "suprimento": suprimento,
        "despesas": despesas,
        "pode_editar": pode_editar,
        "pode_lancar": pode_lancar,
        "prestacao_aberta": prestacao_aberta,
        "prestacao_final": fluxo.estado_final(prestacao),
        "pode_cancelar": (
            fluxo.acao_disponivel(suprimento, "cancelar")
            and pode_acao(user, fluxo.SUPRIMENTO_FUNDOS, "cancelar", PERMISSOES_CONCESSAO)
        ),
        "pode_registrar_devolucao": bool(suprimento.processo_id) and user.has_perm("pagamentos.operador_contas_a_pagar"),
        "pode_revisar": (
            prestacao.pk is not None
            and fluxo.acao_disponivel(prestacao, "aprovar")
            and pode_acao(user, fluxo.PRESTACAO_SUPRIMENTO, "aprovar", PERMISSOES_REVISAO)
        ),
        "prestacao": prestacao,
        "form_enviar_prestacao": EnviarPrestacaoSuprimentoForm(),
    }
    return render(request, "suprimentos/gerenciar_suprimento.html", context)


@require_GET
@acao_de_fluxo(fluxo.SUPRIMENTO_FUNDOS, "cancelar", *PERMISSOES_CONCESSAO)
def cancelar_suprimento_spoke_view(request: HttpRequest, pk: int) -> HttpResponse:
    """Exibe spoke dedicada para cancelamento formal do suprimento."""
    suprimento: Any = get_object_or_404(SuprimentoDeFundos.objects.select_related("processo"), id=pk)
    from apps.pagamentos.services.cancelamentos import suprimento_pago

    return render(request, "suprimentos/cancelar_suprimento_spoke.html", {
        "suprimento": suprimento,
        "entidade_paga": suprimento_pago(suprimento),
    })


@require_GET
@login_required
def adicionar_despesa_view(request: HttpRequest, pk: int) -> HttpResponse:
    """Exibe spoke dedicada para registro de nova despesa de suprimento."""
    suprimento: Any = get_object_or_404(SuprimentoDeFundos.objects.select_related("suprido"), id=pk)
    if not _pode_acessar_suprimento(request.user, suprimento):
        raise PermissionDenied
    if _suprimento_encerrado(suprimento) or not _prestacao_aberta(suprimento) or _prestacao_ja_enviada(suprimento):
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
@tela_de_painel(fluxo.PRESTACAO_SUPRIMENTO, fluxo.ROTA_REVISAO_PRESTACOES, *PERMISSOES_REVISAO)
def revisar_prestacoes_suprimento_view(request: HttpRequest) -> HttpResponse:
    """Painel do operador listando prestações de suprimento aguardando revisão."""
    return render_filtered_list(
        request,
        queryset=(
            PrestacaoContasSuprimento.objects.select_related("suprimento__suprido", "submetido_por")
            .filter(filtro_da_rota(fluxo.PRESTACAO_SUPRIMENTO, fluxo.ROTA_REVISAO_PRESTACOES))
        ),
        filter_class=PrestacaoSuprimentoReviewFilter,
        template_name="suprimentos/revisar_prestacoes_suprimento.html",
        items_key="prestacoes",
        filter_key="filter",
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
@acao_de_fluxo(fluxo.PRESTACAO_SUPRIMENTO, "aprovar", *PERMISSOES_REVISAO)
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
    em_revisao = not prestou_as_contas(request.user, prestacao) and (
        fluxo.usuario_pode(request.user, prestacao, "aprovar")
        or fluxo.usuario_pode(request.user, prestacao, "devolver_para_correcao")
    )

    context: dict[str, Any] = {
        "pode_glosar": em_revisao,
        "anexos_correcao": prestacao.anexos_correcao.all() if prestacao.pk else [],
        "prestacao": prestacao,
        "suprimento": suprimento,
        "despesas": despesas,
        "pode_aprovar": (
            fluxo.usuario_pode(request.user, prestacao, "aprovar")
            and not prestou_as_contas(request.user, prestacao)
        ),
        "pode_devolver": (
            fluxo.usuario_pode(request.user, prestacao, "devolver_para_correcao")
            and not prestou_as_contas(request.user, prestacao)
        ),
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
