"""Serviços de recolhimento de impostos retidos.

Regra de negócio (plano_correcao_retencoes.md, D3/D4/D8): cada **código de imposto em cada
competência** tem exatamente um recolhimento (relação + guia + comprovante), pago por um único
processo de IMPOSTOS. O recolhimento é ``DocumentoPagamentoImposto``.

Ciclo da retenção (D5) no motor de workflow (``workflows/retencao_imposto.yaml``): a retenção nasce
no estado inicial, vai para o processo de recolhimento pela ação ``agrupar`` e é dada como recolhida
pela ação ``registrar_recolhimento`` quando o recolhimento recebe guia e comprovante.
"""

from collections import OrderedDict
from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING

from django.apps import apps
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import F, Max, Sum

from apps.cadastros.models import Credor
from apps.pagamentos.domain_models import (
    DocumentoProcesso,
    FormasDePagamento,
    Processo,
    SubtiposDePagamento,
    TiposDeDocumento,
    TiposDePagamento,
)
from apps.retencoes.fluxo import ACAO_AGRUPAR, ACAO_REGISTRAR_RECOLHIMENTO
from apps.retencoes.services.impostos_relatorios import (
    gerar_relatorio_retencoes_agrupamento_pdf,
)
from commons.shared.file_validators import validar_arquivo_seguro

if TYPE_CHECKING:
    from apps.retencoes.models import DocumentoPagamentoImposto, RetencaoImposto

DOC_GUIA = "GUIA DE RECOLHIMENTO DE IMPOSTOS"
DOC_COMPROVANTE = "COMPROVANTE DE RECOLHIMENTO DE IMPOSTOS"
DOC_RELATORIO_AGRUPAMENTO = "RELATÓRIO DE RETENÇÕES AGRUPADAS"

CREDOR_ORGAO_ARRECADADOR = "Órgão Arrecadador (A Definir)"
FORMA_PAGAMENTO_GUIA = "GERENCIADOR/BOLETO BANCÁRIO"

# D8: retenção tardia só entra no processo do par enquanto ele não foi enviado para autorização:
# estados com a etiqueta ``aceita_retencao_tardia`` em workflows/processo_pagamento.yaml.
def _aceita_retencao_tardia(processo) -> bool:
    from apps.pagamentos import fluxo

    return processo.estado in fluxo.estados_com_etiqueta(fluxo.ACEITA_RETENCAO_TARDIA)


def _estado_entrada_pagamento():
    """Estado de entrada etiquetado ``entrada_pagamento`` (sem ele, o processo nasce no inicial)."""
    from apps.pagamentos import fluxo

    return fluxo.estado_de_entrada()


def _get_tipo_documento_impostos(nome_tipo: str) -> TiposDeDocumento:
    """Obtém ou cria o tipo de documento de imposto pelo nome, vinculado ao tipo de pagamento 'IMPOSTOS'."""
    tipo_pagamento_impostos, _ = TiposDePagamento.objects.get_or_create(
        tipo_pagamento__iexact="IMPOSTOS",
        defaults={"tipo_pagamento": "IMPOSTOS"},
    )
    tipo_documento, _ = TiposDeDocumento.objects.get_or_create(
        tipo_documento__iexact=nome_tipo,
        tipo_pagamento=tipo_pagamento_impostos,
        defaults={"tipo_documento": nome_tipo},
    )
    return tipo_documento


def _executar_acao_nas_retencoes(retencoes, acao: str, usuario):
    """Executa ``acao`` pelo motor em cada retenção de onde ela parte (as demais ficam como estão).

    Uma etapa a mais no YAML (ex.: conferência da guia) não quebra o serviço: a ação só roda nas
    retenções cujo estado a tem como saída. Bloqueio de papel ou guarda levanta
    ``TransicaoBloqueada`` (um ``ValidationError``) e desfaz a transação do chamador.
    """
    from apps.retencoes import fluxo

    for retencao in retencoes:
        if fluxo.acao_disponivel(retencao, acao):
            retencao.transicionar(acao, usuario)


