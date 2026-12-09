"""Painel por risco do Conselho Fiscal: pontuação, seleção (integral ou risco + amostra) e destaques.

Plano de integração, seção 7.4. Cada sinal soma o seu peso (``CONSELHO_FISCAL_PESOS_RISCO`` sobrepõe
os padrões abaixo; peso 0 desliga). No **modo integral** (CRECI-SC) todos os processos da pauta são
analisados e a pontuação só ordena, destaca e equilibra a distribuição. No **modo risco** (outras
instalações) são analisados os processos com pontuação >= ``CONSELHO_FISCAL_RISCO_CORTE`` e uma amostra
aleatória de ``CONSELHO_FISCAL_PERCENTUAL_AMOSTRA``% dos demais, com a semente gravada na reunião.
"""

from __future__ import annotations

import logging
import random
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Q

from apps.pagamentos.domain_models import (
    AnaliseConselho,
    MembroConselhoFiscal,
    Processo,
    ReuniaoConselhoFiscal,
)
from commons.workflow.models import AvisoReconhecido, TransicaoRegistro

logger = logging.getLogger(__name__)

MODO_INTEGRAL = "integral"
MODO_RISCO = "risco"

# codigo -> (peso padrão, descrição)
SINAIS = {
    "contingencia": (3, "Contingência aberta ou aprovada"),
    "aviso_reconhecido": (2, "Aviso reconhecido com \"Estou ciente\""),
    "valor_a_receber": (3, "Glosa ou valor a receber"),
    "cancelamento": (3, "Cancelamento (total ou parcial)"),
    "recusa_anterior": (2, "Recusado antes em alguma etapa"),
    "recolhimento_com_encargos": (2, "Recolhimento de imposto com multa/juros"),
    "valor_alto": (2, "Valor acima do limite da instalação"),
    "credor_novo": (1, "Credor sem pagamento nos 12 meses anteriores"),
    "pago_no_vencimento": (1, "Pago no dia do vencimento"),
    "demanda_reenviada": (1, "Demanda de origem devolvida e reenviada"),
    "beneficiario_interno": (3, "Beneficiário é membro do Conselho ou ordenador de despesa"),
}


def pesos() -> dict[str, int]:
    configurados = getattr(settings, "CONSELHO_FISCAL_PESOS_RISCO", {}) or {}
    resultado = {}
    for codigo, (padrao, _) in SINAIS.items():
        try:
            resultado[codigo] = max(int(configurados.get(codigo, padrao)), 0)
        except (TypeError, ValueError):
            resultado[codigo] = padrao
    return resultado


def modo() -> str:
    valor = (getattr(settings, "CONSELHO_FISCAL_MODO", MODO_INTEGRAL) or MODO_INTEGRAL).lower()
    return valor if valor in (MODO_INTEGRAL, MODO_RISCO) else MODO_INTEGRAL


def _valor_alto() -> Decimal:
    try:
        return Decimal(str(getattr(settings, "CONSELHO_FISCAL_VALOR_ALTO", "0") or "0"))
    except InvalidOperation:
        return Decimal(0)


def usuarios_internos() -> set[int]:
    """Membros do Conselho (qualquer mandato ativo) e ordenadores de despesa (permissão de autorizar)."""
    membros = set(MembroConselhoFiscal.objects.filter(ativo=True).values_list("usuario_id", flat=True))
    perm = Q(groups__permissions__codename="pode_autorizar_pagamento") | Q(
        user_permissions__codename="pode_autorizar_pagamento")
    ordenadores = set(get_user_model().objects.filter(perm, is_active=True).values_list("pk", flat=True))
    return membros | ordenadores


def sinais_do_processo(processo: Processo, *, internos: set[int] | None = None) -> list[dict]:
    """Sinais de risco presentes no processo, com peso e detalhe (só os de peso > 0)."""
    from apps.pagamentos.services.conselho_fiscal import usuarios_beneficiarios

    tabela = pesos()
    achados: list[tuple[str, str]] = []

    if processo.contingencias.exists():
        achados.append(("contingencia", f"{processo.contingencias.count()} contingência(s)"))
    ct = ContentType.objects.get_for_model(Processo)
    codigos = list(AvisoReconhecido.objects.filter(content_type=ct, object_id=processo.pk)
                   .values_list("codigo", flat=True).distinct())
    if codigos:
        achados.append(("aviso_reconhecido", ", ".join(sorted(codigos))))
    if processo.valores_a_receber.exists():
        achados.append(("valor_a_receber", f"{processo.valores_a_receber.count()} valor(es) a receber"))
    if processo.cancelamentos.exists():
        achados.append(("cancelamento", ""))
    recusas = TransicaoRegistro.objects.filter(content_type=ct, object_id=processo.pk,
                                               transicao__startswith="recusar").values_list("transicao", flat=True)
    if recusas:
        achados.append(("recusa_anterior", ", ".join(sorted(set(recusas)))))
    recolhimento = getattr(processo, "recolhimento_imposto", None)  # reverso 1:1: ausente -> None
    encargos = getattr(recolhimento, "encargos", None) if recolhimento else None
    if encargos and encargos > 0:
        achados.append(("recolhimento_com_encargos", f"R$ {encargos:.2f}"))
    limite = _valor_alto()
    if limite > 0 and (processo.valor_liquido or 0) >= limite:
        achados.append(("valor_alto", f"R$ {processo.valor_liquido:.2f} (limite R$ {limite:.2f})"))
    if processo.credor_id and processo.data_pagamento:
        anteriores = Processo.objects.filter(
            credor_id=processo.credor_id, data_pagamento__lt=processo.data_pagamento,
            data_pagamento__gte=processo.data_pagamento - timedelta(days=365),
        ).exclude(pk=processo.pk)
        if not anteriores.exists():
            achados.append(("credor_novo", ""))
    if processo.data_pagamento and processo.data_vencimento and processo.data_pagamento == processo.data_vencimento:
        achados.append(("pago_no_vencimento", ""))
    if processo.demandas.filter(reenvios__gt=0).exists():
        achados.append(("demanda_reenviada", ""))
    internos = usuarios_internos() if internos is None else internos
    if usuarios_beneficiarios(processo) & internos:
        achados.append(("beneficiario_interno", ""))

    return [{"codigo": codigo, "descricao": SINAIS[codigo][1], "detalhe": detalhe, "peso": tabela[codigo]}
            for codigo, detalhe in achados if tabela[codigo] > 0]


