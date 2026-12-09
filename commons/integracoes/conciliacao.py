"""Conciliação GeCap × sistema de processos (plano, seção 5.5): zero divergências = os dois batem.

Categorias:
1. ``sem_registro``: processo que já passou do ponto de registro e não tem referência confirmada;
2. ``orfao_externo``: processo financeiro do sistema externo sem processo GeCap correspondente;
3. ``referencia_quebrada``: referência que aponta para algo que não existe mais do outro lado;
4. ``metadados_divergentes``: credor (CPF/CNPJ), valor líquido ou situação (cancelado) diferentes;
5. ``hash_divergente``: hash do PDF registrado diferente do gravado no GeCap;
6. ``devolucao_sem_resposta``: demanda devolvida sem reenvio há mais de N dias;
7. ``envio_com_erro``: envio com erro há mais de N dias.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from commons.integracoes.models import EnvioExterno, ReferenciaExterna
from commons.integracoes.sistema_processos import obter_backend

CATEGORIAS = {
    "sem_registro": ("Processo sem registro confirmado", "Reenviar o registro na tela Integrações."),
    "orfao_externo": ("Processo do sistema externo sem correspondente no GeCap",
                      "Ligar ao processo GeCap por contingência ou marcar como fora do escopo."),
    "referencia_quebrada": ("Referência que não existe mais do outro lado", "Conferir e corrigir por contingência."),
    "metadados_divergentes": ("Dados diferentes entre os dois sistemas", "Enviar documento complementar ou corrigir."),
    "hash_divergente": ("PDF registrado diferente do gravado no GeCap", "Conferir o documento registrado."),
    "devolucao_sem_resposta": ("Demanda devolvida sem resposta", "Cobrar o remetente ou descartar a demanda."),
    "envio_com_erro": ("Envio com erro", "Ver o erro e reenviar na tela Integrações."),
}


@dataclass(frozen=True)
class Divergencia:
    categoria: str
    referencia: str  # o que é (processo GeCap, protocolo externo...)
    descricao: str
    url: str = ""

    @property
    def titulo(self) -> str:
        return CATEGORIAS[self.categoria][0]

    @property
    def acao(self) -> str:
        return CATEGORIAS[self.categoria][1]


def _dias() -> int:
    return int(getattr(settings, "SISTEMA_PROCESSOS_ALERTA_DIAS", 7) or 7)


def _decimal(valor) -> Decimal | None:
    try:
        return Decimal(str(valor))
    except (InvalidOperation, TypeError):
        return None


def estados_apos_registro() -> set[str]:
    """Estados em que o processo já devia estar registrado (destinos de contabilizar em diante)."""
    from apps.pagamentos import fluxo

    estados = set()
    for acao in ("contabilizar", "aprovar_conselho", "arquivar"):
        estados.update(fluxo.destinos(acao))
    return estados


def conciliar(*, backend=None) -> list[Divergencia]:
    from django.urls import reverse

    from apps.demandas.models import Demanda
    from apps.pagamentos.domain_models import Processo

    backend = backend or obter_backend()
    if not backend.ativo:
        return []
    itens: list[Divergencia] = []
    agora = timezone.now()
    ct_processo = ContentType.objects.get_for_model(Processo)
    refs = {r.object_id: r for r in ReferenciaExterna.objects.filter(
        content_type=ct_processo, sistema=backend.nome, tipo=ReferenciaExterna.PRINCIPAL, ativa=True)}

    # 1. processos que já deviam estar registrados
    for p in Processo.objects.filter(estado__in=estados_apos_registro()).order_by("pk"):
        ref = refs.get(p.pk)
        if ref is None or ref.confirmada_em is None:
            itens.append(Divergencia("sem_registro", p.numero_gecap or f"#{p.pk}",
                                     f"Processo em \"{p.rotulo_estado}\" sem registro confirmado.",
                                     reverse("pagamentos:process_detail", args=[p.pk])))

    # 2. órfãos do lado de lá
    conhecidos = set(ReferenciaExterna.objects.filter(sistema=backend.nome).values_list("identificador", flat=True))
    conhecidos |= set(Demanda.objects.filter(origem=Demanda.ORIGEM_SISTEMA_PROCESSOS).exclude(id_externo="")
                      .values_list("id_externo", flat=True))
    externos = backend.listar_processos_financeiros()
    for ext in externos:
        if ext.identificador not in conhecidos:
            itens.append(Divergencia("orfao_externo", ext.protocolo,
                                     f"Registro externo {ext.protocolo} ({ext.situacao}) sem processo no GeCap."))

    # 3 a 5. referências ativas, conferidas uma a uma
    processos = Processo.objects.in_bulk(list(refs))
    for object_id, ref in refs.items():
        p = processos.get(object_id)
        ext = backend.consultar_processo(ref.identificador)
        if p is None or ext is None:
            lado = "GeCap" if p is None else "sistema externo"
            itens.append(Divergencia("referencia_quebrada", ref.protocolo,
                                     f"A referência {ref.protocolo} aponta para algo que não existe no {lado}."))
            continue
        url = reverse("pagamentos:process_detail", args=[p.pk])
        meta = ext.metadados or {}
        problemas = []
        if ext.numero_gecap and ext.numero_gecap != p.numero_gecap:
            problemas.append(f"número GeCap {ext.numero_gecap} ≠ {p.numero_gecap}")
        documento = getattr(p.credor, "cpf_cnpj", "") or ""
        if meta.get("credor_documento") and meta["credor_documento"] != documento:
            problemas.append(f"credor {meta['credor_documento']} ≠ {documento}")
        valor = _decimal(meta.get("valor_liquido"))
        if valor is not None and p.valor_liquido is not None and valor != p.valor_liquido:
            problemas.append(f"valor líquido {valor} ≠ {p.valor_liquido}")
        cancelado_gecap = p.estado == "cancelado_anulado"
        cancelado_ext = ext.situacao == "cancelado"
        if cancelado_gecap != cancelado_ext:
            problemas.append("cancelado só no " + ("GeCap" if cancelado_gecap else "sistema externo"))
        if problemas:
            itens.append(Divergencia("metadados_divergentes", p.numero_gecap, "; ".join(problemas) + ".", url))
        hash_gecap = p.arquivo_final_hash or ref.hash_registrado
        if ext.hash_documento and hash_gecap and ext.hash_documento != hash_gecap:
            itens.append(Divergencia("hash_divergente", p.numero_gecap,
                                     f"SHA-256 registrado {ext.hash_documento[:12]}… ≠ GeCap {hash_gecap[:12]}….", url))

    # 6. devoluções sem resposta
    from commons.workflow.models import TransicaoRegistro

    limite = agora - timedelta(days=_dias())
    ct_demanda = ContentType.objects.get_for_model(Demanda)
    for d in Demanda.objects.filter(origem=Demanda.ORIGEM_SISTEMA_PROCESSOS, estado="devolvida"):
        ultima = TransicaoRegistro.objects.filter(content_type=ct_demanda, object_id=d.pk, transicao="devolver") \
            .order_by("-criado_em").first()
        if ultima and ultima.criado_em < limite:
            itens.append(Divergencia("devolucao_sem_resposta", d.protocolo_externo or f"Demanda #{d.pk}",
                                     f"Devolvida em {timezone.localtime(ultima.criado_em):%d/%m/%Y} e sem reenvio.",
                                     reverse("demandas:detalhe", args=[d.pk])))

    # 7. envios com erro antigos
    for envio in EnvioExterno.objects.filter(situacao=EnvioExterno.ERRO, criado_em__lt=limite, sistema=backend.nome):
        itens.append(Divergencia("envio_com_erro", f"{envio.get_evento_display()} #{envio.object_id}",
                                 f"{envio.tentativas} tentativa(s). Último erro: {envio.ultimo_erro[:200]}"))
    return itens


def planilha(itens: list[Divergencia]) -> bytes:
    import io

    from openpyxl import Workbook

    from commons.shared.planilha import linha_segura

    wb = Workbook()
    ws = wb.active
    ws.title = "Conciliação"
    ws.append(["Categoria", "Referência", "Descrição", "Ação sugerida"])
    for item in itens:
        ws.append(linha_segura([item.titulo, item.referencia, item.descricao, item.acao]))
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


__all__ = ["CATEGORIAS", "Divergencia", "conciliar", "estados_apos_registro", "planilha"]