def _competencia_label(competencia) -> str:
    return competencia.strftime("%m/%Y") if competencia else "sem competência"


# ---------------------------------------------------------------------------
# Agrupamento (Etapa 6.2)
# ---------------------------------------------------------------------------
@dataclass
class BlocoRecolhimento:
    """Retenções de um mesmo par (código de imposto, competência)."""

    codigo: object
    competencia: object
    retencoes: list = field(default_factory=list)

    @property
    def chave(self):
        return (self.codigo.pk, self.competencia)

    @property
    def rotulo(self) -> str:
        return f"{self.codigo.codigo} – {_competencia_label(self.competencia)}"

    @property
    def qtd(self) -> int:
        return len(self.retencoes)

    @property
    def total_valor(self) -> Decimal:
        return sum((r.valor or Decimal(0)) for r in self.retencoes)

    @property
    def total_base(self) -> Decimal:
        return sum((r.rendimento_tributavel or Decimal(0)) for r in self.retencoes)


def separar_em_blocos_de_recolhimento(retencoes):
    """Separa retenções em blocos por (código, competência).

    Retorna ``(blocos, sem_competencia)``: retenções sem código ou competência não podem ser
    recolhidas e são devolvidas à parte.
    """
    blocos: OrderedDict[tuple, BlocoRecolhimento] = OrderedDict()
    sem_competencia = []
    for retencao in sorted(retencoes, key=lambda r: (getattr(r.codigo, "codigo", "") or "", r.competencia or "", r.pk)):
        if not retencao.codigo_id or not retencao.competencia:
            sem_competencia.append(retencao)
            continue
        chave = (retencao.codigo_id, retencao.competencia)
        if chave not in blocos:
            blocos[chave] = BlocoRecolhimento(codigo=retencao.codigo, competencia=retencao.competencia)
        blocos[chave].retencoes.append(retencao)
    return list(blocos.values()), sem_competencia


@dataclass
class ResultadoAgrupamento:
    processos_criados: list = field(default_factory=list)
    processos_atualizados: list = field(default_factory=list)
    recusas: list = field(default_factory=list)

    @property
    def processos(self):
        return self.processos_criados + self.processos_atualizados


def _gerar_relacao_pdf(processo, retencoes) -> ContentFile:
    pdf_bytes = gerar_relatorio_retencoes_agrupamento_pdf(retencoes, processo.id)
    return ContentFile(pdf_bytes, name=f"relatorio_retencoes_agrupadas_proc_{processo.id}.pdf")


def anexar_relatorio_agrupamento_retencoes_no_processo(processo: "Processo", retencoes: list["RetencaoImposto"]):
    """Anexa a relação PDF das retenções na ordem 1 do processo informado."""
    if not retencoes:
        return None
    processo.documentos.all().update(ordem=F("ordem") + 1)
    return DocumentoProcesso.objects.create(
        processo=processo,
        arquivo=_gerar_relacao_pdf(processo, retencoes),
        tipo=_get_tipo_documento_impostos(DOC_RELATORIO_AGRUPAMENTO),
        ordem=1,
    )


# Subtipo de IMPOSTOS padrão por série da EFD-Reinf, para códigos sem subtipo configurado.
SUBTIPO_RECOLHIMENTO_POR_SERIE_REINF = {
    "S2000": "INSS DE TERCEIROS",
    "S4000": "TRIBUTOS FEDERAIS",
}


