"""Acoes POST do fluxo de processos de verbas indenizatorias.

Este modulo executa mutacoes de agrupamento, edicao e anexacao documental
seguindo o paradigma manager-worker do dominio.
"""

import logging

logger = logging.getLogger(__name__)

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.db import transaction
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from apps.pagamentos.forms import DocumentoFormSet, PendenciaFormSet, ProcessoForm
from apps.pagamentos.models import TiposDePagamento
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.services.processo_integration import (
    criar_processo_e_vincular_verbas,
)
from commons.shared.document_services import reordenar_documentos
from commons.shared.logging_gradients import log_audit
from commons.shared.text_tools import ids_inteiros

from ..shared.registry import (
    _CREDOR_AGRUPAMENTO_MULTIPLO,
    _VERBA_CONFIG,
    _obter_credor_agrupamento,
)
from .helpers import (
    _forcar_campos_canonicos_processo_verbas,
    _obter_processo_verbas_ou_404,
    _pode_gerenciar_processo_verbas_da_entidade,
)


@require_POST
@permission_required("verbas_indenizatorias.pode_agrupar_verbas", raise_exception=True)
def agrupar_verbas_view(request, tipo_verba):
    """Agrupa verbas revisadas em um novo processo de pagamento canonico."""
    selecionados = ids_inteiros(request.POST.getlist('verbas_selecionadas'))

    config = _VERBA_CONFIG.get(tipo_verba)
    if not config:
        return redirect('verbas_indenizatorias:verbas_list')

    modelo_verba = config['model']
    url_retorno = config['list_url']

    if not selecionados:
        messages.warning(request, 'Nenhum item selecionado para agrupar.')
        return redirect(url_retorno)

    # Todas as verbas devem estar revisadas e sem processo para agrupamento.
    itens_query = modelo_verba.objects.select_related('beneficiario').filter(
        id__in=selecionados,
        processo__isnull=True,
        estado=EstadoVerba.REVISADA,
    )

    itens = list(itens_query)
    sem_valor = [item for item in itens if not item.valor_total]
    if sem_valor:
        messages.error(
            request,
            "Não é possível agrupar verba sem valor calculado: "
            + ", ".join(f"#{item.pk}" for item in sem_valor)
            + ". Confira o valor (tabela de valores por cargo ou cálculo do reembolso) antes de agrupar.",
        )
        return redirect(url_retorno)

    if not itens:
        messages.warning(
            request,
            'Selecione itens REVISADOS e ainda não agrupados em processo para gerar pagamento.',
        )
        return redirect(url_retorno)

    credor_obj = _obter_credor_agrupamento(itens)
    if not credor_obj:
        messages.error(request, 'Nao foi possivel determinar o credor para o agrupamento.')
        return redirect(url_retorno)

    if len({item.beneficiario_id for item in itens if item.beneficiario_id}) > 1:
        messages.info(
            request,
            f'Beneficiarios distintos detectados. O credor do processo foi definido como {_CREDOR_AGRUPAMENTO_MULTIPLO}.',
        )

    novo_processo, falhas_pcd = criar_processo_e_vincular_verbas(
        itens,
        tipo_verba,
        credor_obj,
        usuario=request.user,
    )
    log_audit(
        logger,
        "agrupar_verbas",
        novo_processo_id=novo_processo.id,
        user_id=request.user.pk,
        tipo_verba=tipo_verba,
    )

    for identificador in falhas_pcd:
        messages.warning(
            request,
            f"PCD para diária {identificador} não pôde ser gerado automaticamente.",
        )

    messages.success(request, f"Processo #{novo_processo.id} gerado com sucesso!")
    if tipo_verba == "diaria" and not falhas_pcd:
        messages.info(request, 'PCDs gerados! Acesse o Painel de Assinaturas para enviar ao Autentique.')
    return redirect('verbas_indenizatorias:processo_verbas_detail', pk=novo_processo.id)


