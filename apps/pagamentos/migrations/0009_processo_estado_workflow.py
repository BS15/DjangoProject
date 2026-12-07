"""Processo passa a usar o motor de workflow: ``estado`` (código) substitui a FK ``status``.

Cada processo recebe o código do estado cujo rótulo é o do status gravado (mesmos rótulos de
``workflows/processo_pagamento.yaml``). Rótulo desconhecido em ``Processo`` interrompe a migração
com a lista dos valores, para que ninguém perca o estado de um processo em silêncio. No histórico
(simple_history), rótulo desconhecido fica vazio. A volta não restaura a FK.
"""

from django.db import migrations, models


# Rótulo gravado (maiúsculas) -> código do estado. Copiado aqui de propósito: a migração não
# pode depender da definição YAML vigente, que muda com o tempo.
ROTULO_PARA_ESTADO = {
    "A EMPENHAR": "a_empenhar",
    "AGUARDANDO LIQUIDAÇÃO": "aguardando_liquidacao",
    "A PAGAR - PENDENTE AUTORIZAÇÃO": "a_pagar_pendente_autorizacao",
    "A PAGAR - ENVIADO PARA AUTORIZAÇÃO": "a_pagar_enviado_autorizacao",
    "A PAGAR - AUTORIZADO": "a_pagar_autorizado",
    "LANÇADO - AGUARDANDO COMPROVANTE": "lancado_aguardando_comprovante",
    "PAGO - EM CONFERÊNCIA": "pago_em_conferencia",
    "PAGO - A CONTABILIZAR": "pago_a_contabilizar",
    "PAGO - EM CONTABILIZAÇÃO": "pago_a_contabilizar",  # status extinto, equivalente
    "CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL": "contabilizado_conselho",
    "APROVADO - PENDENTE ARQUIVAMENTO": "aprovado_pendente_arquivamento",
    "ARQUIVADO": "arquivado",
    "CANCELADO / ANULADO": "cancelado_anulado",
}


def _codigo(rotulo):
    return ROTULO_PARA_ESTADO.get((rotulo or "").strip().upper(), "")


def copiar_status_para_estado(apps, schema_editor):
    Processo = apps.get_model("pagamentos", "Processo")
    HistoricalProcesso = apps.get_model("pagamentos", "HistoricalProcesso")
    StatusOpcoesProcesso = apps.get_model("pagamentos", "StatusOpcoesProcesso")

    rotulos = dict(StatusOpcoesProcesso.objects.values_list("pk", "opcao_status"))
    desconhecidos = sorted({
        rotulos.get(status_id) or f"(status #{status_id})"
        for status_id in Processo.objects.values_list("status_id", flat=True).distinct()
        if not _codigo(rotulos.get(status_id))
    })
    if desconhecidos:
        raise RuntimeError(
            "Status de processo sem estado correspondente no workflow: " + ", ".join(desconhecidos)
            + ". Inclua-os em ROTULO_PARA_ESTADO (0009) antes de migrar."
        )
    for status_id, rotulo in rotulos.items():
        codigo = _codigo(rotulo)
        Processo.objects.filter(status_id=status_id).update(estado=codigo, workflow_versao="1")
        HistoricalProcesso.objects.filter(status_id=status_id).update(estado=codigo, workflow_versao="1")


class Migration(migrations.Migration):

    dependencies = [
        ("pagamentos", "0008_cancelamento_processo_opcional"),
    ]

    operations = [
        migrations.AddField(
            model_name="historicalprocesso",
            name="estado",
            field=models.CharField(
                blank=True,
                db_index=True,
                default="",
                max_length=60,
                verbose_name="Estado",
            ),
        ),
        migrations.AddField(
            model_name="historicalprocesso",
            name="workflow_versao",
            field=models.CharField(
                blank=True, default="", max_length=40, verbose_name="Versão do workflow"
            ),
        ),
        migrations.AddField(
            model_name="processo",
            name="estado",
            field=models.CharField(
                blank=True,
                db_index=True,
                default="",
                max_length=60,
                verbose_name="Estado",
            ),
        ),
        migrations.AddField(
            model_name="processo",
            name="workflow_versao",
            field=models.CharField(
                blank=True, default="", max_length=40, verbose_name="Versão do workflow"
            ),
        ),
        migrations.RunPython(copiar_status_para_estado, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="processo",
            name="status",
        ),
        migrations.RemoveField(
            model_name="historicalprocesso",
            name="status",
        ),
        migrations.DeleteModel(
            name="StatusOpcoesProcesso",
        ),
    ]
