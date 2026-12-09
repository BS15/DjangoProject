"""Demandas e o sistema de processos: entrada (busca periódica e aviso) e avisos à origem.

Plano de integração, seções 5.3 e 5.5. A entrada é **idempotente** pelo id externo: a mesma demanda
recebida duas vezes não duplica; a correção de uma demanda devolvida entra na **mesma** demanda
(transição automática ``receber_reenvio``), com os documentos novos e o hash de cada um.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.urls import reverse

from apps.demandas import fluxo
from apps.demandas.models import Demanda
from commons.integracoes.fila import enfileirar, tratador
from commons.integracoes.models import EnvioExterno, ReferenciaExterna
from commons.integracoes.sistema_processos import (
    DemandaExterna,
    ErroIntegracao,
    obter_backend,
)

logger = logging.getLogger(__name__)


def _url_gecap(caminho: str) -> str:
    return f"{(getattr(settings, 'SISTEMA_PROCESSOS_URL_GECAP', '') or '').rstrip('/')}{caminho}"


def _baixar(dto: DemandaExterna, backend, ja_recebidos: set[str]):
    arquivos = []
    for doc in dto.documentos:
        if doc.sha256 and doc.sha256 in ja_recebidos:
            continue
        conteudo = backend.baixar_documento(dto.id, doc.id)
        arquivos.append(ContentFile(conteudo, name=doc.nome or f"{doc.id}.pdf"))
    return arquivos


def registrar_demanda_externa(dto: DemandaExterna, *, backend=None) -> tuple[Demanda | None, str]:
    """Cria a demanda (ou registra o reenvio). Retorna ``(demanda, "nova"|"reenvio"|"ignorada")``."""
    from apps.demandas import services

    backend = backend or obter_backend()
    existente = Demanda.objects.filter(origem=Demanda.ORIGEM_SISTEMA_PROCESSOS, id_externo=dto.id).first()
    if existente is None:
        arquivos = _baixar(dto, backend, set())
        if not arquivos:
            raise ErroIntegracao(f"A demanda {dto.protocolo} chegou sem documentos.")
        metadados = dto.metadados or {}
        dados = {
            "origem": Demanda.ORIGEM_SISTEMA_PROCESSOS, "id_externo": dto.id, "protocolo_externo": dto.protocolo,
            "remetente_nome": (dto.remetente or "Sistema de processos")[:200],
            "remetente_contato": (dto.setor_origem or "")[:200], "assunto": (dto.assunto or dto.protocolo)[:200],
            "recebida_em": dto.recebida_em, "numero_documento": str(metadados.get("numero_documento", ""))[:50],
        }
        with transaction.atomic():
            demanda = services.registrar_demanda(dados=dados, arquivos=arquivos, usuario=None)
            demanda.protocolo_externo = dto.protocolo
            demanda.save(update_fields=["protocolo_externo"])
        logger.info("mutation=receber_demanda_externa demanda_id=%s id_externo=%s", demanda.pk, dto.id)
        return demanda, "nova"

    if fluxo.estado_final(existente) or not dto.reenvio \
            or not fluxo.acao_disponivel(existente, fluxo.ACAO_RECEBER_REENVIO):
        return existente, "ignorada"
    recebidos = set(existente.documentos.values_list("hash_sha256", flat=True))
    arquivos = _baixar(dto, backend, recebidos)
    if not arquivos:
        return existente, "ignorada"
    with transaction.atomic():
        existente.reenvios += 1
        existente.save(update_fields=["reenvios"])
        novos = services._anexar(existente, arquivos, rodada=existente.reenvios)
        services._transicionar(existente, fluxo.ACAO_RECEBER_REENVIO, None, automatica=True,
                               trilha={"rodada": existente.reenvios, "documentos": [d.pk for d in novos],
                                       "origem": "sistema_processos"})
    logger.info("mutation=receber_reenvio_externo demanda_id=%s rodada=%s", existente.pk, existente.reenvios)
    return existente, "reenvio"


def receber_demandas(*, backend=None, desde=None) -> dict:
    """Busca periódica (cron): traz as demandas novas e os reenvios. Uma falha não para as demais."""
    backend = backend or obter_backend()
    resultado = {"nova": 0, "reenvio": 0, "ignorada": 0, "erro": 0}
    if not backend.ativo:
        return resultado
    for dto in backend.listar_demandas(desde):
        try:
            _, situacao = registrar_demanda_externa(dto, backend=backend)
        except (ErroIntegracao, ValidationError) as exc:
            logger.warning("Demanda externa %s não recebida: %s", dto.id, exc)
            resultado["erro"] += 1
            continue
        resultado[situacao] += 1
    return resultado


def receber_uma(demanda_id: str, *, backend=None) -> tuple[Demanda | None, str]:
    """Aviso (webhook): o corpo só diz qual demanda; o conteúdo vem do adaptador."""
    backend = backend or obter_backend()
    dto = backend.obter_demanda(demanda_id)
    if dto is None:
        raise ErroIntegracao(f"Demanda {demanda_id} não encontrada no sistema de processos.")
    return registrar_demanda_externa(dto, backend=backend)


# ------------------------------------------------------------------------------------- saída
def avisar_origem(demanda: Demanda, acao: str, *, justificativa: str = "", usuario=None):
    """Enfileira o aviso à origem (só demandas que vieram do sistema de processos)."""
    if demanda.origem != Demanda.ORIGEM_SISTEMA_PROCESSOS or not demanda.id_externo:
        return None
    if acao == "devolver":
        return enfileirar(demanda, EnvioExterno.DEVOLUCAO, payload={"justificativa": justificativa}, usuario=usuario)
    if acao == "aceitar":
        principal = ReferenciaExterna.objects.none()
        if demanda.juntada and demanda.processo_id:
            principal = ReferenciaExterna.do_objeto(demanda.processo, tipo=ReferenciaExterna.PRINCIPAL)
        evento = EnvioExterno.APENSO if principal.exists() else EnvioExterno.ACEITE
        return enfileirar(demanda, evento, usuario=usuario)
    return None


@tratador(EnvioExterno.ACEITE)
def _enviar_aceite(envio, backend):
    demanda = Demanda.objects.select_related("processo").get(pk=envio.object_id)
    processo = demanda.processo
    referencia = processo.numero_gecap if processo else f"DEMANDA-{demanda.pk}"
    url = _url_gecap(reverse("pagamentos:process_detail", args=[processo.pk])) if processo else ""
    backend.confirmar_aceite(demanda.id_externo, referencia_gecap=referencia, url_gecap=url)
    _referenciar_demanda(demanda, backend, tipo=ReferenciaExterna.DEMANDA)
    return {"referencia": referencia}


@tratador(EnvioExterno.DEVOLUCAO)
def _enviar_devolucao(envio, backend):
    demanda = Demanda.objects.get(pk=envio.object_id)
    backend.devolver_demanda(demanda.id_externo, justificativa=envio.payload.get("justificativa", ""))
    return {"devolvida": demanda.id_externo}


@tratador(EnvioExterno.APENSO)
def _enviar_apenso(envio, backend):
    demanda = Demanda.objects.select_related("processo").get(pk=envio.object_id)
    principal = ReferenciaExterna.do_objeto(demanda.processo, tipo=ReferenciaExterna.PRINCIPAL,
                                            sistema=backend.nome).first()
    if principal is None:
        raise ErroIntegracao("O processo ainda não tem processo principal registrado no sistema externo.")
    backend.apensar(principal.identificador, demanda.id_externo, referencia_gecap=demanda.processo.numero_gecap)
    _referenciar_demanda(demanda, backend, tipo=ReferenciaExterna.APENSO, objeto=demanda.processo)
    return {"principal": principal.protocolo}


def _referenciar_demanda(demanda, backend, *, tipo, objeto=None):
    from django.contrib.contenttypes.models import ContentType
    from django.utils import timezone

    objeto = objeto or demanda
    ReferenciaExterna.objects.get_or_create(
        sistema=backend.nome, tipo=tipo, identificador=demanda.id_externo,
        defaults={"content_type": ContentType.objects.get_for_model(objeto), "object_id": objeto.pk,
                  "protocolo": demanda.protocolo_externo, "confirmada_em": timezone.now()},
    )


def demandas_externas_juntadas_sem_apenso(processo) -> list[Demanda]:
    """Demandas do sistema externo juntadas ao processo antes de ele ser registrado (apensar depois)."""
    feitos = set(ReferenciaExterna.do_objeto(processo, tipo=ReferenciaExterna.APENSO)
                 .values_list("identificador", flat=True))
    return [d for d in processo.demandas.filter(origem=Demanda.ORIGEM_SISTEMA_PROCESSOS, juntada=True)
            if d.id_externo and d.id_externo not in feitos]


__all__ = ["avisar_origem", "demandas_externas_juntadas_sem_apenso", "receber_demandas", "receber_uma",
           "registrar_demanda_externa"]
