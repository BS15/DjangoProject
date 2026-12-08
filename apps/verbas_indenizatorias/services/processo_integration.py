"""Hooks de integração entre verbas indenizatórias e Processo."""

import logging

logger = logging.getLogger(__name__)

# Verbas indenizatórias são pagas em lote aos beneficiários por remessa bancária.
FORMA_PAGAMENTO_VERBAS = "REMESSA BANCÁRIA"


def criar_processo_e_vincular_verbas(itens, tipo_verba, credor_obj, usuario=None):
    """Cria processo de agrupamento e vincula lote de verbas em transação atômica."""
    from django.db import transaction

    from apps.pagamentos import fluxo as fluxo_processo
    from apps.pagamentos.models import (
        AssinaturaEletronica,
        FormasPagamento,
        Processo,
        TiposPagamento,
    )
    from apps.verbas_indenizatorias.models import Diaria
    from apps.verbas_indenizatorias.pdf_generators import VERBAS_DOCUMENT_REGISTRY
    from commons.shared.pdf_response import gerar_documento_bytes
    from commons.shared.signature_services import criar_assinatura_rascunho

    total = sum(item.valor_total for item in itens if item.valor_total)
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
            estado=fluxo_processo.estado_de_entrada(),  # entrada etiquetada no YAML (ou o inicial)
            tipo_pagamento=tipo_pagamento_verbas,
            forma_pagamento=forma_pagamento_verbas,
        )

        for item in itens:
            item.processo = novo_processo
            item.save()
            # Toda verba agrupada sai de REVISADA: a lista e a caixa de entrada mostram que ela já
            # está num processo (achado da rodada de 08/12: o reembolso continuava REVISADA).
            item.transicionar("enviar_para_pagamento", usuario)
            if isinstance(item, Diaria):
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

    anexar_pedidos_das_verbas(novo_processo)
    return novo_processo, falhas_pcd


def anexar_pedidos_das_verbas(processo):
    """Anexa ao processo a PCD de cada diária e o requerimento (com o cálculo) de cada reembolso.

    Chamado no agrupamento: o ordenador, a contabilidade e o conselho conferem o processo pelos
    documentos dele, sem abrir cada verba (achado da rodada de 08/12: o processo de verbas chegava
    à autorização sem nenhum documento). Recibos de jeton e auxílio continuam sendo gerados só no
    pagamento. Uma falha de PDF não desfaz o agrupamento: o documento volta a ser gerado no pagamento.
    """
    try:
        _anexar_pcds_e_requerimentos(processo)
    except (OSError, RuntimeError, TypeError, ValueError):
        logger.exception("Falha ao anexar os pedidos das verbas do processo %s", processo.pk)


def _anexar_pcds_e_requerimentos(processo):
    from apps.pagamentos.services.processo_documentos import gerar_anexo_por_tipo
    from apps.verbas_indenizatorias.pdf_generators import VERBAS_DOCUMENT_REGISTRY

    for diaria in processo.diarias.all():
        identificador = diaria.numero_siscac or diaria.id
        gerar_anexo_por_tipo(
            processo,
            "pcd",
            diaria,
            f"PCD_{identificador}.pdf",
            "PROPOSTA DE CONCESSÃO DE DIÁRIAS (PCD)",
            registry=VERBAS_DOCUMENT_REGISTRY,
        )

    for reembolso in processo.reembolsos_combustivel.all():
        identificador = reembolso.numero_sequencial or reembolso.id
        gerar_anexo_por_tipo(
            processo,
            "recibo_reembolso",
            reembolso,
            f"Requerimento_Reembolso_{identificador}.pdf",
            "REQUERIMENTO DE REEMBOLSO DE COMBUSTÍVEL",
            registry=VERBAS_DOCUMENT_REGISTRY,
        )


def gerar_documentos_relacionados_por_transicao(processo, status_anterior, novo_status):
    """Gera documentos de verbas quando o processo atinge marcos de pagamento."""
    from apps.pagamentos.services.processo_documentos import gerar_anexo_por_tipo
    from apps.verbas_indenizatorias.pdf_generators import VERBAS_DOCUMENT_REGISTRY

    entrou_em_pago = not status_anterior.startswith("PAGO") and novo_status.startswith("PAGO")
    if not entrou_em_pago:
        return

    # PCD e requerimento já entram no agrupamento; aqui cobrem verbas vinculadas depois (o nome do
    # arquivo evita duplicar).
    _anexar_pcds_e_requerimentos(processo)

    for jeton in processo.jetons.all():
        identificador = jeton.numero_sequencial or jeton.id
        gerar_anexo_por_tipo(
            processo,
            "recibo_jeton",
            jeton,
            f"Recibo_Jeton_{identificador}.pdf",
            "RECIBO DE PAGAMENTO",
            registry=VERBAS_DOCUMENT_REGISTRY,
        )

    for auxilio in processo.auxilios_representacao.all():
        identificador = auxilio.numero_sequencial or auxilio.id
        gerar_anexo_por_tipo(
            processo,
            "recibo_auxilio",
            auxilio,
            f"Recibo_Auxilio_{identificador}.pdf",
            "RECIBO DE PAGAMENTO",
            registry=VERBAS_DOCUMENT_REGISTRY,
        )


def pagar_verbas_do_processo(processo, usuario=None):
    """Marca como pagas, pelo motor, as verbas do processo que acabou de ser pago.

    Diária dentro de processo está sempre em ``enviada_pagamento`` (agrupamento e vínculo garantem
    isso) e segue pela transição ``pagar``. Jeton, reembolso e auxílio são vinculados pelo cadastro,
    em qualquer etapa, e seguem por ``pagar_vinculo_direto``. Verbas já pagas ou canceladas (o
    cancelamento pós-pagamento mantém a verba no processo) não mudam. Uma verba fora do fluxo
    recusa a transição, e a baixa do processo inteira é desfeita.
    """
    from django.core.exceptions import ValidationError

    from apps.verbas_indenizatorias.constants import EstadoVerba

    finais = {EstadoVerba.PAGA, EstadoVerba.CANCELADO}
    for diaria in processo.diarias.all():
        if diaria.estado in finais:
            continue
        try:
            diaria.transicionar("pagar", usuario, automatica=True)
        except ValidationError as exc:
            raise ValidationError(
                f"Diária #{diaria.numero_siscac or diaria.id} não pode ser marcada como PAGA "
                f"({' '.join(exc.messages)}) Revise a diária e vincule-a novamente ao processo."
            ) from exc

    conjuntos = (
        processo.reembolsos_combustivel.all(),
        processo.jetons.all(),
        processo.auxilios_representacao.all(),
    )
    for queryset in conjuntos:
        for item in queryset:
            if item.estado in finais:
                continue
            transicao = "pagar" if item.estado == EstadoVerba.ENVIADA_PAGAMENTO else "pagar_vinculo_direto"
            item.transicionar(transicao, usuario, automatica=True)


def sincronizar_relacoes_apos_transicao(processo, status_anterior, novo_status, usuario=None):
    """Compatibilidade: pagar as verbas quando o processo entra num estado PAGO* (rótulos)."""
    if novo_status.upper().startswith("PAGO"):
        pagar_verbas_do_processo(processo, usuario)
