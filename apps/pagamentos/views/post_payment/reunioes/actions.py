"""Acoes POST de gerenciamento de reunioes do conselho."""

import logging

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.pagamentos import fluxo
from apps.pagamentos.domain_models import (
    Processo,
    ReuniaoConselho,
    ReuniaoConselhoStatus,
)
from apps.pagamentos.services.conselho_fiscal import garantir_analises
from apps.pagamentos.views.acesso_fluxo import tela_de_painel

logger = logging.getLogger(__name__)

REUNIAO_STATUS_ANALISE = {ReuniaoConselhoStatus.AGENDADA, ReuniaoConselhoStatus.EM_ANALISE}


@require_POST
@tela_de_painel("pagamentos:conselho_list", "pagamentos.pode_auditar_conselho")
def gerenciar_reunioes_action(request: HttpRequest) -> HttpResponse:
    """Cria reuniao do conselho a partir do formulario do painel."""
    numero = request.POST.get("numero", "").strip()
    trimestre_referencia = request.POST.get("trimestre_referencia", "").strip()
    data_reuniao = request.POST.get("data_reuniao") or None

    if numero and trimestre_referencia:
        try:
            ReuniaoConselho.objects.create(
                numero=int(numero),
                trimestre_referencia=trimestre_referencia,
                data_reuniao=data_reuniao,
            )
            messages.success(request, f"{numero}ª Reunião criada com sucesso.")
        except ValueError:
            messages.error(request, "Número da reunião inválido.")
        except IntegrityError:
            logger.exception(
                "IntegrityError ao criar reunião: numero=%s, trimestre=%s",
                numero,
                trimestre_referencia,
            )
            messages.error(request, "Erro ao criar reunião. Verifique os dados e tente novamente.")
    else:
        messages.warning(request, "Preencha o número e o trimestre de referência.")

    return redirect("pagamentos:reunioes_list")


@require_POST
@tela_de_painel("pagamentos:conselho_list", "pagamentos.pode_auditar_conselho")
def montar_pauta_reuniao_action(request: HttpRequest, reuniao_id: int) -> HttpResponse:
    """Vincula processos selecionados a pauta da reuniao do conselho."""
    reuniao = get_object_or_404(ReuniaoConselho, id=reuniao_id)
    if reuniao.status not in REUNIAO_STATUS_ANALISE:
        messages.error(request, "A reunião selecionada está concluída e não aceita novos processos na pauta.")
        return redirect("pagamentos:montar_pauta_reuniao_detail", reuniao_id=reuniao_id)

    processos_ids = [int(pid) for pid in request.POST.getlist("processos_selecionados") if pid.isdigit()]
    if not processos_ids:
        messages.warning(request, "Nenhum processo selecionado.")
        return redirect("pagamentos:montar_pauta_reuniao_detail", reuniao_id=reuniao_id)

    # pagamentos.md §16.2: a pauta só associa processos CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL.
    with transaction.atomic():
        processos = Processo.objects.select_for_update().filter(
            id__in=processos_ids,
            estado__in=fluxo.origens("aprovar_conselho"),
        )
        updated = 0
        invalidos = []
        for processo in processos:
            processo.reuniao_conselho = reuniao
            try:
                processo.full_clean()
            except ValidationError as exc:
                # Um processo com dado inconsistente não derruba a pauta inteira (era erro 500).
                invalidos.append(f"#{processo.pk}: {' '.join(exc.messages)}")
                continue
            processo.save(update_fields=["reuniao_conselho"])
            updated += 1
        garantir_analises(reuniao)

    for invalido in invalidos:
        messages.error(request, f"Processo {invalido} Não foi incluído na pauta.")
    ignorados = len(set(processos_ids)) - updated - len(invalidos)
    if updated:
        messages.success(request, f"{updated} processo(s) adicionado(s) à pauta.")
    if ignorados:
        messages.warning(
            request,
            f"{ignorados} processo(s) ignorado(s) por não estarem em \"{fluxo.rotulos_estados(fluxo.origens('aprovar_conselho'))}\".",
        )
    return redirect("pagamentos:montar_pauta_reuniao_detail", reuniao_id=reuniao_id)


@require_POST
@tela_de_painel("pagamentos:conselho_list", "pagamentos.pode_auditar_conselho")
def iniciar_conselho_reuniao_action(request: HttpRequest, reuniao_id: int) -> HttpResponse:
    """Inicializa fila de analise para processos selecionados de uma reuniao."""
    reuniao = get_object_or_404(ReuniaoConselho, id=reuniao_id)
    if reuniao.status not in REUNIAO_STATUS_ANALISE:
        messages.error(request, "A reunião selecionada está concluída e não pode iniciar nova análise.")
        return redirect("pagamentos:analise_reuniao_detail", reuniao_id=reuniao_id)

    ids_raw = request.POST.getlist("processo_ids")
    process_ids = [int(pid) for pid in ids_raw if pid.isdigit()]
    if not process_ids:
        messages.warning(request, "Selecione ao menos um processo para iniciar a revisão.")
        return redirect("pagamentos:analise_reuniao_detail", reuniao_id=reuniao_id)

    processos_validos = set(
        Processo.objects.filter(
            id__in=process_ids,
            reuniao_conselho_id=reuniao_id,
            estado__in=fluxo.origens("aprovar_conselho"),
        ).values_list("id", flat=True)
    )
    fila = [pid for pid in process_ids if pid in processos_validos]
    if not fila:
        messages.error(request, "Nenhum processo selecionado é elegível para análise nesta reunião.")
        return redirect("pagamentos:analise_reuniao_detail", reuniao_id=reuniao_id)
    if len(fila) < len(process_ids):
        messages.warning(request, "Alguns processos foram ignorados por não pertencerem à reunião ou estágio esperado.")

    if reuniao.status == ReuniaoConselhoStatus.AGENDADA:
        reuniao.status = ReuniaoConselhoStatus.EM_ANALISE
        reuniao.save(update_fields=["status"])

    request.session["conselho_queue"] = fila
    request.session["conselho_reuniao_id"] = reuniao_id
    request.session.modified = True
    return redirect("pagamentos:conselho_processo_detail", pk=fila[0])


__all__ = [
    "gerenciar_reunioes_action",
    "iniciar_conselho_reuniao_action",
    "montar_pauta_reuniao_action",
]
