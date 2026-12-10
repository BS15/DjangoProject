"""Serviços de recolhimento de impostos retidos.

Regra de negócio (plano_correcao_retencoes.md, D3/D4/D8): cada **código de imposto em cada
competência** tem exatamente um recolhimento (relação + guia + comprovante), pago por um único
processo de IMPOSTOS. O recolhimento é ``DocumentoPagamentoImposto``.

Ordem do recolhimento: agrupar (o processo nasce com o credor e o prazo legal configurados no
código) → anexar a guia (antes de enviar para autorização: grava valor e vencimento da guia, que
passam a ser os do processo) → autorizar, lançar e pagar → o contas a pagar dá baixa com o
comprovante do banco, que vai sozinho para o recolhimento → o operador de retenções confirma.

Ciclo da retenção (D5) no motor de workflow (``workflows/retencao_imposto.yaml``): a retenção nasce
no estado inicial, vai para o processo de recolhimento pela ação ``agrupar`` e é dada como recolhida
pela ação ``registrar_recolhimento`` quando o operador de retenções confirma o comprovante.
"""

import calendar
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

from django.apps import apps
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import F, Max, Sum
from django.utils import timezone
from django.utils.dateparse import parse_date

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
from apps.retencoes.sinais import encargos_de_atraso
from commons.shared.file_validators import validar_arquivo_seguro

if TYPE_CHECKING:
    from apps.retencoes.models import DocumentoPagamentoImposto, RetencaoImposto

DOC_GUIA = "GUIA DE RECOLHIMENTO DE IMPOSTOS"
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
    for retencao in sorted(retencoes, key=lambda r: (getattr(r.codigo, "codigo", "") or "", r.competencia or date.min, r.pk)):
        if not retencao.codigo_id or not retencao.competencia:
            sem_competencia.append(retencao)
            continue
        chave = (retencao.codigo_id, retencao.competencia)
        if chave not in blocos:
            blocos[chave] = BlocoRecolhimento(codigo=retencao.codigo, competencia=retencao.competencia)
        blocos[chave].retencoes.append(retencao)
    return list(blocos.values()), sem_competencia


AVISO_COMPETENCIA_EM_CURSO = "retencao_competencia_em_curso"


def avisos_competencia_em_curso(retencoes, hoje=None) -> list[dict]:
    """Avisos dos pares (código, competência) cujo mês ainda não terminou.

    Agrupar no mês da própria competência fecha o recolhimento cedo: notas do mesmo mês que chegarem
    depois ficam fora dele (retenção tardia). Não bloqueia: a tela pede "Estou ciente".
    """
    hoje = hoje or timezone.localdate()
    inicio_do_mes = hoje.replace(day=1)
    blocos, _ = separar_em_blocos_de_recolhimento(retencoes)
    return [
        {
            "codigo": AVISO_COMPETENCIA_EM_CURSO,
            "mensagem": (
                f"{bloco.rotulo}: a competência ainda está em curso. Notas desse mês que chegarem depois "
                "do agrupamento ficarão fora deste recolhimento."
            ),
        }
        for bloco in blocos
        if bloco.competencia >= inicio_do_mes
    ]


@dataclass
class ResultadoAgrupamento:
    processos_criados: list = field(default_factory=list)
    processos_atualizados: list = field(default_factory=list)
    recusas: list = field(default_factory=list)
    avisos: list = field(default_factory=list)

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


def prazo_legal_do_recolhimento(codigo, competencia):
    """Vencimento legal da guia: dia ``codigo.dia_vencimento_recolhimento`` do mês seguinte à competência.

    Dia além do fim do mês cai no último dia. Sem dia configurado (ou sem competência): ``None``.
    O dia vem da configuração do código (tributos federais e INSS: dia 20; ISS: lei de cada
    município); a antecipação para dia útil fica por conta da guia, que traz o vencimento real.
    """
    dia = getattr(codigo, "dia_vencimento_recolhimento", None)
    if not dia or not competencia:
        return None
    ano, mes = (competencia.year + 1, 1) if competencia.month == 12 else (competencia.year, competencia.month + 1)
    return date(ano, mes, min(dia, calendar.monthrange(ano, mes)[1]))


def _credor_do_recolhimento(codigo):
    if codigo.credor_recolhimento_id:
        return codigo.credor_recolhimento
    credor_orgao, _ = Credor.objects.get_or_create(
        nome=CREDOR_ORGAO_ARRECADADOR,
        defaults={"nome": CREDOR_ORGAO_ARRECADADOR},
    )
    return credor_orgao


