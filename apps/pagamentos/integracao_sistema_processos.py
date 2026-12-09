"""Processo de pagamento e o sistema de processos: registro, achados posteriores e parecer do Conselho.

Plano de integração, seções 5.5 e 6:

* **registro** (efeito ``registrar_no_sistema_processos`` na contabilização): PDF consolidado com capa
  de metadados e manifesto (SHA-256 de cada documento). Procura antes de criar (pelo número GeCap):
  se a resposta de um envio anterior se perdeu, só grava a referência. Demanda que veio do sistema
  externo: o registro vai no **mesmo** processo dela. Demandas juntadas antes do registro são apensadas.
* **complemento**: glosa, valor a receber, contingência ou cancelamento depois do registro viram um
  documento juntado ao processo já registrado (nunca se reenvia o processo inteiro).
* **parecer**: minuta + dossiê da reunião; quando volta assinado, o GeCap aprova em lote e conclui.
"""

from __future__ import annotations

import hashlib
import io
import logging

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.files.base import ContentFile
from django.urls import reverse
from django.utils import timezone

from apps.pagamentos.domain_models import Processo, ReuniaoConselhoFiscal
from commons.integracoes.fila import enfileirar, tratador
from commons.integracoes.models import EnvioExterno, ReferenciaExterna
from commons.integracoes.sistema_processos import (
    DocumentoSaida,
    ErroIntegracao,
    ErroTemporario,
    ParecerConselho,
    RegistroProcesso,
    obter_backend,
)

logger = logging.getLogger(__name__)


def _sha256(conteudo: bytes) -> str:
    return hashlib.sha256(conteudo).hexdigest()


def _url_gecap(caminho: str) -> str:
    return f"{(getattr(settings, 'SISTEMA_PROCESSOS_URL_GECAP', '') or '').rstrip('/')}{caminho}"


def referencia_principal(processo, *, sistema: str | None = None):
    return ReferenciaExterna.do_objeto(processo, tipo=ReferenciaExterna.PRINCIPAL, sistema=sistema).first()


# ------------------------------------------------------------------------------------ PDF e manifesto
def manifesto(processo) -> list[dict]:
    """SHA-256 de cada documento do processo, na ordem (o que prova o conteúdo registrado)."""
    itens = []
    for doc in processo.documentos.select_related("tipo").order_by("ordem", "id"):
        if not (doc.arquivo and doc.arquivo.name and doc.arquivo.storage.exists(doc.arquivo.name)):
            continue
        with doc.arquivo.open("rb") as arquivo:
            conteudo = arquivo.read()
        itens.append({"ordem": doc.ordem, "tipo": str(doc.tipo or ""), "arquivo": doc.arquivo.name.rsplit("/", 1)[-1],
                      "sha256": _sha256(conteudo)})
    return itens


def _pdf_texto(titulo: str, linhas: list[str], tabela: list[list[str]] | None = None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    estilos = getSampleStyleSheet()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm,
                            bottomMargin=2 * cm, title=titulo, invariant=1)
    historia = [Paragraph(getattr(settings, "ORGAO_NOME_COMPLETO", "") or "GeCap", estilos["Title"]),
                Paragraph(titulo, estilos["Heading2"])]
    historia += [Paragraph(linha, estilos["BodyText"]) for linha in linhas]
    if tabela:
        historia.append(Spacer(1, 0.3 * cm))
        t = Table(tabela, repeatRows=1, colWidths=[1.2 * cm, 4 * cm, 4.5 * cm, 7.3 * cm])
        t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 6.5), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9ecef"))]))
        historia.append(t)
    doc.build(historia)
    return buffer.getvalue()