def subtipo_recolhimento_do_codigo(codigo, tipo_pagamento_impostos):
    """Subtipo de IMPOSTOS do processo de recolhimento de um código.

    Usa o subtipo configurado no código; sem ele, segue a série da EFD-Reinf (S2000 → INSS DE
    TERCEIROS, S4000 → TRIBUTOS FEDERAIS), se o subtipo existir. Os demais ficam sem subtipo.
    """
    if codigo.subtipo_pagamento_id:
        return codigo.subtipo_pagamento
    nome = SUBTIPO_RECOLHIMENTO_POR_SERIE_REINF.get(codigo.serie_reinf)
    if not nome:
        return None
    return SubtiposDePagamento.objects.filter(
        tipo_pagamento=tipo_pagamento_impostos, subtipo_pagamento__iexact=nome, ativo=True
    ).first()


def _criar_processo_recolhimento(bloco: BlocoRecolhimento):
    credor_orgao, _ = Credor.objects.get_or_create(
        nome=CREDOR_ORGAO_ARRECADADOR,
        defaults={"nome": CREDOR_ORGAO_ARRECADADOR},
    )
    tipo_pagamento_impostos, _ = TiposDePagamento.objects.get_or_create(tipo_pagamento="IMPOSTOS")
    # Guias de recolhimento (DARF/GPS) são pagas por código de barras no gerenciador bancário.
    forma_pagamento_guia, _ = FormasDePagamento.objects.get_or_create(
        forma_pagamento__iexact=FORMA_PAGAMENTO_GUIA,
        defaults={"forma_pagamento": FORMA_PAGAMENTO_GUIA},
    )
    return Processo.objects.create(
        credor=credor_orgao,
        valor_bruto=bloco.total_valor,
        valor_liquido=bloco.total_valor,
        detalhamento=f"Recolhimento de impostos retidos – código {bloco.rotulo}",
        observacao="Gerado automaticamente.",
        estado=_estado_entrada_pagamento(),
        tipo_pagamento=tipo_pagamento_impostos,
        subtipo_pagamento=subtipo_recolhimento_do_codigo(bloco.codigo, tipo_pagamento_impostos),
        forma_pagamento=forma_pagamento_guia,
    )


def _vincular_retencoes(retencoes, processo, usuario):
    RetencaoImposto = apps.get_model("retencoes", "RetencaoImposto")
    RetencaoImposto.objects.filter(pk__in=[r.pk for r in retencoes]).update(processo_pagamento=processo)
    for retencao in retencoes:
        retencao.processo_pagamento = processo
    _executar_acao_nas_retencoes(retencoes, ACAO_AGRUPAR, usuario)


def _incluir_retencoes_tardias(recolhimento, bloco: BlocoRecolhimento, usuario):
    """D8: inclui retenções no processo do par ainda não enviado e regenera relação e valores."""
    processo = recolhimento.processo_recolhimento
    _vincular_retencoes(bloco.retencoes, processo, usuario)

    total = processo.impostos_recolhidos.aggregate(total=Sum("valor"))["total"] or Decimal(0)
    processo.valor_bruto = total
    processo.valor_liquido = total
    processo.save(update_fields=["valor_bruto", "valor_liquido"])

    todas = list(processo.impostos_recolhidos.select_related("codigo", "nota_fiscal").order_by("id"))
    if recolhimento.relatorio_id:
        relatorio = recolhimento.relatorio
        relatorio.arquivo = _gerar_relacao_pdf(processo, todas)
        relatorio.save(update_fields=["arquivo"])
    else:
        recolhimento.relatorio = anexar_relatorio_agrupamento_retencoes_no_processo(processo, todas)
        recolhimento.save(update_fields=["relatorio", "updated_at"])


