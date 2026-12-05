"""Views centrais de suporte: página inicial e detalhe de processo."""

from django.contrib.auth.decorators import permission_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render

from apps.pagamentos.domain_models import Processo, ProcessoStatus
from apps.pagamentos.filters import ProcessoFilter
from apps.pagamentos.views.pre_payment.helpers import regras_edicao_processo
from apps.retencoes.models import DocumentoFiscal, RetencaoImposto


@permission_required("pagamentos.pode_visualizar_processos_pagamento", raise_exception=True)
def home_page(request):
    """Painel principal com listagem filtrada de processos."""
    meu_filtro = ProcessoFilter(request.GET, queryset=Processo.objects.select_related(
        "status", "credor"
    ).order_by("-id"))
    return render(request, "pagamentos/home.html", {
        "meu_filtro": meu_filtro,
        "lista_processos": meu_filtro.qs,
    })


def _montar_spokes_hub(user, processo):
    """Decide quais spokes o Hub oferece, conforme permissão do usuário e status do processo."""
    regras = regras_edicao_processo(processo)
    pode_editar = user.has_perm("pagamentos.pode_editar_processos_pagamento")
    pode_operar = user.has_perm("pagamentos.operador_contas_a_pagar")
    edicao_liberada = pode_editar and not regras["bloqueado"] and not regras["verbas"]
    edicao_completa = edicao_liberada and not regras["somente_documentos"]
    cancelado = (
        processo.status is not None
        and (processo.status.opcao_status or "").upper() == ProcessoStatus.CANCELADO_ANULADO
    )
    return {
        "capa": edicao_completa,
        "documentos": edicao_liberada,
        "pendencias": edicao_completa,
        "fiscais": edicao_completa,
        "verbas": pode_editar and regras["verbas"],
        "contingencia": pode_operar,
        "cancelar": pode_operar and not cancelado,
        "regras": regras,
        "pode_editar": pode_editar,
    }


@permission_required("pagamentos.pode_visualizar_processos_pagamento", raise_exception=True)
def process_detail_view(request, pk):
    """Hub do processo: estado consolidado e cartões das spokes permitidas ao usuário."""
    processo = get_object_or_404(
        Processo.objects.select_related("status", "credor", "tipo_pagamento"), id=pk
    )
    documentos_qs = processo.documentos.select_related("tipo").all().order_by("ordem", "id")
    pendencias_qs = processo.pendencias.select_related("tipo", "status").all().order_by("id")
    liquidacoes_qs = DocumentoFiscal.objects.select_related("nome_emitente").filter(
        processo=processo
    ).order_by("-data_emissao", "-id")
    retencoes_qs = RetencaoImposto.objects.select_related(
        "nota_fiscal",
        "codigo",
        "status",
        "beneficiario",
    ).filter(nota_fiscal__processo=processo).order_by("-data_pagamento", "-id")

    documentos_page = Paginator(documentos_qs, 8).get_page(request.GET.get("docs_page"))
    pendencias_page = Paginator(pendencias_qs, 8).get_page(request.GET.get("pend_page"))
    liquidacoes_page = Paginator(liquidacoes_qs, 8).get_page(request.GET.get("liq_page"))
    retencoes_page = Paginator(retencoes_qs, 8).get_page(request.GET.get("ret_page"))

    return render(request, "pagamentos/process_detail.html", {
        "processo": processo,
        "spokes": _montar_spokes_hub(request.user, processo),
        "notas_nao_atestadas": liquidacoes_qs.filter(atestada=False).count(),
        "pendencias_abertas": pendencias_qs.filter(status__opcao_status__iexact="A RESOLVER").count(),
        "documentos_page": documentos_page,
        "pendencias_page": pendencias_page,
        "liquidacoes_page": liquidacoes_page,
        "retencoes_page": retencoes_page,
        # pagamentos.md §9: AGUARDANDO LIQUIDAÇÃO → A PAGAR - PENDENTE AUTORIZAÇÃO (BUG-056).
        "pode_avancar_para_pagamento": (
            (processo.status.opcao_status if processo.status else "").upper() == ProcessoStatus.AGUARDANDO_LIQUIDACAO
            and request.user.has_perm("pagamentos.operador_contas_a_pagar")
        ),
    })


__all__ = ["home_page", "process_detail_view"]
