"""Views de geração de PDF para diárias."""

from django.contrib.auth.decorators import login_required, permission_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views.decorators.clickjacking import xframe_options_sameorigin

from apps.verbas_indenizatorias.models import Diaria
from apps.verbas_indenizatorias.pdf_generators import VERBAS_DOCUMENT_REGISTRY
from commons.shared.pdf_response import montar_resposta_pdf
from commons.shared.pdf_tools import gerar_documento_pdf

from .access import _pode_acessar_prestacao


@permission_required("verbas_indenizatorias.pode_gerenciar_diarias", raise_exception=True)
@xframe_options_sameorigin
def gerar_pcd_view(request, pk):
    """Gera e exibe o PDF da Proposta de Concessão de Diárias (PCD)."""
    diaria = get_object_or_404(Diaria, pk=pk)
    pdf_bytes = gerar_documento_pdf("pcd", diaria, VERBAS_DOCUMENT_REGISTRY)
    nome_arquivo = f"PCD_Diaria_{diaria.pk}.pdf"
    return montar_resposta_pdf(pdf_bytes, nome_arquivo, inline=True)


@login_required
@xframe_options_sameorigin
def gerar_termo_prestacao_contas_view(request, pk):
    """Gera e exibe o PDF do termo de prestação de contas da diária (beneficiário ou backoffice)."""
    diaria = get_object_or_404(Diaria.objects.select_related("beneficiario"), pk=pk)
    if not (request.user.has_perm("verbas_indenizatorias.pode_gerenciar_diarias")
            or _pode_acessar_prestacao(request.user, diaria)):
        return HttpResponseForbidden("Acesso negado ao termo de prestação desta diária.")
    pdf_bytes = gerar_documento_pdf("termo_prestacao_contas", diaria, VERBAS_DOCUMENT_REGISTRY)
    nome_arquivo = f"Termo_Prestacao_Contas_Diaria_{diaria.pk}.pdf"
    return montar_resposta_pdf(pdf_bytes, nome_arquivo, inline=True)


@login_required
@xframe_options_sameorigin
def gerar_modelo_relatorio_viagem_view(request, pk):
    """Modelo do relatório de viagem preenchido com os dados da diária, para o beneficiário completar e anexar."""
    diaria = get_object_or_404(Diaria.objects.select_related("beneficiario"), pk=pk)
    if not (request.user.has_perm("verbas_indenizatorias.pode_gerenciar_diarias")
            or _pode_acessar_prestacao(request.user, diaria)):
        return HttpResponseForbidden("Acesso negado ao relatório de viagem desta diária.")
    pdf_bytes = gerar_documento_pdf("relatorio_viagem", diaria, VERBAS_DOCUMENT_REGISTRY)
    nome_arquivo = f"Relatorio_Viagem_Diaria_{diaria.pk}.pdf"
    return montar_resposta_pdf(pdf_bytes, nome_arquivo, inline=True)


__all__ = ["gerar_modelo_relatorio_viagem_view", "gerar_pcd_view", "gerar_termo_prestacao_contas_view"]
