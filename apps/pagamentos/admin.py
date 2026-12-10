"""Configuração de admin do fluxo de pagamento: Processo, Pendência, Devolução e catálogos."""

from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from .models import (
    AssinaturaEletronica,
    BoletoBancario,
    ContingenciaProcessual,
    DevolucaoProcessual,
    DocumentoOrcamentarioProcessual,
    DocumentoProcesso,
    FormasPagamento,
    OpcoesEtiqueta,
    PendenciaProcessual,
    Processo,
    RegistroAcessoArquivoProcessual,
    ReuniaoConselhoFiscal,
    StatusOpcoesPendencia,
    SubtiposPagamento,
    TiposDocumento,
    TiposPagamento,
    TiposPendencia,
)


@admin.register(OpcoesEtiqueta)
class TagChoicesAdmin(admin.ModelAdmin):
    """Admin de etiquetas de classificação de processo."""
    list_display = ('opcao_etiqueta', 'ativo')
    search_fields = ('opcao_etiqueta',)
    list_filter = ('ativo',)


@admin.register(FormasPagamento)
class FormasDePagamentoAdmin(admin.ModelAdmin):
    """Admin de formas de pagamento."""
    list_display = ('forma_pagamento', 'ativo')
    search_fields = ('forma_pagamento',)
    list_filter = ('ativo',)


@admin.register(TiposPagamento)
class TiposDePagamentoAdmin(admin.ModelAdmin):
    """Admin de tipos de pagamento."""
    list_display = ('tipo_pagamento', 'ativo')
    search_fields = ('tipo_pagamento',)
    list_filter = ('ativo',)


@admin.register(SubtiposPagamento)
class SubtiposPagamentoAdmin(admin.ModelAdmin):
    """Admin de subtipos de pagamento."""
    list_display = ('subtipo_pagamento', 'tipo_pagamento', 'ativo')
    search_fields = ('subtipo_pagamento', 'tipo_pagamento__tipo_pagamento')
    list_filter = ('tipo_pagamento', 'ativo')


@admin.register(TiposDocumento)
class TiposDeDocumentoAdmin(admin.ModelAdmin):
    """Admin de tipos de documento."""
    list_display = ('tipo_documento', 'tipo_pagamento', 'subtipo_pagamento', 'ativo')
    search_fields = ('tipo_documento',)
    list_filter = ('tipo_pagamento', 'ativo')


@admin.register(Processo)
class ProcessoAdmin(SimpleHistoryAdmin):
    """Admin principal do processo com trilha histórica."""
    list_display = ('id', 'n_nota_empenho', 'credor', 'data_empenho', 'estado')
    search_fields = ('documentos_orcamentarios__numero_nota_empenho', 'credor__nome')
    list_filter = ('estado', 'tipo_pagamento', 'forma_pagamento')
    # Estado só muda por transição do workflow (papel, guardas, trilha).
    readonly_fields = ('estado', 'workflow_versao', 'destino_autorizado', 'destino_autorizado_em')


@admin.register(ReuniaoConselhoFiscal)
class ReuniaoConselhoAdmin(admin.ModelAdmin):
    """Admin de reuniões do conselho fiscal."""
    list_display = ('numero', 'trimestre_referencia', 'data_reuniao', 'status')
    list_filter = ('status',)
    ordering = ('-numero',)


admin.site.register(BoletoBancario, SimpleHistoryAdmin)
admin.site.register(DocumentoProcesso, SimpleHistoryAdmin)
admin.site.register(DocumentoOrcamentarioProcessual, SimpleHistoryAdmin)
admin.site.register(PendenciaProcessual, SimpleHistoryAdmin)
admin.site.register(StatusOpcoesPendencia)
admin.site.register(TiposPendencia)
admin.site.register(DevolucaoProcessual, SimpleHistoryAdmin)
admin.site.register(AssinaturaEletronica, SimpleHistoryAdmin)


@admin.register(RegistroAcessoArquivoProcessual)
class RegistroAcessoArquivoProcessualAdmin(admin.ModelAdmin):
    """Registro de auditoria: só leitura no admin (sem inclusão, edição ou exclusão)."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

admin.site.register(ContingenciaProcessual)