def _montar_post_capa_com_campos_canonicos(request, processo):
    """Injeta campos obrigatórios e canônicos do processo de verbas no payload do form."""
    data = request.POST.copy()

    tipo_pagamento_verbas, _ = TiposDePagamento.objects.get_or_create(
        tipo_pagamento__iexact="VERBAS INDENIZATÓRIAS",
        defaults={"tipo_pagamento": "VERBAS INDENIZATÓRIAS"},
    )
    # Valores do processo de verbas são forçados pelos totais das verbas vinculadas.
    _forcar_campos_canonicos_processo_verbas(processo)

    data["processo-tipo_pagamento"] = str(tipo_pagamento_verbas.id)
    data["processo-extraorcamentario"] = ""
    # A capa de verbas não exibe o subtipo: mantém o que o processo já tem.
    data["processo-subtipo_pagamento"] = str(processo.subtipo_pagamento_id or "")

    return data


@require_POST
@permission_required("verbas_indenizatorias.pode_gerenciar_processos_verbas", raise_exception=True)
def editar_processo_verbas_capa_action(request, pk):
    """Spoke POST da capa de processos de verbas."""
    from django.core.exceptions import PermissionDenied
    processo = _obter_processo_verbas_ou_404(pk)
    if not _pode_gerenciar_processo_verbas_da_entidade(request.user, processo):
        raise PermissionDenied("Acesso negado para edição deste processo de verbas.")
    data = _montar_post_capa_com_campos_canonicos(request, processo)
    processo_form = ProcessoForm(data, request.FILES, instance=processo, prefix="processo")

    if not processo_form.is_valid():
        for field_errors in processo_form.errors.values():
            for err in field_errors:
                messages.error(request, err)
        messages.error(request, "Verifique os erros na capa do processo.")
        return redirect("verbas_indenizatorias:processo_verbas_edit_capa", pk=pk)

    processo_form.save()
    _forcar_campos_canonicos_processo_verbas(processo)
    messages.success(request, f"Capa do Processo #{processo.id} atualizada com sucesso!")
    return redirect("verbas_indenizatorias:processo_verbas_detail", pk=processo.id)


@require_POST
@permission_required("verbas_indenizatorias.pode_gerenciar_processos_verbas", raise_exception=True)
def editar_processo_verbas_pendencias_action(request, pk):
    """Spoke POST de pendências para processos de verbas."""
    from django.core.exceptions import PermissionDenied
    processo = _obter_processo_verbas_ou_404(pk)
    if not _pode_gerenciar_processo_verbas_da_entidade(request.user, processo):
        raise PermissionDenied("Acesso negado para edição deste processo de verbas.")
    pendencia_formset = PendenciaFormSet(request.POST, instance=processo, prefix="pendencia")
    pendencia_formset.usuario = request.user

    if not pendencia_formset.is_valid():
        messages.error(request, "Verifique os erros nas pendências.")
        return redirect("verbas_indenizatorias:processo_verbas_edit_pendencias", pk=pk)

    pendencia_formset.save()
    _forcar_campos_canonicos_processo_verbas(processo)
    messages.success(request, f"Pendências do Processo #{processo.id} atualizadas com sucesso!")
    return redirect("verbas_indenizatorias:processo_verbas_detail", pk=processo.id)


@require_POST
@permission_required("verbas_indenizatorias.pode_gerenciar_processos_verbas", raise_exception=True)
def editar_processo_verbas_documentos_action(request, pk):
    """Spoke POST de documentos do processo de verbas."""
    from django.core.exceptions import PermissionDenied
    processo = _obter_processo_verbas_ou_404(pk)
    if not _pode_gerenciar_processo_verbas_da_entidade(request.user, processo):
        raise PermissionDenied("Acesso negado para edição deste processo de verbas.")
    documento_formset = DocumentoFormSet(request.POST, request.FILES, instance=processo, prefix="documento")

    if not documento_formset.is_valid():
        messages.error(request, "Verifique os erros nos documentos.")
        return redirect("verbas_indenizatorias:processo_verbas_edit_documentos", pk=pk)

    with transaction.atomic():
        documento_formset.save()
        reordenar_documentos(processo.documentos)
    messages.success(request, f"Documentos do Processo #{processo.id} atualizados com sucesso!")
    return redirect("verbas_indenizatorias:processo_verbas_detail", pk=processo.id)