def pontuar_reuniao(reuniao: ReuniaoConselhoFiscal) -> int:
    """Recalcula pontuação e motivos de todas as análises da reunião."""
    internos = usuarios_internos()
    total = 0
    for analise in reuniao.analises.select_related("processo"):
        motivos = sinais_do_processo(analise.processo, internos=internos)
        analise.motivos_risco = motivos
        analise.pontuacao_risco = sum(m["peso"] for m in motivos)
        analise.save(update_fields=["motivos_risco", "pontuacao_risco"])
        total += 1
    return total


def selecionar(reuniao: ReuniaoConselhoFiscal, *, semente: int | None = None) -> dict:
    """Aplica o modo de revisão: marca quais análises são obrigatórias. Só mexe nas ainda pendentes.

    Integral: todas selecionadas. Risco: pontuação >= corte + amostra dos demais (semente gravada;
    a mesma semente reproduz a mesma amostra).
    """
    atual = modo()
    with transaction.atomic():
        pontuar_reuniao(reuniao)
        pendentes = reuniao.analises.filter(situacao=AnaliseConselho.PENDENTE)
        if atual == MODO_INTEGRAL:
            pendentes.update(selecionada=True, motivo_selecao=AnaliseConselho.MOTIVO_INTEGRAL)
            reuniao.modo_revisao = MODO_INTEGRAL
            reuniao.save(update_fields=["modo_revisao"])
            return {"modo": atual, "selecionadas": reuniao.analises.count(), "semente": None}

        corte = int(getattr(settings, "CONSELHO_FISCAL_RISCO_CORTE", 5) or 0)
        percentual = min(max(int(getattr(settings, "CONSELHO_FISCAL_PERCENTUAL_AMOSTRA", 20) or 0), 0), 100)
        if semente is None:
            semente = reuniao.semente_amostra or random.SystemRandom().randrange(1, 2**31)
        todas = reuniao.analises.all()
        # A amostra é sorteada sobre todos os processos abaixo do corte, em ordem fixa: a mesma semente
        # reproduz a mesma amostra. Análise já iniciada (registrada ou em diligência) nunca sai da seleção.
        demais = list(todas.filter(pontuacao_risco__lt=corte).order_by("processo_id").values_list("pk", flat=True))
        quantidade = round(len(demais) * percentual / 100)
        if percentual and demais and quantidade == 0:
            quantidade = 1
        sorteadas = set(random.Random(semente).sample(demais, quantidade)) if quantidade else set()
        pendentes.filter(pontuacao_risco__gte=corte).update(selecionada=True,
                                                            motivo_selecao=AnaliseConselho.MOTIVO_RISCO)
        pendentes.filter(pk__in=sorteadas).update(selecionada=True, motivo_selecao=AnaliseConselho.MOTIVO_AMOSTRA)
        pendentes.filter(pk__in=set(demais) - sorteadas).update(
            selecionada=False, motivo_selecao=AnaliseConselho.MOTIVO_FORA_AMOSTRA, relator=None)
        reuniao.modo_revisao = MODO_RISCO
        reuniao.semente_amostra = semente
        reuniao.save(update_fields=["modo_revisao", "semente_amostra"])
    selecionadas = reuniao.analises.filter(selecionada=True).count()
    logger.info("mutation=selecionar_amostra_conselho reuniao_id=%s modo=%s semente=%s selecionadas=%s",
                reuniao.pk, atual, semente, selecionadas)
    return {"modo": atual, "selecionadas": selecionadas, "semente": semente}


def destaques(reuniao: ReuniaoConselhoFiscal, limite: int = 10):
    return reuniao.analises.filter(pontuacao_risco__gt=0).select_related("processo__credor", "relator__usuario") \
        .order_by("-pontuacao_risco", "-processo__valor_liquido")[:limite]


__all__ = [
    "MODO_INTEGRAL",
    "MODO_RISCO",
    "SINAIS",
    "destaques",
    "modo",
    "pesos",
    "pontuar_reuniao",
    "selecionar",
    "sinais_do_processo",
    "usuarios_internos",
]
