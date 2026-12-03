"""Corrige cancelamentos de suprimento gravados com tipo 'suprimento_fundos' (BUG-029)."""

from django.db import migrations


def corrigir_tipo(apps, schema_editor):
    CancelamentoProcessual = apps.get_model("pagamentos", "CancelamentoProcessual")
    CancelamentoProcessual.objects.filter(tipo="suprimento_fundos").update(tipo="SUPRIMENTO")


def reverter_tipo(apps, schema_editor):
    """Sem reversão: o valor antigo não é uma escolha válida do campo."""


class Migration(migrations.Migration):

    dependencies = [
        ("pagamentos", "0007_alter_processo_options"),
    ]

    operations = [
        migrations.RunPython(corrigir_tipo, reverter_tipo),
    ]
