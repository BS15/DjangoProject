"""Hooks de integração entre verbas indenizatórias e Processo."""

import logging

logger = logging.getLogger(__name__)

# Verbas indenizatórias são pagas em lote aos beneficiários por remessa bancária.
FORMA_PAGAMENTO_VERBAS = "REMESSA BANCÁRIA"


def criar_processo_e_vincular_verbas(itens, tipo_verba, credor_obj, usuario=None):
    """Cria processo de agrupamento e vincula lote de verbas em transação atômica."""
    from django.db import transaction

    from apps.pagamentos.models import (
        AssinaturaEletronica,
        FormasPagamento,
        Processo,
        StatusOpcoesProcesso,
        TiposPagamento,
    )
    from apps.verbas_indenizatorias.models import Diaria
    from apps.verbas_indenizatorias.pdf_generators import VERBAS_DOCUMENT_REGISTRY
    from commons.shared.pdf_response import gerar_documento_bytes
    from commons.shared.signature_services import criar_assinatura_rascunho

    total = sum(item.valor_total for item in itens if item.valor_total)
    status_padrao, _ = StatusOpcoesProcesso.objects.get_or_create(
        opcao_status__iexact="A PAGAR - PENDENTE AUTORIZAÇÃO",
        defaults={"opcao_status": "A PAGAR - PENDENTE AUTORIZAÇÃO"},
    )
    tipo_pagamento_verbas, _ = TiposPagamento.objects.get_or_create(
        tipo_pagamento__iexact="VERBAS INDENIZATÓRIAS",
        defaults={"tipo_pagamento": "VERBAS INDENIZATÓRIAS"},
    )
    forma_pagamento_verbas, _ = FormasPagamento.objects.get_or_create(
        forma_pagamento__iexact=FORMA_PAGAMENTO_VERBAS,
        defaults={"forma_pagamento": FORMA_PAGAMENTO_VERBAS},
    )

    falhas_pcd = []
    with transaction.atomic():
        novo_processo = Processo.objects.create(
            credor=credor_obj,
            valor_bruto=total,
            valor_liquido=total,
            detalhamento=f"Agrupamento de {tipo_verba.capitalize()}s",
            status=status_padrao,
            tipo_pagamento=tipo_pagamento_verbas,
            forma_pagamento=forma_pagamento_verbas,
        )

        for item in itens:
            item.processo = novo_processo
            if isinstance(item, Diaria):
                item.avancar_status("ENVIADA PARA PAGAMENTO")
                try:
                    pdf_bytes = gerar_documento_bytes("pcd", item, VERBAS_DOCUMENT_REGISTRY)
                    criar_assinatura_rascunho(
                        entidade=item,
                        tipo_documento="PCD",
                        criador=usuario,
                        pdf_bytes=pdf_bytes,
                        nome_arquivo=f"PCD_{item.id}.pdf",
                        assinatura_model=AssinaturaEletronica,
                    )
                except (OSError, RuntimeError, TypeError, ValueError):
                    logger.exception("Falha ao gerar PCD da diária %s", item.id)
                    falhas_pcd.append(item.numero_siscac or item.id)
            item.save()

    return novo_processo, falhas_pcd


def gerar_documentos_relacionados_por_transicao(processo, status_anterior, novo_status):
    """Gera documentos de verbas quando o processo atinge marcos de pagamento."""
    from apps.pagamentos.services.processo_documentos import gerar_anexo_por_tipo

    entrou_em_pago = not status_anterior.startswith("PAGO") and novo_status.startswith("PAGO")
    if not entrou_em_pago:
        return

    for diaria in processo.diarias.all():
        identificador = diaria.numero_siscac or diaria.id
        gerar_anexo_por_tipo(
            processo,
            "pcd",
            diaria,
            f"PCD_{identificador}.pdf",
            "PROPOSTA DE CONCESSÃO DE DIÁRIAS (PCD)",
        )

    for reembolso in processo.reembolsos_combustivel.all():
        identificador = reembolso.numero_sequencial or reembolso.id
        gerar_anexo_por_tipo(
            processo,
            "recibo_reembolso",
            reembolso,
            f"Requerimento_Reembolso_{identificador}.pdf",
            "REQUERIMENTO DE REEMBOLSO DE COMBUSTÍVEL",
        )

    for jeton in processo.jetons.all():
        identificador = jeton.numero_sequencial or jeton.id
        gerar_anexo_por_tipo(
            processo,
            "recibo_jeton",
            jeton,
            f"Recibo_Jeton_{identificador}.pdf",
            "RECIBO DE PAGAMENTO",
        )

    for auxilio in processo.auxilios_representacao.all():
        identificador = auxilio.numero_sequencial or auxilio.id
        gerar_anexo_por_tipo(
            processo,
            "recibo_auxilio",
            auxilio,
            f"Recibo_Auxilio_{identificador}.pdf",
            "RECIBO DE PAGAMENTO",
        )


def sincronizar_relacoes_apos_transicao(processo, status_anterior, novo_status, usuario=None):
    """Propaga status do processo pago para verbas agrupadas."""
    if not novo_status.startswith("PAGO"):
        return

    from django.core.exceptions import ValidationError

    from apps.verbas_indenizatorias.constants import (
        STATUS_VERBA_CANCELADA,
        STATUS_VERBA_PAGA,
    )

    # Diárias passam pelo turnpike: dentro de processo elas estão sempre em ENVIADA PARA PAGAMENTO
    # (agrupamento e vínculo garantem isso). Já pagas ou canceladas (cancelamento pós-pagamento
    # mantém a diária no processo) não mudam.
    for diaria in processo.diarias.select_related("status"):
        status_diaria = ((diaria.status.status_choice if diaria.status else "") or "").upper()
        if status_diaria in {STATUS_VERBA_PAGA, STATUS_VERBA_CANCELADA}:
            continue
        if usuario:
            diaria._history_user = usuario
        try:
            diaria.avancar_status(STATUS_VERBA_PAGA)
        except ValidationError as exc:
            # A baixa do processo é atômica: recusar aqui desfaz o pagamento inteiro.
            raise ValidationError(
                f"Diária #{diaria.numero_siscac or diaria.id} não pode ser marcada como PAGA "
                f"({' '.join(exc.messages)}) Revise a diária e vincule-a novamente ao processo."
            ) from exc

    conjuntos = (
        processo.reembolsos_combustivel.all(),
        processo.jetons.all(),
        processo.auxilios_representacao.all(),
    )
    # Verba cancelada após o pagamento continua no processo; não volta a PAGA nas transições PAGO*.
    for queryset in conjuntos:
        for item in queryset.select_related("status"):
            status_item = ((item.status.status_choice if item.status else "") or "").upper()
            if status_item in {STATUS_VERBA_PAGA, STATUS_VERBA_CANCELADA}:
                continue
            if usuario:
                item._history_user = usuario
            item.definir_status(STATUS_VERBA_PAGA)
