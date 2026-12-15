"""Painéis GET de cadastro e documentos fiscais do pré-pagamento."""

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.contrib.auth.models import User
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET

from apps.cadastros.models import Credor
from apps.pagamentos import fluxo, pendencias
from apps.pagamentos.domain_models import Processo
from apps.pagamentos.services.revisao_fluxo import obter_tipos_documento_para_processo
from apps.retencoes.models import CodigosImposto

from .actions import _status_bloqueia_gestao_fiscal, notas_fiscais_por_documento
from .forms import (
    DocumentoFormSet,
    PendenciaFormSet,
    ProcessoCapaEdicaoForm,
    ProcessoForm,
)
from .helpers import obter_contexto_edicao


def _get_next_url(request, *, allow_referer=False):
    """Resolve a URL de retorno priorizando GET e opcionalmente referer."""
    next_url = request.GET.get("next") or ""
    if not next_url and allow_referer:
        next_url = request.META.get("HTTP_REFERER", "")
    return next_url
@require_GET
@permission_required("pagamentos.pode_editar_processos_pagamento", raise_exception=True)
def add_process_view(request):
    """Renderiza a tela de criação da capa inicial do processo."""
    demanda, avisos_demanda, inicial = None, [], None
    if request.GET.get("demanda"):
        # Novo processo a partir de uma demanda da caixa de entrada: capa pré-preenchida.
        from django.core.exceptions import ValidationError

        from apps.demandas.processo_integration import (
            contexto_cadastro,
            demanda_para_cadastro,
        )

        try:
            demanda = demanda_para_cadastro(request.GET["demanda"], request.user)
        except ValidationError as exc:
            for mensagem in exc.messages:
                messages.error(request, mensagem)
            return redirect("demandas:caixa_entrada")
        inicial, avisos_demanda = contexto_cadastro(demanda)
    processo_form = ProcessoForm(prefix="processo", initial=inicial)
    next_url = _get_next_url(request, allow_referer=not demanda)

    return render(
        request,
        "pagamentos/add_process.html",
        {
            "processo_form": processo_form,
            "next_url": next_url,
            "trigger_a_empenhar_checked": False,
            "demanda": demanda,
            "avisos_demanda": avisos_demanda,
        },
    )


@require_GET
@permission_required("pagamentos.pode_editar_processos_pagamento", raise_exception=True)
def editar_processo(request, pk):
    """Rota legada do hub de edição: o Hub único do processo é `process_detail`."""
    processo = get_object_or_404(Processo, id=pk)
    return redirect("pagamentos:process_detail", pk=processo.id)


@require_GET
@permission_required("pagamentos.pode_editar_processos_pagamento", raise_exception=True)
def editar_processo_capa_view(request, pk):
    """Spoke GET de edição da capa do processo."""
    processo, status_inicial, redirecionamento, somente_documentos = obter_contexto_edicao(request, pk)
    if redirecionamento:
        return redirecionamento

    if somente_documentos:
        messages.error(
            request,
            "Neste status, apenas documentos podem ser alterados. Use a tela específica de documentos.",
        )
        return redirect("pagamentos:processo_documentos_detail", pk=pk)

    return render(
        request,
        "pagamentos/editar_processo_capa.html",
        {
            "processo": processo,
            "processo_form": ProcessoCapaEdicaoForm(instance=processo, prefix="processo"),
            "status_inicial": status_inicial,
            "next_url": _get_next_url(request),
        },
    )


@require_GET
@permission_required("pagamentos.pode_editar_processos_pagamento", raise_exception=True)
def editar_processo_documentos_view(request, pk):
    """Spoke GET de edição de anexos do processo."""
    processo, status_inicial, redirecionamento, _ = obter_contexto_edicao(request, pk)
    if redirecionamento:
        return redirecionamento

    precisa_documento_orcamentario = (
        not processo.extraorcamentario
        # Exige o documento orçamentário depois da etapa de empenho (se o fluxo tiver empenho).
        and bool(fluxo.origens("empenhar"))
        and status_inicial not in fluxo.origens("empenhar")
        and not processo.documentos.filter(tipo__tipo_documento__iexact="DOCUMENTOS ORÇAMENTÁRIOS").exists()
    )

    tipos_documento = obter_tipos_documento_para_processo(processo)

    return render(
        request,
        "pagamentos/editar_processo_documentos.html",
        {
            "processo": processo,
            "documento_formset": DocumentoFormSet(
                instance=processo,
                prefix="documento",
                form_kwargs={"tipo_queryset": tipos_documento},
            ),
            "tipos_documento": tipos_documento,
            "entity_label": f"Processo {processo.id}",
            "pode_interagir": True,  # Users can always interact with docs; guards live at action level
            "status_inicial": status_inicial,
            "next_url": _get_next_url(request),
            "precisa_documento_orcamentario": precisa_documento_orcamentario,
        },
    )


@require_GET
@permission_required("pagamentos.pode_editar_processos_pagamento", raise_exception=True)
def editar_processo_pendencias_view(request, pk):
    """Spoke GET de edição de pendências do processo."""
    processo, status_inicial, redirecionamento, somente_documentos = obter_contexto_edicao(request, pk)
    if redirecionamento:
        return redirecionamento

    if somente_documentos:
        messages.error(request, "Neste status, apenas documentos podem ser alterados.")
        return redirect("pagamentos:processo_documentos_detail", pk=pk)

    return render(
        request,
        "pagamentos/editar_processo_pendencias.html",
        {
            "processo": processo,
            "pendencia_formset": PendenciaFormSet(instance=processo, prefix="pendencia"),
            "estados_abertos": pendencias.estados_abertos(),
            "status_inicial": status_inicial,
            "next_url": _get_next_url(request),
        },
    )


@require_GET
@permission_required("pagamentos.pode_editar_processos_pagamento", raise_exception=True)
def documentos_fiscais_view(request, pk):
    """Renderiza a tela de gestão de documentos fiscais de um processo."""
    processo = get_object_or_404(Processo, id=pk)
    documentos = list(processo.documentos.all().order_by("ordem"))
    notas_por_documento = notas_fiscais_por_documento(processo)
    for documento in documentos:
        documento.nota_fiscal = notas_por_documento.get(documento.id)
    fiscais_contrato = User.objects.filter(groups__name="FISCAL DE CONTRATO").order_by("first_name", "last_name")
    credores = Credor.objects.all().order_by("nome")
    codigos_imposto = CodigosImposto.objects.all().order_by("codigo")
    source = request.GET.get("source", "")
    pode_gerenciar_fiscal = not _status_bloqueia_gestao_fiscal(processo)

    context = {
        "processo": processo,
        "documentos": documentos,
        "fiscais_contrato": fiscais_contrato,
        "credores": credores,
        "codigos_imposto": codigos_imposto,
        "source": source,
        "pode_gerenciar_fiscal": pode_gerenciar_fiscal,
    }
    return render(request, "fiscal/documentos_fiscais.html", context)


__all__ = [
    "add_process_view",
    "documentos_fiscais_view",
    "editar_processo",
    "editar_processo_capa_view",
    "editar_processo_documentos_view",
    "editar_processo_pendencias_view",
]
