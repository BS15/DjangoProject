"""Backfill do ciclo de status da retenção (plano_correcao_retencoes.md, Etapa 8 / D5).

A RETER ──agrupar──► AGRUPADA ──guia + comprovante──► RECOLHIDA
"""

from django.db import migrations

A_RETER, AGRUPADA, RECOLHIDA = "A RETER", "AGRUPADA", "RECOLHIDA"


def _status(Status, nome):
    obj = Status.objects.filter(status_choice__iexact=nome).first()
    return obj or Status.objects.create(status_choice=nome)


def preencher(apps, schema_editor):
    Retencao = apps.get_model("retencoes", "RetencaoImposto")
    Status = apps.get_model("retencoes", "StatusChoicesRetencoes")
    Recolhimento = apps.get_model("retencoes", "DocumentoPagamentoImposto")

    a_reter, agrupada, recolhida = (_status(Status, n) for n in (A_RETER, AGRUPADA, RECOLHIDA))

    Retencao.objects.filter(processo_pagamento__isnull=True).update(status=a_reter)
    Retencao.objects.filter(processo_pagamento__isnull=False).update(status=agrupada)
    processos_completos = Recolhimento.objects.filter(
        relatorio__isnull=False, guia__isnull=False, comprovante__isnull=False
    ).values_list("processo_recolhimento_id", flat=True)
    Retencao.objects.filter(processo_pagamento_id__in=list(processos_completos)).update(status=recolhida)


def desfazer(apps, schema_editor):
    Retencao = apps.get_model("retencoes", "RetencaoImposto")
    Status = apps.get_model("retencoes", "StatusChoicesRetencoes")
    a_reter = _status(Status, A_RETER)
    Retencao.objects.filter(status__status_choice__in=[AGRUPADA, RECOLHIDA]).update(status=a_reter)


class Migration(migrations.Migration):

    dependencies = [
        ("retencoes", "0006_recolhimento_por_codigo_competencia"),
    ]

    operations = [
        migrations.RunPython(preencher, desfazer),
    ]