def capa_de_registro(processo, itens: list[dict]) -> bytes:
    credor = processo.credor
    linhas = [
        f"<b>Número GeCap:</b> {processo.numero_gecap} · <b>UUID:</b> {processo.uuid}",
        f"<b>Credor:</b> {getattr(credor, 'nome', '')} ({getattr(credor, 'cpf_cnpj', '')})",
        f"<b>Valor bruto:</b> {processo.valor_bruto} · <b>Valor líquido:</b> {processo.valor_liquido}",
        f"<b>Vencimento:</b> {processo.data_vencimento or '—'} · <b>Pagamento:</b> {processo.data_pagamento or '—'}",
        f"<b>Tipo:</b> {processo.tipo_pagamento or '—'} · <b>Situação no GeCap:</b> {processo.rotulo_estado}",
        f"<b>No GeCap:</b> {_url_gecap(reverse('pagamentos:process_detail', args=[processo.pk]))}",
        "Manifesto: SHA-256 de cada documento, na ordem em que aparecem neste PDF.",
    ]
    tabela = [["Ordem", "Tipo", "Arquivo", "SHA-256"]] + [
        [str(i["ordem"]), i["tipo"][:40], i["arquivo"][:45], i["sha256"]] for i in itens]
    return _pdf_texto(f"Registro do processo {processo.numero_gecap}", linhas, tabela)


def pdf_de_registro(processo) -> tuple[bytes, list[dict]]:
    """Capa (metadados + manifesto) seguida do consolidado dos documentos do processo."""
    from apps.pagamentos.services.processo_documentos import (
        gerar_pdf_consolidado_processo,
    )
    from commons.shared.pdf_tools import mesclar_pdfs_em_memoria

    itens = manifesto(processo)
    capa = capa_de_registro(processo, itens)
    consolidado = gerar_pdf_consolidado_processo(processo)
    if consolidado is None:
        return capa, itens
    corpo = consolidado.read() if hasattr(consolidado, "read") else consolidado
    juntos = mesclar_pdfs_em_memoria([capa, corpo])
    return (juntos.read() if hasattr(juntos, "read") else juntos), itens


# ------------------------------------------------------------------------------------ enfileirar
def registrar_processo(processo, *, usuario=None, cancelado: bool = False, justificativa: str = ""):
    """Efeito da contabilização (ou do cancelamento): enfileira o registro, ou o complemento se já registrado."""
    if referencia_principal(processo):
        if cancelado:
            return achado_posterior(processo, titulo="Cancelamento do processo",
                                    texto=justificativa or "Processo cancelado no GeCap.", usuario=usuario)
        return None
    if cancelado and not processo.demandas.filter(origem="sistema_processos").exists():
        return None  # nunca foi ao sistema externo: nada fica órfão lá
    return enfileirar(processo, EnvioExterno.REGISTRO, usuario=usuario,
                      payload={"cancelado": cancelado, "justificativa": justificativa})


def achado_posterior(processo, *, titulo: str, texto: str, usuario=None):
    """Glosa, valor a receber, contingência ou cancelamento depois do registro (seção 6.3)."""
    if not referencia_principal(processo):
        return None
    return enfileirar(processo, EnvioExterno.COMPLEMENTO, payload={"titulo": titulo, "texto": texto}, usuario=usuario,
                      deduplicar=False)


def enviar_parecer(reuniao: ReuniaoConselhoFiscal, *, usuario):
    """Presidência envia a minuta + dossiê para assinatura no sistema de processos."""
    from django.core.exceptions import ValidationError

    from apps.pagamentos.services import conselho_fiscal

    conselho_fiscal._exigir_ativa(reuniao)
    if not obter_backend().ativo:
        raise ValidationError("Nenhum sistema de processos configurado: registre o parecer assinado à mão.")
    bloqueios = [e for e in conselho_fiscal.pendencias_para_concluir(reuniao) if "aguardam a deliberação" not in e]
    if bloqueios:
        raise ValidationError(bloqueios)
    envio = enfileirar(reuniao, EnvioExterno.PARECER, usuario=usuario)
    return envio


