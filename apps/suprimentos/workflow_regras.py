"""Blocos de domínio dos workflows ``suprimento_fundos`` e ``prestacao_suprimento``.

Carregado por ``autodiscover_modules``. Quais blocos valem em cada transição está em
``workflows/suprimento_fundos.yaml`` e ``workflows/prestacao_suprimento.yaml``; aqui só a regra.
"""

from __future__ import annotations

import logging

from django.core.files.base import ContentFile
from django.utils import timezone

from apps.suprimentos.fluxo import (
    ACOES_PRESTACAO,
    ACOES_SUPRIMENTO,
    PRESTACAO_SUPRIMENTO,
    ROTA_REVISAO_PRESTACOES,
    SUPRIMENTO_FUNDOS,
)
from commons.workflow.registro import efeito, guarda, registrar_uso

logger = logging.getLogger(__name__)

registrar_uso(SUPRIMENTO_FUNDOS, acoes=ACOES_SUPRIMENTO)
registrar_uso(PRESTACAO_SUPRIMENTO, acoes=ACOES_PRESTACAO, rotas={ROTA_REVISAO_PRESTACOES})


@guarda("termo_fidedignidade_assinado", "O suprido aceitou o termo de fidedignidade da prestação.")
def termo_fidedignidade_assinado(obj):
    if obj.termo_fidedignidade_assinado:
        return []
    return ["Aceite o termo de fidedignidade para enviar a prestação de contas."]


@guarda(
    "saldo_suprimento_comprovado",
    "Com saldo remanescente, a prestação tem o comprovante de devolução do saldo anexado.",
)
def saldo_suprimento_comprovado(obj):
    """Saldo + glosas cobertos pelos comprovantes (o do envio e os complementares).

    ``_valor_complementar_pendente`` é o comprovante complementar que o reenvio está anexando: a
    guarda é conferida antes de gravar o arquivo, para a recusa não deixar arquivo órfão.
    """
    prestacao = obj
    if prestacao.suprimento.saldo_remanescente <= 0:
        return []
    if not (prestacao.comprovante_devolucao and prestacao.comprovante_devolucao.name):
        return ["O comprovante de devolução do saldo remanescente é obrigatório."]
    falta = prestacao.valor_a_comprovar - getattr(prestacao, "_valor_complementar_pendente", 0)
    if falta <= 0:
        return []
    valor = f"{falta:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return [(f"Falta comprovar a devolução de R$ {valor} (despesas glosadas na revisão): o suprido anexa o "
             "comprovante de devolução complementar ao reenviar a prestação.")]


@guarda("processo_do_suprimento_pago", "O processo de pagamento do suprimento já foi pago (estado selado).")
def processo_do_suprimento_pago(obj):
    from apps.pagamentos.fluxo import esta_selado

    processo = obj.suprimento.processo
    if processo is not None and esta_selado(processo):
        return []
    return [(
        "O processo do suprimento ainda não foi pago: a prestação de contas só é aprovada depois "
        "do crédito do numerário (processo pago, em conferência)."
    )]