def agrupar_retencoes_em_recolhimentos(retencoes, usuario) -> ResultadoAgrupamento:
    """Agrupa retenções (já travadas e ainda não agrupadas) em um processo por (código, competência).

    ``usuario`` executa a ação ``agrupar`` de cada retenção pelo motor (papel conferido lá).

    - Par sem recolhimento: cria processo de IMPOSTOS, relação (ordem 1) e recolhimento.
    - Par com recolhimento cujo processo ainda não foi enviado para autorização e sem guia
      anexada: inclui as retenções nele (D8).
    - Demais casos, retenções sem competência, de processo encerrado sem pagamento (cancelado) e
      blocos de valor zero: recusados com mensagem.

    Deve ser chamada dentro de ``transaction.atomic()``.
    """
    DocumentoPagamentoImposto = apps.get_model("retencoes", "DocumentoPagamentoImposto")
    resultado = ResultadoAgrupamento()

    # Retenção de processo encerrado sem pagamento (ex.: cancelado) não tem imposto a recolher: fica fora,
    # com aviso, e o resto do lote segue (a guarda do workflow também a recusa).
    from apps.pagamentos import fluxo as fluxo_pagamento

    encerrados = set(fluxo_pagamento.estados_encerrados_sem_pagamento())
    de_processo_encerrado = [r for r in retencoes
                             if r.nota_fiscal_id and r.nota_fiscal.processo.estado in encerrados]
    if de_processo_encerrado:
        processos = sorted({r.nota_fiscal.processo_id for r in de_processo_encerrado})
        resultado.recusas.append(
            f"{len(de_processo_encerrado)} retenção(ões) de processo encerrado sem pagamento "
            f"({', '.join(f'#{p}' for p in processos)}) não podem ser recolhidas: o pagamento não aconteceu."
        )
        retencoes = [r for r in retencoes if r not in de_processo_encerrado]

    blocos, sem_competencia = separar_em_blocos_de_recolhimento(retencoes)
    if sem_competencia:
        resultado.recusas.append(
            f"{len(sem_competencia)} retenção(ões) sem código de imposto ou competência definida "
            "não podem ser agrupadas."
        )

    for bloco in blocos:
        if bloco.total_valor <= 0:
            resultado.recusas.append(f"{bloco.rotulo}: as retenções selecionadas não possuem valores válidos.")
            continue

        recolhimento = (
            DocumentoPagamentoImposto.objects.select_for_update()
            .select_related("processo_recolhimento", "relatorio")
            .filter(codigo_imposto_id=bloco.codigo.pk, competencia=bloco.competencia)
            .first()
        )
        if recolhimento is None:
            processo = _criar_processo_recolhimento(bloco)
            _vincular_retencoes(bloco.retencoes, processo, usuario)
            relatorio = anexar_relatorio_agrupamento_retencoes_no_processo(processo, bloco.retencoes)
            DocumentoPagamentoImposto.objects.create(
                codigo_imposto=bloco.codigo,
                competencia=bloco.competencia,
                processo_recolhimento=processo,
                relatorio=relatorio,
            )
            resultado.processos_criados.append(processo)
            continue

        processo = recolhimento.processo_recolhimento
        if _aceita_retencao_tardia(processo) and not recolhimento.guia_e_comprovante_anexados:
            _incluir_retencoes_tardias(recolhimento, bloco, usuario)
            resultado.processos_atualizados.append(processo)
        else:
            resultado.recusas.append(
                f"{bloco.rotulo}: o recolhimento deste código e competência já está no Processo #{processo.pk} "
                f"({processo.rotulo_estado or 'sem estado'}) e não aceita novas retenções. "
                "Trate por contingência ou guia complementar."
            )

    return resultado


# ---------------------------------------------------------------------------
# Registro do recolhimento: guia + comprovante (Etapa 6.3)
# ---------------------------------------------------------------------------
def _proxima_ordem(processo) -> int:
    return (processo.documentos.aggregate(m=Max("ordem"))["m"] or 0) + 1


