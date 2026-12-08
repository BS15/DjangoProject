"""Serviços canônicos para o ciclo de prestação de contas de suprimentos de fundos.

As mudanças de estado são transições do motor (``workflows/prestacao_suprimento.yaml``), chamadas
pela ação: ``enviar``, ``devolver_para_correcao`` e ``aprovar``. Guardas (comprovante do saldo,
processo pago) e efeitos (devolução do saldo, encerramento do suprimento) estão na definição; aqui
ficam os dados da etapa e a segregação de funções, que depende do usuário.
"""

import logging

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from commons.workflow.excecoes import TransicaoBloqueada

logger = logging.getLogger(__name__)


def obter_ou_criar_prestacao_suprimento(suprimento):
    """Obtém ou cria a prestação de contas do suprimento (nasce no estado inicial do fluxo)."""
    from apps.suprimentos.models import PrestacaoContasSuprimento

    prestacao, _ = PrestacaoContasSuprimento.objects.get_or_create(suprimento=suprimento)
    return prestacao


def _transicionar(obj, acao, user, **kwargs):
    try:
        return obj.transicionar(acao, user, **kwargs)
    except TransicaoBloqueada as exc:
        raise ValidationError(exc.erros) from exc


def prestou_as_contas(user, prestacao) -> bool:
    """Quem prestou as contas (o suprido ou quem enviou) não revisa a própria prestação."""
    suprido = prestacao.suprimento.suprido
    return bool(
        (suprido and suprido.usuario_id and suprido.usuario_id == user.pk)
        or (prestacao.submetido_por_id and prestacao.submetido_por_id == user.pk)
    )


def _exigir_segregacao(user, prestacao):
    if prestou_as_contas(user, prestacao):
        raise PermissionDenied("Quem prestou as contas não pode revisar a própria prestação.")


def enviar_prestacao_suprimento(prestacao, comprovante, data_devolucao, user, documento_correcao=None):
    """Registra o envio da prestação pelo suprido (ação ``enviar``).

    Primeiro envio: o comprovante é o depósito do saldo (o valor registrado é o saldo do momento).
    Reenvio (prestação devolvida para correção): só acréscimo. O comprovante vira devolução complementar,
    no valor que falta comprovar (glosas), e ``documento_correcao`` (nota reemitida, declaração) é anexado;
    as despesas enviadas não mudam. A guarda ``saldo_suprimento_comprovado`` confere saldo + glosas.
    """
    from apps.suprimentos.models import AnexoCorrecaoSuprimento
    from commons.workflow.api import get_workflow

    reenvio = prestacao.ja_enviada
    complementar = None
    if comprovante and reenvio and prestacao.comprovante_devolucao:
        complementar = AnexoCorrecaoSuprimento(
            prestacao=prestacao, tipo=AnexoCorrecaoSuprimento.DEVOLUCAO, arquivo=comprovante,
            valor=prestacao.valor_a_comprovar, data=data_devolucao, enviado_por=user,
        )
        prestacao._valor_complementar_pendente = complementar.valor
    elif comprovante:
        prestacao.comprovante_devolucao = comprovante
        prestacao.valor_devolucao = max(prestacao.suprimento.saldo_remanescente, 0)
        if data_devolucao:
            prestacao.data_devolucao = data_devolucao
    elif data_devolucao and not reenvio:
        prestacao.data_devolucao = data_devolucao
    prestacao.termo_fidedignidade_assinado = True

    # Confere antes de gravar o arquivo: recusa não deixa comprovante órfão no armazenamento.
    try:
        erros = get_workflow(prestacao).verificar(prestacao, "enviar")
    except TransicaoBloqueada as exc:
        erros = exc.erros
    if erros:
        raise ValidationError(erros)

    with transaction.atomic():
        if complementar is not None:
            complementar.save()
        if documento_correcao:
            AnexoCorrecaoSuprimento.objects.create(
                prestacao=prestacao, tipo=AnexoCorrecaoSuprimento.DOCUMENTO, arquivo=documento_correcao,
                enviado_por=user,
            )
        prestacao.submetido_em = timezone.now()
        prestacao.submetido_por = user
        prestacao.save(update_fields=[
            "comprovante_devolucao", "data_devolucao", "valor_devolucao", "termo_fidedignidade_assinado",
            "submetido_em", "submetido_por",
        ])
        _transicionar(prestacao, "enviar", user)
    logger.info(
        "mutation=enviar_prestacao_suprimento suprimento_id=%s prestacao_id=%s user_id=%s",
        prestacao.suprimento_id, prestacao.pk, user.pk,
    )
    return prestacao


