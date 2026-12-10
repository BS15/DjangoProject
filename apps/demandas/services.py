"""Serviços canônicos da caixa de entrada de demandas.

Toda criação e mudança passa por aqui (telas e, depois, a integração com o sistema de processos). As
mudanças de estado são transições do motor (``workflows/demanda_entrada.yaml``), chamadas pela ação.

Avisos da triagem nunca bloqueiam: o operador confirma "Estou ciente" e os avisos ficam gravados na
trilha da transição (``dados.avisos``), para auditoria e para o painel de risco do Conselho Fiscal.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from apps.demandas import fluxo
from apps.demandas.models import Demanda, DocumentoDemanda
from commons.workflow.avisos import registrar_avisos
from commons.workflow.excecoes import TransicaoBloqueada

logger = logging.getLogger(__name__)

TIPO_DOCUMENTO_PADRAO = "DOCUMENTO RECEBIDO"
CAMPOS_EDITAVEIS = (
    "origem", "protocolo_externo", "remetente_nome", "remetente_contato", "assunto", "descricao", "recebida_em",
    "credor", "tipo_pagamento", "subtipo_pagamento", "numero_documento", "valor_informado", "vencimento_informado",
)


def _transicionar(obj, acao, usuario, *, trilha: dict | None = None, **kwargs):
    """Executa a transição pela ação; ``trilha`` complementa os dados gravados no registro dela.

    O motor só aceita em ``dados`` os campos de formulário declarados no YAML; o que é contexto do
    serviço (processo criado, documentos copiados, avisos reconhecidos) entra no registro logo depois,
    na mesma transação.
    """
    from commons.workflow.models import TransicaoRegistro

    try:
        resultado = obj.transicionar(acao, usuario, **kwargs)
    except TransicaoBloqueada as exc:
        raise ValidationError(exc.erros) from exc
    if trilha:
        registro = TransicaoRegistro.do_objeto(obj).order_by("-criado_em", "-id").first()
        registro.dados = {**(registro.dados or {}), **trilha}
        registro.save(update_fields=["dados"])
    return resultado


def _exigir_etiqueta(demanda, etiqueta, mensagem):
    if not fluxo.tem_etiqueta(demanda, etiqueta):
        raise ValidationError(mensagem)


def _validar_subtipo(demanda):
    if demanda.subtipo_pagamento_id and demanda.tipo_pagamento_id \
            and demanda.subtipo_pagamento.tipo_pagamento_id != demanda.tipo_pagamento_id:
        raise ValidationError({"subtipo_pagamento": "O subtipo não pertence ao tipo de pagamento informado."})


# ------------------------------------------------------------------------------------------ registro
def _anexar(demanda, arquivos, rodada):
    from commons.shared.document_services import obter_proxima_ordem_documento

    ordem = obter_proxima_ordem_documento(demanda.documentos)
    criados = []
    for arquivo in arquivos or ():
        criados.append(DocumentoDemanda.objects.create(
            demanda=demanda, arquivo=arquivo, ordem=ordem, rodada=rodada,
            nome_original=(getattr(arquivo, "name", "") or "")[:255],
        ))
        ordem += 1
    return criados


def registrar_demanda(*, dados: dict, arquivos, usuario) -> Demanda:
    """Registra uma demanda que chegou ao setor (estado inicial: RECEBIDA) com os arquivos recebidos."""
    if not arquivos:
        raise ValidationError("Anexe ao menos um documento recebido.")
    demanda = Demanda(criado_por=usuario if getattr(usuario, "pk", None) else None,
                      **{c: dados.get(c) for c in CAMPOS_EDITAVEIS if c in dados})
    demanda.id_externo = dados.get("id_externo") or ""
    if not demanda.recebida_em:
        demanda.recebida_em = timezone.localdate()
    _validar_subtipo(demanda)
    demanda.full_clean(exclude=["estado", "workflow_versao"])
    with transaction.atomic():
        demanda.iniciar_fluxo(usuario)
        _anexar(demanda, arquivos, rodada=0)
    logger.info("mutation=registrar_demanda id=%s origem=%s user_id=%s", demanda.pk, demanda.origem,
                getattr(usuario, "pk", None))
    return demanda


def atualizar_demanda(demanda: Demanda, dados: dict, usuario) -> Demanda:
    """Corrige os dados da demanda enquanto ela está na caixa (etiqueta ``editavel``)."""
    _exigir_etiqueta(demanda, fluxo.EDITAVEL, "Esta demanda não pode mais ser alterada.")
    for campo in CAMPOS_EDITAVEIS:
        if campo in dados:
            setattr(demanda, campo, dados[campo])
    _validar_subtipo(demanda)
    demanda.full_clean(exclude=["estado", "workflow_versao"])
    demanda.save()
    return demanda


def organizar_documentos(demanda: Demanda, itens: list[dict], usuario) -> None:
    """Define a ordem, o tipo no processo e se cada documento será copiado.

    ``itens``: ``[{"documento": DocumentoDemanda, "ordem": int, "tipo": TiposDocumento|None, "incluir": bool}]``.
    """
    _exigir_etiqueta(demanda, fluxo.EDITAVEL, "Esta demanda não pode mais ser alterada.")
    with transaction.atomic():
        for item in itens:
            doc = item["documento"]
            if doc.demanda_id != demanda.pk:
                raise ValidationError("Documento de outra demanda.")
            doc.ordem = item.get("ordem") or doc.ordem
            doc.tipo = item.get("tipo")
            doc.incluir = bool(item.get("incluir"))
            doc.save(update_fields=["ordem", "tipo", "incluir"])
        from commons.shared.document_services import reordenar_documentos

        reordenar_documentos(demanda.documentos)


def assumir(demanda: Demanda, usuario) -> Demanda:
    with transaction.atomic():
        demanda.responsavel = usuario
        demanda.save(update_fields=["responsavel"])
        _transicionar(demanda, fluxo.ACAO_ASSUMIR, usuario)
    return demanda


# -------------------------------------------------------------------------------------------- avisos
def avisos(demanda: Demanda, processo=None) -> list[dict]:
    """Avisos da triagem (nunca bloqueiam). ``processo``: o processo a que a demanda será juntada, se houver."""
    from apps.retencoes.models import DocumentoFiscal

    lista = []
    hashes = [h for h in demanda.documentos.filter(incluir=True).values_list("hash_sha256", flat=True) if h]
    if hashes:
        repetidos = (DocumentoDemanda.objects.filter(hash_sha256__in=hashes).exclude(demanda=demanda)
                     .exclude(demanda__estado__in=_estados_descartados())
                     .values_list("demanda_id", flat=True).distinct())
        repetidos = sorted(set(repetidos))
        if repetidos:
            lista.append({
                "codigo": "arquivo_duplicado",
                "mensagem": "Arquivo idêntico já recebido em outra demanda: "
                            + ", ".join(f"#{pk}" for pk in repetidos) + ". Pode ser reenvio ou cobrança em dobro.",
            })
    numero = (demanda.numero_documento or "").strip()
    if numero and demanda.credor_id:
        notas = (DocumentoFiscal.objects.filter(numero_nota_fiscal__iexact=numero, nome_emitente_id=demanda.credor_id)
                 .exclude(processo__estado="cancelado_anulado"))
        if processo is not None:
            notas = notas.exclude(processo=processo)
        processos = sorted(set(notas.values_list("processo_id", flat=True)))
        if processos:
            lista.append({
                "codigo": "nota_ja_lancada",
                "mensagem": f"A nota nº {numero} deste credor já está no(s) processo(s) "
                            + ", ".join(f"#{pk}" for pk in processos) + ".",
            })
        outras = (Demanda.objects.filter(numero_documento__iexact=numero, credor_id=demanda.credor_id)
                  .exclude(pk=demanda.pk).exclude(estado__in=_estados_descartados()))
        if outras.exists():
            lista.append({
                "codigo": "nota_em_outra_demanda",
                "mensagem": f"A nota nº {numero} deste credor também está na(s) demanda(s) "
                            + ", ".join(f"#{pk}" for pk in outras.values_list("pk", flat=True)) + ".",
            })
    if demanda.vencimento_informado:
        hoje = timezone.localdate()
        dias = int(getattr(settings, "DEMANDAS_ALERTA_VENCIMENTO_DIAS", 5) or 0)
        if demanda.vencimento_informado < hoje:
            lista.append({
                "codigo": "vencida",
                "mensagem": f"Vencimento em {demanda.vencimento_informado:%d/%m/%Y} já passou: pagamento em atraso "
                            "é vedado. Peça novo documento de cobrança ao credor ou devolva a demanda.",
            })
        elif demanda.vencimento_informado <= hoje + timedelta(days=dias):
            lista.append({
                "codigo": "vencimento_proximo",
                "mensagem": f"Vence em {demanda.vencimento_informado:%d/%m/%Y}: priorize a tramitação.",
            })
    if not demanda.credor_id:
        lista.append({"codigo": "sem_credor", "mensagem": "Credor não identificado na demanda (confira o cadastro)."})
    return lista


def _estados_descartados():
    from commons.workflow.carregador import repositorio

    defn = repositorio().obter(fluxo.DEMANDA_ENTRADA)
    return [t.destino for t in defn.transicoes_por_acao(fluxo.ACAO_DESCARTAR)]


def _exigir_ciencia(lista, ciente):
    if lista and not ciente:
        raise ValidationError("Há avisos nesta demanda: confirme que está ciente para continuar.")


# ------------------------------------------------------------------------------------------- aceite
def dados_capa_processo(demanda: Demanda) -> dict:
    """Valores iniciais da capa do processo criados a partir da demanda."""
    inicial = {}
    for campo in ("credor", "tipo_pagamento", "subtipo_pagamento"):
        valor = getattr(demanda, f"{campo}_id")
        if valor:
            inicial[campo] = valor
    if demanda.vencimento_informado:
        inicial["data_vencimento"] = demanda.vencimento_informado
    detalhamento = demanda.assunto if not demanda.numero_documento else f"{demanda.assunto} (nº {demanda.numero_documento})"
    inicial["detalhamento"] = detalhamento[:200]
    return inicial


def demanda_aceitavel(demanda: Demanda, usuario) -> None:
    """Confere, antes de criar o processo, que a demanda pode ser aceita por este usuário."""
    if demanda.processo_id or not fluxo.usuario_pode(usuario, demanda, fluxo.ACAO_ACEITAR):
        raise ValidationError(f"A demanda #{demanda.pk} não pode ser aceita na situação atual ({demanda.rotulo_estado}).")


def _copiar_documentos(demanda: Demanda, processo, usuario) -> list:
    from apps.pagamentos.domain_models import DocumentoProcesso
    from commons.shared.document_services import (
        obter_ou_criar_tipo_documento,
        obter_proxima_ordem_documento,
    )

    ordem = obter_proxima_ordem_documento(processo.documentos)
    tipo_padrao = None
    copiados = []
    for doc in demanda.documentos.filter(incluir=True, documento_processo__isnull=True).order_by("ordem", "id"):
        tipo = doc.tipo
        if tipo is None:
            tipo_padrao = tipo_padrao or obter_ou_criar_tipo_documento(TIPO_DOCUMENTO_PADRAO)
            tipo = tipo_padrao
        with doc.arquivo.open("rb") as origem:
            conteudo = origem.read()
        nome = doc.nome_original or doc.arquivo.name.rsplit("/", 1)[-1]
        copia = DocumentoProcesso.objects.create(
            processo=processo, tipo=tipo, ordem=ordem, arquivo=ContentFile(conteudo, name=nome),
        )
        doc.documento_processo = copia
        doc.save(update_fields=["documento_processo"])
        copiados.append(copia)
        ordem += 1
    return copiados


def _aceitar(demanda, processo, usuario, *, juntada, ciente):
    lista = avisos(demanda, processo=processo if juntada else None)
    _exigir_ciencia(lista, ciente)
    with transaction.atomic():
        demanda = Demanda.objects.select_for_update().get(pk=demanda.pk)
        demanda_aceitavel(demanda, usuario)
        demanda.processo = processo
        demanda.juntada = juntada
        if demanda.responsavel_id is None:
            demanda.responsavel = usuario
        demanda.save(update_fields=["processo", "juntada", "responsavel"])
        copiados = _copiar_documentos(demanda, processo, usuario)
        # O processo herda os avisos reconhecidos na triagem (painel de risco do Conselho Fiscal).
        registrar_avisos(processo, lista, usuario, contexto=f"demanda #{demanda.pk}")
        _transicionar(demanda, fluxo.ACAO_ACEITAR, usuario, trilha={
            "processo": processo.pk, "juntada": juntada, "documentos_copiados": [d.pk for d in copiados],
            "avisos": lista, "ciente": bool(lista),
        })
    logger.info("mutation=aceitar_demanda id=%s processo_id=%s juntada=%s user_id=%s", demanda.pk, processo.pk,
                juntada, getattr(usuario, "pk", None))
    return demanda


def aceitar_criando_processo(demanda: Demanda, processo, usuario, *, ciente: bool = False) -> Demanda:
    """Liga a demanda ao processo recém-criado a partir dela, copia os documentos e a encerra como aceita.

    Chamado pela criação do processo, na mesma transação: se o aceite falhar, o processo não é criado.
    """
    return _aceitar(demanda, processo, usuario, juntada=False, ciente=ciente)


def juntar_a_processo(demanda: Demanda, processo, usuario, *, ciente: bool = False) -> Demanda:
    """Junta os documentos da demanda a um processo que já existe (ex.: nota substituta, boleto corrigido)."""
    if fluxo.estado_final(processo) or processo.bloqueio == "total":
        raise ValidationError(
            f"O processo #{processo.pk} está em \"{processo.rotulo_estado}\" e não aceita novos documentos. "
            "Use uma contingência ou crie um processo novo."
        )
    return _aceitar(demanda, processo, usuario, juntada=True, ciente=ciente)


# ------------------------------------------------------------------------------ devolução e descarte
def devolver(demanda: Demanda, *, justificativa: str, usuario) -> Demanda:
    """Devolve ao remetente o que precisa ser corrigido. A justificativa é o que ele vai ler."""
    justificativa = (justificativa or "").strip()
    if not justificativa:
        raise ValidationError("Informe o que o remetente precisa corrigir.")
    _transicionar(demanda, fluxo.ACAO_DEVOLVER, usuario, justificativa=justificativa,
                  trilha={"remetente": demanda.remetente_nome, "contato": demanda.remetente_contato})
    return demanda


def registrar_reenvio(demanda: Demanda, *, arquivos, observacao: str, usuario) -> Demanda:
    """A correção chegou: os novos documentos entram na mesma demanda, que volta para a caixa."""
    if not arquivos:
        raise ValidationError("Anexe os documentos corrigidos recebidos.")
    with transaction.atomic():
        demanda.reenvios += 1
        demanda.save(update_fields=["reenvios"])
        novos = _anexar(demanda, arquivos, rodada=demanda.reenvios)
        _transicionar(demanda, fluxo.ACAO_REGISTRAR_REENVIO, usuario, justificativa=(observacao or "").strip(),
                      trilha={"rodada": demanda.reenvios, "documentos": [d.pk for d in novos]})
    return demanda


def descartar(demanda: Demanda, *, justificativa: str, usuario) -> Demanda:
    justificativa = (justificativa or "").strip()
    if not justificativa:
        raise ValidationError("Informe por que a demanda está sendo descartada.")
    _transicionar(demanda, fluxo.ACAO_DESCARTAR, usuario, justificativa=justificativa)
    return demanda
