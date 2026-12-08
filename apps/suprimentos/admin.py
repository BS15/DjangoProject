"""Configuração de admin de suprimentos de fundos."""

from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from .models import (
    DespesaSuprimento,
    DocumentoSuprimentoDeFundos,
    PrestacaoContasSuprimento,
    SuprimentoDeFundos,
)


class ComWorkflowAdmin(SimpleHistoryAdmin):
    """O estado só muda pelo motor de workflow: no admin ele é só leitura."""
    readonly_fields = ("estado", "workflow_versao")


admin.site.register(SuprimentoDeFundos, ComWorkflowAdmin)
admin.site.register(PrestacaoContasSuprimento, ComWorkflowAdmin)
admin.site.register(DespesaSuprimento, SimpleHistoryAdmin)
admin.site.register(DocumentoSuprimentoDeFundos, SimpleHistoryAdmin)
