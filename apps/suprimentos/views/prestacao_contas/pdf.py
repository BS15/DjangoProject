"""Views de geração de PDF para suprimentos de fundos."""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.views.decorators.clickjacking import xframe_options_sameorigin

from apps.suprimentos.models import SuprimentoDeFundos
from apps.suprimentos.pdf_generators import SUPRIMENTOS_DOCUMENT_REGISTRY
from apps.suprimentos.views.helpers import _e_suprido
from commons.shared.access_utils import any_permission_required
from commons.shared.pdf_response import montar_resposta_pdf
from commons.shared.pdf_tools import gerar_documento_pdf


@login_required
@any_permission_required(
    "suprimentos.pode_gerir_prestacao_contas_suprimento", "suprimentos.pode_adicionar_despesas_suprimento"
)
@xframe_options_sameorigin
def gerar_relatorio_prestacao_contas_view(request, pk):
    """Gera o PDF do relatório de prestação de contas (revisor ou o próprio suprido, que o assina)."""
    suprimento = get_object_or_404(SuprimentoDeFundos.objects.select_related("suprido"), pk=pk)
    pode_revisar = request.user.has_perm("suprimentos.pode_gerir_prestacao_contas_suprimento")
    e_suprido = _e_suprido(request.user, suprimento) and request.user.has_perm(
        "suprimentos.pode_adicionar_despesas_suprimento"
    )
    if not (pode_revisar or e_suprido):
        raise PermissionDenied
    pdf_bytes = gerar_documento_pdf("relatorio_prestacao_contas", suprimento, SUPRIMENTOS_DOCUMENT_REGISTRY)
    nome_arquivo = f"Relatorio_Prestacao_Contas_Suprimento_{suprimento.pk}.pdf"
    return montar_resposta_pdf(pdf_bytes, nome_arquivo, inline=True)


__all__ = ["gerar_relatorio_prestacao_contas_view"]
