"""Todo recebimento (DevolucaoProcessual) pertence a um valor a receber.

Ambiente de desenvolvimento (clean slate): devoluções antigas sem valor a receber são descartadas.
"""

import django.db.models.deletion
from django.db import migrations, models


def descartar_devolucoes_sem_valor(apps, schema_editor):
    apps.get_model("pagamentos", "DevolucaoProcessual").objects.filter(valor_a_receber__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("pagamentos", "0004_contingenciaprocessual_valor_a_receber_and_more"),
        ("valores_receber", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(descartar_devolucoes_sem_valor, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="devolucaoprocessual",
            name="valor_a_receber",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT, related_name="recebimentos",
                to="valores_receber.valorareceber", verbose_name="Valor a receber",
            ),
        ),
    ]