def _criar_processo_recolhimento(bloco: BlocoRecolhimento):
    tipo_pagamento_impostos, _ = TiposDePagamento.objects.get_or_create(tipo_pagamento="IMPOSTOS")
    # Guias de recolhimento (DARF/GPS) são pagas por código de barras no gerenciador bancário.
    forma_pagamento_guia, _ = FormasDePagamento.objects.get_or_create(
        forma_pagamento__iexact=FORMA_PAGAMENTO_GUIA,
        defaults={"forma_pagamento": FORMA_PAGAMENTO_GUIA},
    )
    return Processo.objects.create(
        credor=_credor_do_recolhimento(bloco.codigo),
        data_vencimento=prazo_legal_do_recolhimento(bloco.codigo, bloco.competencia),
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


def _descartar_guia(recolhimento) -> None:
    """Desfaz a guia anexada: o processo volta ao total retido e ao prazo legal."""
    guia = recolhimento.guia
    recolhimento.guia = None
    recolhimento.valor_guia = None
    recolhimento.vencimento_guia = None
    recolhimento.save(update_fields=["guia", "valor_guia", "vencimento_guia", "updated_at"])
    if guia is not None:
        guia.delete()


def _incluir_retencoes_tardias(recolhimento, bloco: BlocoRecolhimento, usuario) -> list[str]:
    """D8: inclui retenções no processo do par ainda não enviado e regenera relação e valores.

    A guia já anexada fica com valor errado: é descartada (com aviso) e precisa ser emitida de novo.
    """
    avisos = []
    processo = recolhimento.processo_recolhimento
    _vincular_retencoes(bloco.retencoes, processo, usuario)
    if recolhimento.guia_id:
        _descartar_guia(recolhimento)
        avisos.append(
            f"{bloco.rotulo}: a guia anexada ao Processo #{processo.pk} foi descartada porque o total "
            "retido mudou. Emita e anexe a guia de novo."
        )

    total = processo.impostos_recolhidos.aggregate(total=Sum("valor"))["total"] or Decimal(0)
    processo.valor_bruto = total
    processo.valor_liquido = total
    processo.data_vencimento = prazo_legal_do_recolhimento(recolhimento.codigo_imposto, recolhimento.competencia)
    processo.save(update_fields=["valor_bruto", "valor_liquido", "data_vencimento"])

    todas = list(processo.impostos_recolhidos.select_related("codigo", "nota_fiscal").order_by("id"))
    if recolhimento.relatorio_id:
        relatorio = recolhimento.relatorio
        relatorio.arquivo = _gerar_relacao_pdf(processo, todas)
        relatorio.save(update_fields=["arquivo"])
    else:
        recolhimento.relatorio = anexar_relatorio_agrupamento_retencoes_no_processo(processo, todas)
        recolhimento.save(update_fields=["relatorio", "updated_at"])
    return avisos


def _avisos_do_novo_recolhimento(bloco: BlocoRecolhimento, processo) -> list[str]:
    avisos = []
    if not bloco.codigo.credor_recolhimento_id:
        avisos.append(
            f"{bloco.rotulo}: o código não tem credor do recolhimento configurado; o Processo "
            f"#{processo.pk} nasceu com credor a definir. Configure o credor no código de imposto."
        )
    prazo = processo.data_vencimento
    if prazo is None:
        avisos.append(
            f"{bloco.rotulo}: o código não tem dia de vencimento da guia configurado; o Processo "
            f"#{processo.pk} nasceu sem vencimento."
        )
    elif timezone.localdate() > prazo:
        avisos.append(
            f"{bloco.rotulo}: o prazo legal venceu em {prazo:%d/%m/%Y}. A guia deve sair com multa e "
            "juros; anexe-a com o valor e o vencimento dela antes de enviar para autorização."
        )
    return avisos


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
            resultado.avisos.extend(_avisos_do_novo_recolhimento(bloco, processo))
            continue

        processo = recolhimento.processo_recolhimento
        if _aceita_retencao_tardia(processo) and not recolhimento.comprovante_id:
            resultado.avisos.extend(_incluir_retencoes_tardias(recolhimento, bloco, usuario))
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


def _valor_decimal(valor) -> Decimal | None:
    if valor in (None, ""):
        return None
    if isinstance(valor, Decimal):
        return valor
    texto = str(valor).strip().replace("R$", "").strip()
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        return Decimal(texto)
    except InvalidOperation:
        return None


def _data(valor):
    if valor in (None, ""):
        return None
    if isinstance(valor, date):
        return valor
    return parse_date(str(valor).strip())


def _travar_recolhimento(recolhimento_id: int):
    DocumentoPagamentoImposto = apps.get_model("retencoes", "DocumentoPagamentoImposto")
    try:
        return (
            DocumentoPagamentoImposto.objects.select_for_update()
            .select_related("processo_recolhimento", "codigo_imposto", "guia")
            .get(pk=recolhimento_id)
        )
    except DocumentoPagamentoImposto.DoesNotExist as exc:
        raise ValidationError("Recolhimento não encontrado.") from exc


def _criar_documento_guia(processo, guia):
    return DocumentoProcesso.objects.create(
        processo=processo,
        arquivo=ContentFile(guia.read(), name=f"guia_proc_{processo.pk}_{guia.name}"),
        tipo=_get_tipo_documento_impostos(DOC_GUIA),
        ordem=_proxima_ordem(processo),
    )


def recolhimento_aguarda_confirmacao(recolhimento) -> bool:
    """O comprovante do processo (registrado pelo contas a pagar) já está no recolhimento e falta confirmar."""
    return bool(recolhimento.comprovante_id and not recolhimento.comprovante_confirmado_em)


def recolhimento_aceita_guia(recolhimento) -> bool:
    """A guia entra (ou é trocada) enquanto o processo não foi enviado para autorização."""
    return not recolhimento.comprovante_id and _aceita_retencao_tardia(recolhimento.processo_recolhimento)


def anexar_guia_recolhimento(recolhimento_id: int, guia, valor, vencimento, usuario) -> "DocumentoPagamentoImposto":
    """Anexa (ou troca) a guia do recolhimento antes da autorização.

    O valor e o vencimento da guia passam a ser os do processo de recolhimento: o ordenador
    autoriza o que vai ser pago, e o lançamento confere o vencimento da guia. A guia pode cobrar
    mais que o imposto retido (multa e juros de atraso), nunca menos. Multa e juros são pagos aqui, no
    próprio processo, e anunciados pelo sinal ``encargos_de_atraso`` (ressarcimento pelo responsável).
    """
    valor_guia = _valor_decimal(valor)
    vencimento_guia = _data(vencimento)
    if not guia:
        raise ValidationError("Anexe o arquivo da guia.")
    if valor_guia is None or valor_guia <= 0:
        raise ValidationError("Informe o valor da guia.")
    if vencimento_guia is None:
        raise ValidationError("Informe o vencimento da guia.")
    validar_arquivo_seguro(guia)
    guia.seek(0)

    with transaction.atomic():
        recolhimento = _travar_recolhimento(recolhimento_id)
        processo = recolhimento.processo_recolhimento
        if not recolhimento_aceita_guia(recolhimento):
            raise ValidationError(
                f"{recolhimento}: a guia só pode ser anexada ou trocada antes de o Processo #{processo.pk} "
                f"ser enviado para autorização (estado atual: {processo.rotulo_estado or processo.estado})."
            )
        total = recolhimento.total_retido
        if valor_guia < total:
            raise ValidationError(
                f"O valor da guia ({valor_guia:.2f}) é menor que o total retido ({total:.2f}). "
                "Confira a guia: ela não pode recolher menos que o imposto retido."
            )
        encargos_anteriores = recolhimento.encargos or Decimal(0)
        if recolhimento.guia_id:
            _descartar_guia(recolhimento)

        recolhimento.guia = _criar_documento_guia(processo, guia)
        recolhimento.valor_guia = valor_guia
        recolhimento.vencimento_guia = vencimento_guia
        recolhimento.save(update_fields=["guia", "valor_guia", "vencimento_guia", "updated_at"])

        processo.valor_bruto = valor_guia
        processo.valor_liquido = valor_guia
        processo.data_vencimento = vencimento_guia
        processo.save(update_fields=["valor_bruto", "valor_liquido", "data_vencimento"])
        if encargos_anteriores or recolhimento.encargos:
            # Gancho do fluxo de valores a receber: multa e juros a ressarcir pelo servidor responsável.
            encargos_de_atraso.send(sender=type(recolhimento), recolhimento=recolhimento,
                                    valor=recolhimento.encargos, usuario=usuario)

    return recolhimento


TIPO_COMPROVANTE_DE_PAGAMENTO = "Comprovante de Pagamento"


def vincular_comprovante_do_processo(processo) -> "DocumentoPagamentoImposto | None":
    """Liga ao recolhimento o comprovante que o contas a pagar registrou na baixa do processo.

    O comprovante é um só: o PDF do banco que o contas a pagar anexa na etapa de comprovantes, como em
    qualquer pagamento. Ele vira o comprovante do recolhimento e aguarda a confirmação do operador de
    retenções (``confirmar_recolhimento``). Processo sem recolhimento: nada a fazer.
    """
    DocumentoPagamentoImposto = apps.get_model("retencoes", "DocumentoPagamentoImposto")
    recolhimento = (
        DocumentoPagamentoImposto.objects.select_for_update().filter(processo_recolhimento_id=processo.pk).first()
    )
    if recolhimento is None or recolhimento.comprovante_id:
        return recolhimento
    comprovante = (
        processo.documentos.filter(tipo__tipo_documento__iexact=TIPO_COMPROVANTE_DE_PAGAMENTO).order_by("-pk").first()
    )
    if comprovante is None:
        return recolhimento
    recolhimento.comprovante = comprovante
    recolhimento.save(update_fields=["comprovante", "updated_at"])
    return recolhimento


def confirmar_recolhimento(recolhimento_id: int, usuario) -> "DocumentoPagamentoImposto":
    """O operador de retenções confere o comprovante vindo da baixa e dá as retenções como recolhidas."""
    with transaction.atomic():
        recolhimento = _travar_recolhimento(recolhimento_id)
        if recolhimento.comprovante_confirmado_em:
            raise ValidationError(f"{recolhimento} já foi confirmado.")
        if not recolhimento.guia_id:
            raise ValidationError(f"{recolhimento} não tem guia anexada.")
        if not recolhimento.comprovante_id:
            raise ValidationError(
                f"{recolhimento}: o comprovante ainda não chegou. Ele vem da baixa do Processo "
                f"#{recolhimento.processo_recolhimento_id}, feita pelo contas a pagar na etapa de comprovantes."
            )
        recolhimento.comprovante_confirmado_em = timezone.now()
        recolhimento.comprovante_confirmado_por = usuario if getattr(usuario, "pk", None) else None
        recolhimento.save(update_fields=["comprovante_confirmado_em", "comprovante_confirmado_por", "updated_at"])
        processo = recolhimento.processo_recolhimento
        _executar_acao_nas_retencoes(
            list(processo.impostos_recolhidos.select_for_update().order_by("pk")),
            ACAO_REGISTRAR_RECOLHIMENTO,
            usuario,
        )
    return recolhimento


def verificar_recolhimento_confirmado(processo) -> list[str]:
    """A conferência do processo de recolhimento espera o operador de retenções confirmar o comprovante."""
    DocumentoPagamentoImposto = apps.get_model("retencoes", "DocumentoPagamentoImposto")
    recolhimento = DocumentoPagamentoImposto.objects.filter(processo_recolhimento_id=processo.pk).first()
    if recolhimento is None or recolhimento.comprovante_confirmado_em:
        return []
    return [(
        f"O {recolhimento} aguarda a confirmação do operador de retenções (painel de impostos, visão "
        "Recolhimentos) antes da conferência."
    )]


def verificar_guia_do_recolhimento(processo) -> list[str]:
    """Processo de recolhimento sem guia não vai para autorização: o ordenador autoriza a guia."""
    DocumentoPagamentoImposto = apps.get_model("retencoes", "DocumentoPagamentoImposto")
    recolhimento = DocumentoPagamentoImposto.objects.filter(processo_recolhimento_id=processo.pk).first()
    if recolhimento is None or recolhimento.guia_id:
        return []
    return [(
        f"Anexe a guia do {recolhimento} (com valor e vencimento) antes de enviar o processo para "
        "autorização: o ordenador autoriza o pagamento da guia."
    )]


# ---------------------------------------------------------------------------
# Turnpike e painel (Etapa 6.4)
# ---------------------------------------------------------------------------
def verificar_completude_documentos_impostos(processo, exigir_comprovante: bool = True) -> list[str]:
    """Lista o que falta no recolhimento do processo de IMPOSTOS. Lista vazia = completo.

    Na baixa do processo (``exigir_comprovante=False``) o comprovante ainda vai chegar: é o da própria baixa.
    """
    DocumentoPagamentoImposto = apps.get_model("retencoes", "DocumentoPagamentoImposto")
    recolhimento = DocumentoPagamentoImposto.objects.filter(processo_recolhimento_id=processo.pk).first()
    if recolhimento is None:
        return ["registro de recolhimento (código de imposto × competência)"]
    pendentes = []
    if not recolhimento.relatorio_id:
        pendentes.append("relação de retenções")
    if not recolhimento.guia_id:
        pendentes.append("guia")
    if exigir_comprovante and not recolhimento.comprovante_id:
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
        comprovante_confirmado_em__isnull=False,
    ).values_list("codigo_imposto_id", "competencia")
    return set(completos) & pares


__all__ = [
    "AVISO_COMPETENCIA_EM_CURSO",
    "BlocoRecolhimento",
    "ResultadoAgrupamento",
    "agrupar_retencoes_em_recolhimentos",
    "anexar_guia_recolhimento",
    "anexar_relatorio_agrupamento_retencoes_no_processo",
    "avisos_competencia_em_curso",
    "confirmar_recolhimento",
    "pares_com_recolhimento_completo",
    "prazo_legal_do_recolhimento",
    "recolhimento_aceita_guia",
    "recolhimento_aguarda_confirmacao",
    "separar_em_blocos_de_recolhimento",
    "verificar_completude_documentos_impostos",
    "verificar_guia_do_recolhimento",
    "verificar_recolhimento_confirmado",
    "vincular_comprovante_do_processo",
]