def registrar_recolhimento(recolhimento_id: int, guia, comprovante, usuario) -> "DocumentoPagamentoImposto":
    """Anexa guia e comprovante ao recolhimento e executa ``registrar_recolhimento`` nas retenções.

    Os arquivos viram ``DocumentoProcesso`` do processo de recolhimento. Re-anexação é recusada:
    substituir documentos exige ação explícita (fora deste fluxo).
    """
    DocumentoPagamentoImposto = apps.get_model("retencoes", "DocumentoPagamentoImposto")

    if not guia or not comprovante:
        raise ValidationError("É obrigatório anexar a guia e o comprovante para concluir a operação.")
    for arquivo in (guia, comprovante):
        validar_arquivo_seguro(arquivo)
        arquivo.seek(0)

    with transaction.atomic():
        try:
            recolhimento = (
                DocumentoPagamentoImposto.objects.select_for_update()
                .select_related("processo_recolhimento", "codigo_imposto")
                .get(pk=recolhimento_id)
            )
        except DocumentoPagamentoImposto.DoesNotExist as exc:
            raise ValidationError("Recolhimento não encontrado.") from exc

        if recolhimento.guia_e_comprovante_anexados:
            raise ValidationError(
                f"{recolhimento} já possui guia e comprovante anexados. "
                "A substituição de documentos exige ação explícita."
            )

        processo = recolhimento.processo_recolhimento
        ordem = _proxima_ordem(processo)
        recolhimento.guia = DocumentoProcesso.objects.create(
            processo=processo,
            arquivo=ContentFile(guia.read(), name=f"guia_proc_{processo.pk}_{guia.name}"),
            tipo=_get_tipo_documento_impostos(DOC_GUIA),
            ordem=ordem,
        )
        recolhimento.comprovante = DocumentoProcesso.objects.create(
            processo=processo,
            arquivo=ContentFile(comprovante.read(), name=f"comprovante_proc_{processo.pk}_{comprovante.name}"),
            tipo=_get_tipo_documento_impostos(DOC_COMPROVANTE),
            ordem=ordem + 1,
        )
        recolhimento.save(update_fields=["guia", "comprovante", "updated_at"])

        _executar_acao_nas_retencoes(
            list(processo.impostos_recolhidos.select_for_update().order_by("pk")),
            ACAO_REGISTRAR_RECOLHIMENTO,
            usuario,
        )

    return recolhimento


# ---------------------------------------------------------------------------
# Turnpike e painel (Etapa 6.4)
# ---------------------------------------------------------------------------
def verificar_completude_documentos_impostos(processo) -> list[str]:
    """Lista o que falta no recolhimento do processo de IMPOSTOS. Lista vazia = completo."""
    DocumentoPagamentoImposto = apps.get_model("retencoes", "DocumentoPagamentoImposto")
    recolhimento = DocumentoPagamentoImposto.objects.filter(processo_recolhimento_id=processo.pk).first()
    if recolhimento is None:
        return ["registro de recolhimento (código de imposto × competência)"]
    pendentes = []
    if not recolhimento.relatorio_id:
        pendentes.append("relação de retenções")
    if not recolhimento.guia_id:
        pendentes.append("guia")
    if not recolhimento.comprovante_id:
        pendentes.append("comprovante")
    return pendentes


def pares_com_recolhimento_completo(pares) -> set:
    """Dos pares (codigo_id, competencia) informados, devolve os que têm recolhimento completo."""
    DocumentoPagamentoImposto = apps.get_model("retencoes", "DocumentoPagamentoImposto")
    pares = {p for p in pares if p[0] and p[1]}
    if not pares:
        return set()
    codigos = {c for c, _ in pares}
    competencias = {m for _, m in pares}
    completos = DocumentoPagamentoImposto.objects.filter(
        codigo_imposto_id__in=codigos,
        competencia__in=competencias,
        relatorio__isnull=False,
        guia__isnull=False,
        comprovante__isnull=False,
    ).values_list("codigo_imposto_id", "competencia")
    return set(completos) & pares


__all__ = [
    "BlocoRecolhimento",
    "ResultadoAgrupamento",
    "agrupar_retencoes_em_recolhimentos",
    "anexar_relatorio_agrupamento_retencoes_no_processo",
    "pares_com_recolhimento_completo",
    "registrar_recolhimento",
    "separar_em_blocos_de_recolhimento",
    "verificar_completude_documentos_impostos",
]
