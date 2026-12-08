"""Admin dos valores a receber (somente leitura do estado: muda só pelo motor)."""

from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from apps.valores_receber.models import ValorAReceber


@admin.register(ValorAReceber)
class ValorAReceberAdmin(SimpleHistoryAdmin):
    list_display = ("id", "motivo", "natureza", "tipo_devedor", "devedor", "valor", "estado", "processo_origem")
    list_filter = ("natureza", "tipo_devedor", "motivo", "estado")
    readonly_fields = ("estado", "workflow_versao")
