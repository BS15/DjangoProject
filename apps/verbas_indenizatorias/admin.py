"""Configuração de admin de verbas indenizatórias: Diária, Reembolso, Jeton e Auxílio."""

from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from .models import (
    AuxilioRepresentacao,
    ContingenciaDiaria,
    Diaria,
    DocumentoAuxilio,
    DocumentoComprovacao,
    DocumentoDiaria,
    DocumentoJeton,
    DocumentoReembolso,
    Jeton,
    MeiosDeTransporte,
    PrestacaoContasDiaria,
    ReembolsoCombustivel,
    Tabela_Valores_Unitarios_Verbas_Indenizatorias,
    TiposDeVerbasIndenizatorias,
)


@admin.register(MeiosDeTransporte)
class MeiosDeTransporteAdmin(admin.ModelAdmin):
    """Admin de meios de transporte usados em diárias."""
    list_display = ('meio_de_transporte', 'gera_reembolso_combustivel', 'is_active')
    search_fields = ('meio_de_transporte',)
    list_filter = ('is_active', 'gera_reembolso_combustivel')


class ComWorkflowAdmin(SimpleHistoryAdmin):
    """O estado só muda pelo motor de workflow: no admin ele é só leitura."""
    readonly_fields = ("estado", "workflow_versao")


admin.site.register(TiposDeVerbasIndenizatorias)
admin.site.register(Tabela_Valores_Unitarios_Verbas_Indenizatorias)
admin.site.register(Diaria, ComWorkflowAdmin)
admin.site.register(DocumentoDiaria, SimpleHistoryAdmin)
admin.site.register(PrestacaoContasDiaria, ComWorkflowAdmin)
admin.site.register(DocumentoComprovacao, SimpleHistoryAdmin)
admin.site.register(ReembolsoCombustivel, ComWorkflowAdmin)
admin.site.register(DocumentoReembolso, SimpleHistoryAdmin)
admin.site.register(Jeton, ComWorkflowAdmin)
admin.site.register(DocumentoJeton, SimpleHistoryAdmin)
admin.site.register(AuxilioRepresentacao, ComWorkflowAdmin)
admin.site.register(DocumentoAuxilio, SimpleHistoryAdmin)
admin.site.register(ContingenciaDiaria, SimpleHistoryAdmin)