@efeito(
    "registrar_devolucao_saldo_suprimento",
    "Registra nos valores a receber (já recebidos) o saldo devolvido e as glosas, com os comprovantes da prestação.",
)
def registrar_devolucao_saldo_suprimento(obj, *, contexto):
    """Um valor a receber por comprovante: o depósito do envio (saldo não utilizado, acerto regular) e
    cada complementar (glosa na revisão, irregularidade cujo contraditório foi a devolução para correção).
    Todos nascem quitados: o dinheiro já voltou antes da aprovação."""
    from apps.suprimentos.models import AnexoCorrecaoSuprimento
    from apps.valores_receber.models import ValorAReceber
    from apps.valores_receber.services import registrar_valor_ja_recebido

    prestacao = obj
    suprimento = prestacao.suprimento
    saldo = suprimento.saldo_remanescente
    if saldo <= 0:
        return
    complementares = list(prestacao.anexos_correcao.filter(tipo=AnexoCorrecaoSuprimento.DEVOLUCAO))
    principal = saldo - sum((a.valor or 0) for a in complementares)
    if prestacao.valor_devolucao is not None:
        principal = min(principal, prestacao.valor_devolucao)
    lancamentos = [(principal, prestacao.comprovante_devolucao, prestacao.data_devolucao,
                    ValorAReceber.MOTIVO_SALDO_SUPRIMENTO, ValorAReceber.ACERTO_REGULAR,
                    f"Saldo não utilizado do suprimento #{suprimento.pk}. Despesas aceitas: R$ {suprimento.valor_gasto}.")]
    glosa = (f"Despesas glosadas na revisão da prestação do suprimento #{suprimento.pk}: "
             f"R$ {suprimento.valor_glosado}.")
    lancamentos += [(a.valor or 0, a.arquivo, a.data, ValorAReceber.MOTIVO_GLOSA_PRESTACAO,
                     ValorAReceber.IRREGULARIDADE, glosa) for a in complementares]
    for valor, arquivo_campo, data, motivo, natureza, descricao in lancamentos:
        if valor <= 0:
            continue
        with arquivo_campo.open("rb") as arquivo:
            conteudo = arquivo.read()
        nome = arquivo_campo.name.rsplit("/", 1)[-1] or f"comprovante_saldo_suprimento_{suprimento.pk}.pdf"
        registrar_valor_ja_recebido(
            processo=suprimento.processo, motivo=motivo, natureza=natureza, valor=valor, descricao=descricao,
            comprovante=ContentFile(conteudo, name=nome), data=data or timezone.now().date(),
            usuario=contexto.usuario, devedor=suprimento.suprido, suprimento=suprimento,
            chave_origem=f"prestacao_suprimento:{prestacao.pk}",
        )
    logger.info(
        "mutation=auto_devolucao_suprimento suprimento_id=%s processo_id=%s valor=%s user_id=%s",
        suprimento.pk, suprimento.processo_id, saldo, getattr(contexto.usuario, "pk", None),
    )


@efeito(
    "anexar_prestacao_ao_processo",
    "Anexa ao processo do suprimento o relatório da prestação aprovada e o arquivo de cada despesa.",
)
def anexar_prestacao_ao_processo(obj, *, contexto):
    """Contabilidade e Conselho Fiscal conferem o suprimento pelo processo, sem acesso à prestação
    (achado da rodada C03-C14 de 08/12: o Conselho via só a devolução do saldo, sem os comprovantes)."""
    from apps.pagamentos.services.processo_documentos import (
        _documento_automatico_ja_existe,
        anexar_pdf_gerado_ao_processo,
        gerar_anexo_por_tipo,
    )
    from apps.suprimentos.pdf_generators import SUPRIMENTOS_DOCUMENT_REGISTRY

    suprimento = obj.suprimento
    processo = suprimento.processo
    if processo is None:
        return
    gerar_anexo_por_tipo(
        processo, "relatorio_prestacao_contas", suprimento, f"Prestacao_Contas_Suprimento_{suprimento.pk}.pdf",
        "RELATÓRIO DE PRESTAÇÃO DE CONTAS DO SUPRIMENTO", registry=SUPRIMENTOS_DOCUMENT_REGISTRY,
    )
    arquivos = [(f"Despesa_Suprimento_{suprimento.pk}_{d.pk}.pdf", d.arquivo)
                for d in suprimento.despesas.order_by("data", "pk")]
    arquivos += [(f"Correcao_Suprimento_{suprimento.pk}_{a.pk}.pdf", a.arquivo)
                 for a in obj.anexos_correcao.filter(tipo="documento_correcao")]
    for nome, arquivo_campo in arquivos:
        if not arquivo_campo or _documento_automatico_ja_existe(processo, nome):
            continue
        with arquivo_campo.open("rb") as arquivo:
            conteudo = arquivo.read()
        anexar_pdf_gerado_ao_processo(processo, conteudo, nome, "COMPROVANTE DE DESPESA DO SUPRIMENTO")


@efeito("encerrar_suprimento", "Prestação aprovada: o suprimento passa a encerrado (transição automática).")
def encerrar_suprimento(obj, *, contexto):
    suprimento = obj.suprimento
    suprimento.transicionar("encerrar", contexto.usuario, automatica=True)
