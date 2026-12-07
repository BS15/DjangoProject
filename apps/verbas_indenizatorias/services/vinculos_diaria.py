"""Serviços canônicos para vínculo/desvínculo de diárias com processos existentes."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import DecimalField, Exists, OuterRef, Sum
from django.db.models.functions import Coalesce

from apps.pagamentos import fluxo as fluxo_processo
from apps.pagamentos.domain_models import (
    FaturaMensal,
    Processo,
    TiposDePagamento,
)
from apps.retencoes.models import DocumentoFiscal
from apps.suprimentos.models import SuprimentoDeFundos
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import (
    AuxilioRepresentacao,
    Diaria,
    Jeton,
    ReembolsoCombustivel,
)

# Diária só entra em processo depois da revisão operacional (que emite o PCD para assinatura).
# ENVIADA PARA PAGAMENTO cobre o remanejamento entre processos ainda em pré-autorização.
_ESTADOS_DIARIA_VINCULAVEIS = {EstadoVerba.REVISADA, EstadoVerba.ENVIADA_PAGAMENTO}

TIPO_PAGAMENTO_VERBAS = "VERBAS INDENIZATÓRIAS"

# Conteúdo de pagamentos de outra natureza (contas fixas, notas fiscais, suprimentos).
# Regra fixa: verbas nunca dividem processo com eles, em nenhuma instalação.
_CONTEUDO_ALHEIO_A_VERBAS = (
    (DocumentoFiscal, "processo", "notas fiscais"),
    (SuprimentoDeFundos, "processo", "suprimentos de fundos"),
    (FaturaMensal, "processo_vinculado", "faturas de contas fixas"),
)

# Outras verbas que não a diária. Misturá-las com diárias no mesmo processo é configurável
# por instalação (settings.VERBAS_PERMITIR_TIPOS_MISTOS_NO_PROCESSO).
_OUTRAS_VERBAS = (
    (ReembolsoCombustivel, "reembolsos de combustível"),
    (Jeton, "jetons"),
    (AuxilioRepresentacao, "auxílios de representação"),
)



def _agregar_total(queryset, field_name):
    """Agrega soma de campo monetário em queryset, retornando zero se vazio."""
    return queryset.aggregate(
        total=Coalesce(Sum(field_name), 0, output_field=DecimalField(max_digits=15, decimal_places=2))
    )["total"]


def processo_em_pre_autorizacao(processo):
    """Verifica se o processo está em estágio de pré-autorização."""
    if not processo:
        return False
    return processo.estado in fluxo_processo.estados_com_etiqueta(fluxo_processo.PRE_AUTORIZACAO)


def permite_tipos_mistos_de_verba():
    """Indica se a instalação aceita verbas de tipos diferentes no mesmo processo."""
    return bool(getattr(settings, "VERBAS_PERMITIR_TIPOS_MISTOS_NO_PROCESSO", False))


def _processo_e_de_verbas(processo):
    tipo = getattr(getattr(processo, "tipo_pagamento", None), "tipo_pagamento", "") or ""
    return tipo.strip().upper() == TIPO_PAGAMENTO_VERBAS


def validar_processo_destino_diaria(processo):
    """Recusa processo que não pode receber diárias.

    Sempre: o processo tem de ser de VERBAS INDENIZATÓRIAS e não pode conter pagamentos
    de outra natureza. Por configuração: não pode conter outros tipos de verba.
    """
    if not _processo_e_de_verbas(processo):
        raise ValidationError(
            "Diárias só podem ser vinculadas a processos do tipo VERBAS INDENIZATÓRIAS."
        )
    for modelo, campo, rotulo in _CONTEUDO_ALHEIO_A_VERBAS:
        if modelo.objects.filter(**{campo: processo}).exists():
            raise ValidationError(
                f"O processo #{processo.id} contém {rotulo} e não pode receber verbas indenizatórias."
            )
    if permite_tipos_mistos_de_verba():
        return
    for modelo, rotulo in _OUTRAS_VERBAS:
        if modelo.objects.filter(processo=processo).exists():
            raise ValidationError(
                f"O processo #{processo.id} contém {rotulo}; diárias não podem ser agrupadas "
                "com outros tipos de verba no mesmo processo."
            )


def processos_vinculaveis_para_diaria():
    """Processos que aceitam diárias: mesmos critérios de ``validar_processo_destino_diaria``."""
    queryset = Processo.objects.filter(
        estado__in=fluxo_processo.estados_com_etiqueta(fluxo_processo.PRE_AUTORIZACAO),
        tipo_pagamento__tipo_pagamento__iexact=TIPO_PAGAMENTO_VERBAS,
    )
    bloqueios = [
        Exists(modelo.objects.filter(**{campo: OuterRef("pk")}))
        for modelo, campo, _ in _CONTEUDO_ALHEIO_A_VERBAS
    ]
    if not permite_tipos_mistos_de_verba():
        bloqueios += [Exists(modelo.objects.filter(processo=OuterRef("pk"))) for modelo, _ in _OUTRAS_VERBAS]
    for bloqueio in bloqueios:
        queryset = queryset.exclude(bloqueio)
    return queryset


def _obter_tipo_pagamento_verbas():
    """Obtém ou cria o tipo de pagamento canônico para verbas indenizatórias."""
    tipo_pagamento_verbas, _ = TiposDePagamento.objects.get_or_create(
        tipo_pagamento__iexact="VERBAS INDENIZATÓRIAS",
        defaults={"tipo_pagamento": "VERBAS INDENIZATÓRIAS"},
    )
    return tipo_pagamento_verbas


def recalcular_totais_processo_verbas(processo):
    """Recalcula e persiste os totais financeiros do processo de verbas."""
    if not processo:
        return

    total_diarias = _agregar_total(Diaria.objects.filter(processo=processo), "valor_total")
    total_reembolsos = _agregar_total(ReembolsoCombustivel.objects.filter(processo=processo), "valor_total")
    total_jetons = _agregar_total(Jeton.objects.filter(processo=processo), "valor_total")
    total_auxilios = _agregar_total(AuxilioRepresentacao.objects.filter(processo=processo), "valor_total")
    total_geral = total_diarias + total_reembolsos + total_jetons + total_auxilios

    tipo_pagamento_verbas = _obter_tipo_pagamento_verbas()

    update_fields = []
    if processo.valor_bruto != total_geral:
        processo.valor_bruto = total_geral
        update_fields.append("valor_bruto")
    if processo.valor_liquido != total_geral:
        processo.valor_liquido = total_geral
        update_fields.append("valor_liquido")
    if processo.tipo_pagamento_id != tipo_pagamento_verbas.id:
        processo.tipo_pagamento = tipo_pagamento_verbas
        update_fields.append("tipo_pagamento")
    if processo.extraorcamentario:
        processo.extraorcamentario = False
        update_fields.append("extraorcamentario")

    if update_fields:
        processo.save(update_fields=update_fields)


@transaction.atomic
def vincular_diaria_em_processo_existente(diaria, processo, usuario):
    """Vincula diária a processo existente, validando estágio permitido."""
    processo_anterior = diaria.processo

    if processo and not processo_em_pre_autorizacao(processo):
        raise ValidationError("Vinculação permitida apenas até a autorização do processo.")
    if processo_anterior and not processo_em_pre_autorizacao(processo_anterior):
        raise ValidationError("A diária já está em processo após autorização e não pode ser remanejada.")
    if processo and diaria.estado not in _ESTADOS_DIARIA_VINCULAVEIS:
        raise ValidationError(
            f"Só diárias REVISADAS podem ser vinculadas a processo (status atual: {diaria.rotulo_estado or 'sem status'})."
        )
    if processo:
        validar_processo_destino_diaria(processo)

    diaria.processo = processo
    diaria.save(update_fields=["processo"])
    if processo and diaria.estado == EstadoVerba.REVISADA:
        diaria.transicionar("enviar_para_pagamento", usuario)

    recalcular_totais_processo_verbas(processo)
    if processo_anterior and processo_anterior != processo:
        recalcular_totais_processo_verbas(processo_anterior)

    return diaria


@transaction.atomic
def desvincular_diaria_do_processo(diaria, usuario):
    """Desvincula diária do processo, validando estágio permitido."""
    processo_anterior = diaria.processo
    if not processo_anterior:
        return diaria
    if not processo_em_pre_autorizacao(processo_anterior):
        raise ValidationError("Desvinculação permitida apenas até a autorização do processo.")

    diaria.processo = None
    diaria.save(update_fields=["processo"])
    if diaria.estado == EstadoVerba.ENVIADA_PAGAMENTO:
        diaria.transicionar("retornar_para_revisada", usuario)
    recalcular_totais_processo_verbas(processo_anterior)
    return diaria
