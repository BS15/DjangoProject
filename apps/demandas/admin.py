"""Admin da caixa de entrada (somente leitura do estado: muda só pelo motor)."""

from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from apps.demandas.models import Demanda, DocumentoDemanda


class DocumentoDemandaInline(admin.TabularInline):
    model = DocumentoDemanda
    extra = 0
    readonly_fields = ("hash_sha256", "rodada", "documento_processo", "enviado_em")


@admin.register(Demanda)
class DemandaAdmin(SimpleHistoryAdmin):
    list_display = ("id", "assunto", "origem", "remetente_nome", "credor", "estado", "processo", "recebida_em")
    list_filter = ("origem", "estado")
    readonly_fields = ("estado", "workflow_versao", "processo", "juntada")
    inlines = [DocumentoDemandaInline]