# ------------------------------------------------------------------------------------ tratadores
@tratador(EnvioExterno.REGISTRO)
def _enviar_registro(envio, backend):
    from apps.demandas.integracao_sistema_processos import (
        demandas_externas_juntadas_sem_apenso,
    )

    processo = Processo.objects.select_related("credor", "tipo_pagamento").get(pk=envio.object_id)
    referencia = referencia_principal(processo, sistema=backend.nome)
    pdf, itens = pdf_de_registro(processo)
    hash_pdf = _sha256(pdf)
    if referencia is None:
        protocolo = backend.buscar_por_numero_gecap(processo.numero_gecap)  # a resposta anterior se perdeu?
        if protocolo is None:
            origem = processo.demandas.filter(origem="sistema_processos", juntada=False).exclude(id_externo="") \
                .order_by("pk").first()
            credor = processo.credor
            protocolo = backend.registrar_processo(RegistroProcesso(
                numero_gecap=processo.numero_gecap, uuid=str(processo.uuid),
                assunto=getattr(settings, "SISTEMA_PROCESSOS_ASSUNTO_REGISTRO", "PAGAMENTO"),
                pdf=DocumentoSaida(nome=f"{processo.numero_gecap.replace('/', '-')}.pdf", conteudo=pdf,
                                   sha256=hash_pdf),
                manifesto=tuple(itens), credor_nome=getattr(credor, "nome", ""),
                credor_documento=getattr(credor, "cpf_cnpj", "") or "",
                valor_bruto=processo.valor_bruto, valor_liquido=processo.valor_liquido,
                data_pagamento=processo.data_pagamento, data_vencimento=processo.data_vencimento,
                tipo_pagamento=str(processo.tipo_pagamento or ""),
                situacao="cancelado" if envio.payload.get("cancelado") else processo.estado,
                url_gecap=_url_gecap(reverse("pagamentos:process_detail", args=[processo.pk])),
                protocolo_origem=origem.id_externo if origem else "", chave_idempotencia=str(envio.uuid),
            ))
        else:
            hash_pdf = protocolo.hash_registrado or hash_pdf
        referencia = ReferenciaExterna.objects.create(
            content_type=ContentType.objects.get_for_model(processo), object_id=processo.pk, sistema=backend.nome,
            tipo=ReferenciaExterna.PRINCIPAL, identificador=protocolo.identificador, protocolo=protocolo.protocolo,
            url=protocolo.url, confirmada_em=timezone.now(), hash_registrado=protocolo.hash_registrado or hash_pdf,
        )
        Processo.objects.filter(pk=processo.pk).update(arquivo_final_hash=referencia.hash_registrado,
                                                       manifesto_documentos=itens)
    apensadas = []
    for demanda in demandas_externas_juntadas_sem_apenso(processo):
        backend.apensar(referencia.identificador, demanda.id_externo, referencia_gecap=processo.numero_gecap)
        ReferenciaExterna.objects.create(
            content_type=ContentType.objects.get_for_model(processo), object_id=processo.pk, sistema=backend.nome,
            tipo=ReferenciaExterna.APENSO, identificador=demanda.id_externo, protocolo=demanda.protocolo_externo,
            confirmada_em=timezone.now())
        apensadas.append(demanda.id_externo)
    logger.info("mutation=registrar_processo_externo processo_id=%s protocolo=%s", processo.pk, referencia.protocolo)
    return {"identificador": referencia.identificador, "protocolo": referencia.protocolo,
            "hash": referencia.hash_registrado, "apensadas": apensadas}


@tratador(EnvioExterno.COMPLEMENTO)
def _enviar_complemento(envio, backend):
    processo = Processo.objects.get(pk=envio.object_id)
    referencia = referencia_principal(processo, sistema=backend.nome)
    if referencia is None:
        raise ErroTemporario("O processo ainda não foi registrado no sistema de processos.")
    titulo = envio.payload.get("titulo", "Documento complementar")
    pdf = _pdf_texto(f"{titulo} — {processo.numero_gecap}",
                     [envio.payload.get("texto", ""), f"Registrado no GeCap em {timezone.localtime():%d/%m/%Y %H:%M}."])
    nome = f"{processo.numero_gecap.replace('/', '-')}_complemento_{envio.pk}.pdf"
    backend.anexar_documento(referencia.identificador, DocumentoSaida(nome=nome, conteudo=pdf, sha256=_sha256(pdf),
                                                                      descricao=titulo))
    return {"protocolo": referencia.protocolo, "documento": nome}


