"""Fila de saída (outbox) para o sistema de processos (plano, seção 5.4).

Efeitos de workflow **não chamam a rede**: gravam um ``EnvioExterno`` na mesma transação da
transição; depois do commit, o envio é tentado na hora e, se falhar, ``manage.py
sistema_processos_enviar`` repete com espera crescente. Um sistema externo fora do ar nunca impede
um pagamento, e nenhum envio se perde ou é feito duas vezes (o UUID do envio é a chave de
idempotência).

Cada evento tem um tratador registrado com ``@tratador("evento")`` nos módulos
``integracao_sistema_processos.py`` dos apps (descobertos no ``ready`` do app).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import timedelta

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.utils import timezone

from commons.integracoes.models import EnvioExterno
from commons.integracoes.sistema_processos import (
    ErroIntegracao,
    ErroTemporario,
    obter_backend,
)

logger = logging.getLogger(__name__)

TRATADORES: dict[str, Callable] = {}


def tratador(evento: str):
    """Registra ``fn(envio, backend) -> dict`` (resposta gravada no envio) para um evento."""
    def decorador(fn):
        TRATADORES[evento] = fn
        return fn
    return decorador


def max_tentativas() -> int:
    return int(getattr(settings, "SISTEMA_PROCESSOS_MAX_TENTATIVAS", 8) or 8)


def _espera(tentativas: int) -> timedelta:
    return timedelta(minutes=min(2 ** max(tentativas - 1, 0), 24 * 60))


def enfileirar(obj, evento: str, *, payload: dict | None = None, usuario=None, backend=None,
               enviar_agora: bool = True, deduplicar: bool = True) -> EnvioExterno | None:
    """Grava o envio (sem backend ativo, não faz nada). Um envio igual ainda pendente não é duplicado
    (``deduplicar=False`` para eventos que se repetem de verdade, como documentos complementares)."""
    backend = backend or obter_backend()
    if not backend.ativo:
        return None
    ct = ContentType.objects.get_for_model(obj)
    existente = EnvioExterno.objects.filter(
        content_type=ct, object_id=obj.pk, evento=evento, sistema=backend.nome,
        situacao__in=[EnvioExterno.PENDENTE, EnvioExterno.ERRO],
    ).first() if deduplicar else None
    if existente:
        return existente
    envio = EnvioExterno.objects.create(
        content_type=ct, object_id=obj.pk, sistema=backend.nome, evento=evento, payload=payload or {},
        criado_por=usuario if getattr(usuario, "pk", None) else None, proxima_tentativa=timezone.now(),
    )
    logger.info("mutation=enfileirar_envio_externo envio_id=%s evento=%s objeto=%s#%s", envio.pk, evento,
                ct.model, obj.pk)
    if enviar_agora and getattr(settings, "SISTEMA_PROCESSOS_ENVIAR_NA_HORA", True):
        transaction.on_commit(lambda: processar(envio.pk), robust=True)
    return envio


def processar(envio_id: int, *, backend=None) -> EnvioExterno:
    """Tenta um envio. O que o tratador grava só fica se ele terminar sem erro."""
    backend = backend or obter_backend()
    envio = EnvioExterno.objects.get(pk=envio_id)
    if envio.situacao in (EnvioExterno.ENVIADO, EnvioExterno.DESISTIDO):
        return envio
    fn = TRATADORES.get(envio.evento)
    try:
        if fn is None:
            raise ErroIntegracao(f"Nenhum tratador para o evento {envio.evento}.")
        with transaction.atomic():
            envio = EnvioExterno.objects.select_for_update().get(pk=envio_id)
            if envio.situacao in (EnvioExterno.ENVIADO, EnvioExterno.DESISTIDO):
                return envio
            resposta = fn(envio, backend) or {}
            envio.situacao = EnvioExterno.ENVIADO
            envio.resposta = resposta
            envio.enviado_em = timezone.now()
            envio.ultimo_erro = ""
            envio.tentativas += 1
            envio.save(update_fields=["situacao", "resposta", "enviado_em", "ultimo_erro", "tentativas"])
    except Exception as exc:  # noqa: BLE001 — qualquer falha vira erro legível na tela Integrações
        envio.refresh_from_db()
        envio.tentativas += 1
        envio.situacao = EnvioExterno.ERRO
        temporario = isinstance(exc, ErroTemporario)
        envio.ultimo_erro = f"{'Temporário' if temporario else 'Erro'}: {exc}"[:2000]
        envio.proxima_tentativa = timezone.now() + _espera(envio.tentativas)
        envio.save(update_fields=["tentativas", "situacao", "ultimo_erro", "proxima_tentativa"])
        log = logger.warning if isinstance(exc, ErroIntegracao) else logger.exception
        log("Envio externo %s (%s) falhou: %s", envio.pk, envio.evento, exc)
    return envio


def enviar_pendentes(*, backend=None, agora=None) -> dict:
    """Processa os envios pendentes e os com erro cuja próxima tentativa chegou (cron)."""
    backend = backend or obter_backend()
    agora = agora or timezone.now()
    ids = list(EnvioExterno.objects.filter(
        situacao__in=[EnvioExterno.PENDENTE, EnvioExterno.ERRO], tentativas__lt=max_tentativas(),
        proxima_tentativa__lte=agora, sistema=backend.nome,
    ).order_by("criado_em").values_list("pk", flat=True))
    resultado = {"enviados": 0, "erros": 0}
    for pk in ids:
        envio = processar(pk, backend=backend)
        resultado["enviados" if envio.situacao == EnvioExterno.ENVIADO else "erros"] += 1
    return resultado


def reenviar(envio: EnvioExterno, usuario, *, backend=None) -> EnvioExterno:
    """Botão "reenviar" da tela Integrações: tenta já, mesmo além do limite de tentativas."""
    if envio.situacao == EnvioExterno.ENVIADO:
        return envio
    EnvioExterno.objects.filter(pk=envio.pk).update(situacao=EnvioExterno.PENDENTE, proxima_tentativa=timezone.now())
    logger.info("mutation=reenviar_envio_externo envio_id=%s user_id=%s", envio.pk, getattr(usuario, "pk", None))
    return processar(envio.pk, backend=backend)


def desistir(envio: EnvioExterno, *, justificativa: str, usuario) -> EnvioExterno:
    from django.core.exceptions import ValidationError

    justificativa = (justificativa or "").strip()
    if not justificativa:
        raise ValidationError("Justifique por que o envio não será mais feito.")
    if envio.situacao == EnvioExterno.ENVIADO:
        raise ValidationError("Este envio já foi feito.")
    envio.situacao = EnvioExterno.DESISTIDO
    envio.ultimo_erro = f"Desistido por {usuario.get_username()}: {justificativa}"
    envio.save(update_fields=["situacao", "ultimo_erro"])
    return envio


def envios_do_objeto(obj):
    return EnvioExterno.objects.filter(content_type=ContentType.objects.get_for_model(obj), object_id=obj.pk)


__all__ = ["TRATADORES", "desistir", "enfileirar", "enviar_pendentes", "envios_do_objeto", "processar",
           "reenviar", "tratador"]
