"""Configuração de admin fiscal: notas fiscais, retenções de impostos e comprovantes."""

from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from .models import (
    CodigosImposto,
    DocumentoFiscal,
    DocumentoPagamentoImposto,
    RetencaoImposto,
)


@admin.register(CodigosImposto)
class CodigosImpostoAdmin(admin.ModelAdmin):
    """Admin de códigos de imposto com busca por código e filtro por ativo."""
    list_display = ('codigo', 'subtipo_pagamento', 'credor_recolhimento', 'dia_vencimento_recolhimento', 'is_active')
    search_fields = ('codigo',)
    list_filter = ('is_active', 'subtipo_pagamento')


admin.site.register(DocumentoFiscal, SimpleHistoryAdmin)
admin.site.register(DocumentoPagamentoImposto, SimpleHistoryAdmin)


@admin.register(RetencaoImposto)
class RetencaoImpostoAdmin(SimpleHistoryAdmin):
    """Retenções: o estado só muda pelo motor de workflow (workflows/retencao_imposto.yaml)."""
    list_display = ('id', 'codigo', 'valor', 'competencia', 'estado', 'processo_pagamento')
    list_filter = ('estado',)
    readonly_fields = ('estado', 'workflow_versao')
