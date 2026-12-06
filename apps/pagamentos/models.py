"""Fachada pública dos modelos do domínio de fluxo financeiro."""


from apps.pagamentos.domain_models import (
    STATUS_CONTINGENCIA,
    STATUS_PROCESSO_BLOQUEADOS_FORM,
    STATUS_PROCESSO_BLOQUEADOS_TOTAL,
    STATUS_PROCESSO_CONTAS_A_PAGAR,
    STATUS_PROCESSO_PAGOS,
    STATUS_PROCESSO_PAGOS_E_POSTERIORES,
    STATUS_PROCESSO_PRE_AUTORIZACAO,
    STATUS_PROCESSO_SOMENTE_DOCUMENTOS,
    AssinaturaEletronica,
    BoletoBancario,
    CancelamentoProcessual,
    ComprovantePagamento,
    ContaFixa,
    ContingenciaProcessual,
    DevolucaoProcessual,
    DocumentoOrcamentarioProcessual,
    DocumentoProcesso,
    FaturaMensal,
    FormasPagamento,
    GerenciadorProcesso,
    OpcoesEtiqueta,
    PendenciaProcessual,
    Processo,
    RegistroAcessoArquivoProcessual,
    ReuniaoConselhoFiscal,
    StatusOpcoesPendencia,
    StatusOpcoesProcesso,
    StatusProcesso,
    StatusReuniaoConselho,
    TiposDocumento,
    TiposPagamento,
    TiposPendencia,
    gerar_faturas_do_mes,
)

# Aliases legados para módulos ainda não migrados.
AssinaturaAutentique = AssinaturaEletronica
Contingencia = ContingenciaProcessual
Cancelamento = CancelamentoProcessual
Devolucao = DevolucaoProcessual
Pendencia = PendenciaProcessual
RegistroAcessoArquivo = RegistroAcessoArquivoProcessual
ReuniaoConselho = ReuniaoConselhoFiscal
ReuniaoConselhoStatus = StatusReuniaoConselho
StatusChoicesProcesso = StatusOpcoesProcesso
StatusChoicesPendencias = StatusOpcoesPendencia
TagChoices = OpcoesEtiqueta
FormasDePagamento = FormasPagamento
TiposDePagamento = TiposPagamento
TiposDeDocumento = TiposDocumento
TiposDePendencias = TiposPendencia
Boleto_Bancario = BoletoBancario
DocumentoOrcamentario = DocumentoOrcamentarioProcessual
ComprovanteDePagamento = ComprovantePagamento
ProcessoStatus = StatusProcesso


__all__ = [
    "STATUS_CONTINGENCIA",
    "STATUS_PROCESSO_BLOQUEADOS_FORM",
    "STATUS_PROCESSO_BLOQUEADOS_TOTAL",
    "STATUS_PROCESSO_CONTAS_A_PAGAR",
    "STATUS_PROCESSO_PAGOS",
    "STATUS_PROCESSO_PAGOS_E_POSTERIORES",
    "STATUS_PROCESSO_PRE_AUTORIZACAO",
    "STATUS_PROCESSO_SOMENTE_DOCUMENTOS",
    "AssinaturaAutentique",
    "AssinaturaEletronica",
    "BoletoBancario",
    "Boleto_Bancario",
    "Cancelamento",
    "CancelamentoProcessual",
    "ComprovanteDePagamento",
    "ComprovantePagamento",
    "ContaFixa",
    "Contingencia",
    "ContingenciaProcessual",
    "Devolucao",
    "DevolucaoProcessual",
    "DocumentoOrcamentario",
    "DocumentoOrcamentarioProcessual",
    "DocumentoProcesso",
    "FaturaMensal",
    "FormasDePagamento",
    "FormasPagamento",
    "GerenciadorProcesso",
    "OpcoesEtiqueta",
    "Pendencia",
    "PendenciaProcessual",
    "Processo",
    "ProcessoStatus",
    "RegistroAcessoArquivo",
    "RegistroAcessoArquivoProcessual",
    "ReuniaoConselho",
    "ReuniaoConselhoFiscal",
    "ReuniaoConselhoStatus",
    "StatusChoicesPendencias",
    "StatusChoicesProcesso",
    "StatusOpcoesPendencia",
    "StatusOpcoesProcesso",
    "StatusProcesso",
    "StatusReuniaoConselho",
    "TagChoices",
    "TiposDeDocumento",
    "TiposDePagamento",
    "TiposDePendencias",
    "TiposDocumento",
    "TiposPagamento",
    "TiposPendencia",
    "gerar_faturas_do_mes",
]
