"""Serviços canônicos de revisão de processos no pós-pagamento."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from apps.pagamentos.domain_models import (
    Processo,
    StatusChoicesPendencias,
    TiposDeDocumento,
)


def obter_tipos_documento_para_processo(processo):
    """Retorna tipos documentais ativos válidos para o processo informado.

    Gerais (sem tipo) ∪ do tipo do processo sem subtipo ∪ do subtipo do processo.
    """
    filtro = Q(tipo_pagamento__isnull=True) | Q(
        tipo_pagamento_id=processo.tipo_pagamento_id, subtipo_pagamento__isnull=True
    )
    if processo.subtipo_pagamento_id:
        filtro |= Q(subtipo_pagamento_id=processo.subtipo_pagamento_id)
    return TiposDeDocumento.objects.filter(ativo=True).filter(filtro)


class TransicaoNaoPermitida(ValidationError):
    """Ação de fluxo pedida para um processo fora do status (ou contexto) de origem exigido."""


def exigir_status_origem(processo, status_origem):
    """Garante que o processo está num dos estados (códigos) aceitos pela ação, antes de gravar dados.

    ``status_origem`` aceita um código ou uma coleção; ``None`` desativa a checagem. A transição em
    si é conferida de novo pelo motor; esta checagem serve às ações que gravam algo antes dela.
    """
    if status_origem is None:
        return
    aceitos = {status_origem} if isinstance(status_origem, str) else set(status_origem)
    if processo.estado not in {str(s) for s in aceitos}:
        raise TransicaoNaoPermitida(
            f"Ação não permitida: o processo #{processo.pk} está em "
            f"\"{processo.rotulo_estado or 'SEM ESTADO'}\" e não na etapa desta ação."
        )


def _origens_da_transicao(processo, transicao):
    """Estados de origem da ação (``acao:`` da transição) na versão do processo; vazio se ausente."""
    return processo.workflow.definicao.origens_da_acao(transicao)


def exigir_acao_disponivel(processo, acao):
    """``exigir_status_origem`` pelos estados de origem da ação, não por código de estado fixo."""
    exigir_status_origem(processo, _origens_da_transicao(processo, acao))


def registrar_recusa_processo(*, request_user, processo, form, transicao, validar=None):
    """Registra a pendência da recusa e executa a transição de devolução (``recusar_*``).

    ``validar`` é chamado com o processo travado. Fora da etapa da ação, levanta
    ``TransicaoNaoPermitida`` sem gravar nada; a pendência vira a justificativa da transição.
    """
    with transaction.atomic():
        processo_lock = Processo.objects.select_for_update().get(pk=processo.pk)
        exigir_status_origem(processo_lock, _origens_da_transicao(processo_lock, transicao))
        if validar:
            validar(processo_lock)
        pendencia = form.save(commit=False)
        pendencia.processo = processo_lock
        status_pendencia, _ = StatusChoicesPendencias.objects.get_or_create(
            opcao_status__iexact="A RESOLVER",
            defaults={"opcao_status": "A RESOLVER"},
        )
        pendencia.status = status_pendencia
        pendencia.save()
        justificativa = " - ".join(p for p in (str(pendencia.tipo or ""), pendencia.descricao or "") if p)
        processo_lock.transicionar(transicao, request_user, justificativa=justificativa or "Recusa")
    return processo_lock


def salvar_documentos_sem_exclusao(doc_formset, processo):
    """Salva apenas inclusões/atualizações de documentos, ignorando exclusões."""
    for form in doc_formset.forms:
        if not form.cleaned_data:
            continue
        should_delete = form.cleaned_data.get("DELETE", False)
        is_existing = bool(form.instance.pk)
        if should_delete:
            continue
        if form.has_changed() or not is_existing:
            instance = form.save(commit=False)
            instance.processo = processo
            instance.save()


def persistir_revisao_processo(
    *,
    processo,
    doc_formset,
    pendencia_formset,
    lock_documents=False,
    transicao=None,
    usuario=None,
):
    """Persiste alterações da revisão e, com ``transicao``, executa-a pelo motor."""
    with transaction.atomic():
        processo_lock = Processo.objects.select_for_update().get(pk=processo.pk)
        salvar_documentos_sem_exclusao(doc_formset, processo_lock)
        if lock_documents:
            processo_lock.documentos.all().update(imutavel=True)

        pendencia_formset.instance = processo_lock
        pendencia_formset.save()

        if transicao:
            processo_lock.transicionar(transicao, usuario)

    return processo_lock


def aprovar_processo_por_id(*, processo_id, transicao, usuario, validar=None):
    """Executa a transição de aprovação com o processo travado.

    ``validar`` (regra da tela, ex.: reunião ativa) roda antes, com o processo travado; fora da
    etapa da ação o motor recusa a transição.
    """
    with transaction.atomic():
        processo = Processo.objects.select_for_update().get(id=processo_id)
        exigir_status_origem(processo, _origens_da_transicao(processo, transicao))
        if validar:
            validar(processo)
        processo.transicionar(transicao, usuario)
    return processo


__all__ = [
    "TransicaoNaoPermitida",
    "aprovar_processo_por_id",
    "exigir_acao_disponivel",
    "exigir_status_origem",
    "obter_tipos_documento_para_processo",
    "persistir_revisao_processo",
    "registrar_recusa_processo",
    "salvar_documentos_sem_exclusao",
]