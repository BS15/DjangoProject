"""Fachada pública dos modelos do domínio de fluxo financeiro."""


from apps.pagamentos.domain_models import (
    ESTADOS_PROCESSO_CONTAS_A_PAGAR,
    ESTADOS_PROCESSO_PAGOS,
    ESTADOS_PROCESSO_PAGOS_E_POSTERIORES,
    ESTADOS_PROCESSO_PRE_AUTORIZACAO,
    STATUS_CONTINGENCIA,
    AnaliseConselho,
    AssinaturaEletronica,
    BoletoBancario,
    CancelamentoProcessual,
    ComprovantePagamento,
    ContaFixa,
    ContingenciaProcessual,
    DevolucaoProcessual,
    DocumentoOrcamentarioProcessual,
    DocumentoProcesso,
    EstadoProcesso,
    FaturaMensal,
    FormasPagamento,
    GerenciadorProcesso,
    MembroConselhoFiscal,
    OpcoesEtiqueta,
    PendenciaProcessual,
    Processo,
    RegistroAcessoArquivoProcessual,
    ReuniaoConselhoFiscal,
    StatusOpcoesPendencia,
    StatusReuniaoConselho,
    SubtiposPagamento,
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
StatusChoicesPendencias = StatusOpcoesPendencia
TagChoices = OpcoesEtiqueta
FormasDePagamento = FormasPagamento
TiposDePagamento = TiposPagamento
SubtiposDePagamento = SubtiposPagamento
TiposDeDocumento = TiposDocumento
TiposDePendencias = TiposPendencia
Boleto_Bancario = BoletoBancario
DocumentoOrcamentario = DocumentoOrcamentarioProcessual
ComprovanteDePagamento = ComprovantePagamento


__all__ = [
    "ESTADOS_PROCESSO_CONTAS_A_PAGAR",
    "ESTADOS_PROCESSO_PAGOS",
    "ESTADOS_PROCESSO_PAGOS_E_POSTERIORES",
    "ESTADOS_PROCESSO_PRE_AUTORIZACAO",
    "STATUS_CONTINGENCIA",
    "AnaliseConselho",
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
    "EstadoProcesso",
    "FaturaMensal",
    "FormasDePagamento",
    "FormasPagamento",
    "GerenciadorProcesso",
    "MembroConselhoFiscal",
    "OpcoesEtiqueta",
    "Pendencia",
    "PendenciaProcessual",
    "Processo",
    "RegistroAcessoArquivo",
    "RegistroAcessoArquivoProcessual",
    "ReuniaoConselho",
    "ReuniaoConselhoFiscal",
    "ReuniaoConselhoStatus",
    "StatusChoicesPendencias",
    "StatusOpcoesPendencia",
    "StatusReuniaoConselho",
    "SubtiposDePagamento",
    "SubtiposPagamento",
    "TagChoices",
    "TiposDeDocumento",
    "TiposDePagamento",
    "TiposDePendencias",
    "TiposDocumento",
    "TiposPagamento",
    "TiposPendencia",
    "gerar_faturas_do_mes",
]