def encerrar_prestacao_suprimento(prestacao, user):
    """Revisor aprova a prestação (ação ``aprovar``).

    Pela definição: só com o processo já pago; registra a devolução do saldo remanescente no
    processo, com o comprovante da prestação, e encerra o suprimento, o que libera a conferência
    do processo (guarda ``prestacao_suprimento_encerrada``).
    """
    _exigir_segregacao(user, prestacao)
    with transaction.atomic():
        prestacao = _transicionar(prestacao, "aprovar", user)
        prestacao.encerrado_em = timezone.now()
        prestacao.encerrado_por = user
        prestacao.save(update_fields=["encerrado_em", "encerrado_por"])
    logger.info(
        "mutation=encerrar_prestacao_suprimento suprimento_id=%s prestacao_id=%s user_id=%s",
        prestacao.suprimento_id, prestacao.pk, user.pk,
    )
    return prestacao


def glosar_despesa(prestacao, despesa, user, motivo):
    """Revisor glosa uma despesa da prestação enviada: ela fica registrada, mas não é aceita.

    O valor passa a compor o que o suprido recolhe; se o depósito do envio não cobre, a aprovação fica
    bloqueada até o suprido anexar o comprovante complementar (devolução para correção).
    """
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError("Informe o motivo da glosa.")
    _exigir_revisao_em_curso(user, prestacao, despesa)
    despesa.glosada = True
    despesa.motivo_glosa = motivo
    despesa.glosada_em = timezone.now()
    despesa.glosada_por = user
    despesa.save(update_fields=["glosada", "motivo_glosa", "glosada_em", "glosada_por"])
    logger.info("mutation=glosar_despesa_suprimento prestacao_id=%s despesa_id=%s user_id=%s",
                prestacao.pk, despesa.pk, user.pk)
    return despesa


def desfazer_glosa(prestacao, despesa, user):
    """Revisor volta atrás numa glosa (a despesa volta a ser aceita)."""
    _exigir_revisao_em_curso(user, prestacao, despesa)
    despesa.glosada = False
    despesa.motivo_glosa = ""
    despesa.glosada_em = None
    despesa.glosada_por = None
    despesa.save(update_fields=["glosada", "motivo_glosa", "glosada_em", "glosada_por"])
    return despesa


def _exigir_revisao_em_curso(user, prestacao, despesa):
    from commons.workflow.api import get_workflow

    _exigir_segregacao(user, prestacao)
    if despesa.suprimento_id != prestacao.suprimento_id:
        raise ValidationError("A despesa não é desta prestação.")
    acoes = {t.acao for t in get_workflow(prestacao).transicoes_disponiveis(prestacao, user)}
    if not acoes & {"aprovar", "devolver_para_correcao"}:
        raise ValidationError("Só é possível glosar durante a revisão da prestação (aguardando revisão).")


def devolver_prestacao_suprimento(prestacao, user, motivo):
    """Revisor devolve a prestação enviada ao suprido para correção (ação ``devolver_para_correcao``).

    O suprido só acrescenta (comprovante de devolução complementar, documento de correção) e reenvia:
    as despesas enviadas não mudam. O termo de fidedignidade precisa ser aceito de novo.
    """
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError("Informe o motivo da devolução para correção.")
    _exigir_segregacao(user, prestacao)
    with transaction.atomic():
        prestacao = _transicionar(prestacao, "devolver_para_correcao", user, justificativa=motivo)
        prestacao.termo_fidedignidade_assinado = False
        prestacao.motivo_devolucao = motivo
        prestacao.devolvido_em = timezone.now()
        prestacao.devolvido_por = user
        prestacao.save(update_fields=[
            "termo_fidedignidade_assinado", "motivo_devolucao", "devolvido_em", "devolvido_por",
        ])
    logger.info(
        "mutation=devolver_prestacao_suprimento suprimento_id=%s prestacao_id=%s user_id=%s",
        prestacao.suprimento_id, prestacao.pk, user.pk,
    )
    return prestacao