@tratador(EnvioExterno.PARECER)
def _enviar_parecer(envio, backend):
    from apps.pagamentos.services import dossie_conselho

    reuniao = ReuniaoConselhoFiscal.objects.get(pk=envio.object_id)
    existente = ReferenciaExterna.do_objeto(reuniao, tipo=ReferenciaExterna.PARECER, sistema=backend.nome).first()
    if existente:
        return {"protocolo": existente.protocolo}
    processos = []
    for p in reuniao.processos_em_pauta.order_by("pk"):
        ref = referencia_principal(p, sistema=backend.nome)
        processos.append({"numero_gecap": p.numero_gecap, "protocolo": ref.protocolo if ref else "",
                          "hash": p.arquivo_final_hash})
    periodo = f"{reuniao.periodo_inicio or ''} a {reuniao.periodo_fim or ''}"
    minuta = _pdf_texto(
        f"Minuta do parecer — {reuniao}",
        [f"Período: {periodo}.",
         (f"O Conselho Fiscal apreciou {len(processos)} processo(s) de pagamento listados no dossiê anexo, "
          "com as análises dos relatores. Assinam os conselheiros abaixo.")],
        [["#", "Número GeCap", "Protocolo", "SHA-256 do registrado"]]
        + [[str(i + 1), p["numero_gecap"] or "", p["protocolo"], p["hash"]] for i, p in enumerate(processos)],
    )
    dossie = dossie_conselho.gerar_pdf(reuniao)
    protocolo = backend.registrar_parecer(ParecerConselho(
        reuniao=f"REUNIAO-{reuniao.pk}", periodo=periodo,
        minuta=DocumentoSaida(nome=f"minuta_parecer_reuniao_{reuniao.numero}.pdf", conteudo=minuta,
                              sha256=_sha256(minuta)),
        dossie=DocumentoSaida(nome=f"dossie_reuniao_{reuniao.numero}.pdf", conteudo=dossie, sha256=_sha256(dossie)),
        processos=tuple(processos), chave_idempotencia=str(envio.uuid),
    ))
    ReferenciaExterna.objects.create(
        content_type=ContentType.objects.get_for_model(reuniao), object_id=reuniao.pk, sistema=backend.nome,
        tipo=ReferenciaExterna.PARECER, identificador=protocolo.identificador, protocolo=protocolo.protocolo,
        url=protocolo.url, confirmada_em=timezone.now())
    return {"protocolo": protocolo.protocolo}


def verificar_pareceres(*, backend=None) -> dict:
    """Consulta os pareceres enviados; o assinado aprova em lote e conclui a reunião (seção 6.2)."""
    from django.core.exceptions import ValidationError

    from apps.pagamentos.services import conselho_fiscal

    backend = backend or obter_backend()
    resultado = {"assinados": 0, "aguardando": 0, "erros": 0}
    if not backend.ativo:
        return resultado
    ct = ContentType.objects.get_for_model(ReuniaoConselhoFiscal)
    refs = ReferenciaExterna.objects.filter(content_type=ct, tipo=ReferenciaExterna.PARECER, sistema=backend.nome,
                                            ativa=True)
    for ref in refs:
        reuniao = ReuniaoConselhoFiscal.objects.filter(pk=ref.object_id, status__in=conselho_fiscal.REUNIAO_ATIVA) \
            .first()
        if reuniao is None:
            continue
        try:
            situacao = backend.consultar_parecer(ref.identificador)
        except ErroIntegracao as exc:
            logger.warning("Parecer %s: consulta falhou: %s", ref.protocolo, exc)
            resultado["erros"] += 1
            continue
        if not situacao.assinado:
            resultado["aguardando"] += 1
            continue
        envio = EnvioExterno.objects.filter(content_type=ct, object_id=reuniao.pk, evento=EnvioExterno.PARECER) \
            .order_by("-criado_em").first()
        usuario = envio.criado_por if envio else None
        try:
            conselho_fiscal.registrar_parecer(
                reuniao, numero=situacao.numero or ref.protocolo, usuario=usuario,
                arquivo=ContentFile(situacao.pdf_assinado or b"", name=f"parecer_assinado_reuniao_{reuniao.numero}.pdf"))
        except ValidationError as exc:
            logger.warning("Parecer assinado %s não aplicado: %s", ref.protocolo, exc.messages)
            resultado["erros"] += 1
            continue
        resultado["assinados"] += 1
    return resultado


__all__ = ["achado_posterior", "capa_de_registro", "enviar_parecer", "manifesto", "pdf_de_registro",
           "referencia_principal", "registrar_processo", "verificar_pareceres"]
