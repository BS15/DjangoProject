"""Inicialização do pacote de modelos de domínio do fluxo financeiro.

Este módulo expõe os principais modelos de domínio relacionados a processos, documentos, status e catálogos do fluxo financeiro.
"""


from .catalogos import (
    FormasPagamento,
    OpcoesEtiqueta,
    StatusOpcoesPendencia,
    SubtiposPagamento,
    TiposDocumento,
    TiposPagamento,
    TiposPendencia,
)
from .contas_fixas import ContaFixa, FaturaMensal, gerar_faturas_do_mes
from .contratos import PARCELAS_DE_CONTRATO, Contrato, eh_tipo_parcelas_de_contrato
from .documentos import (
    BoletoBancario,
    ComprovantePagamento,
    DocumentoOrcamentarioProcessual,
    DocumentoProcesso,
)
from .processos import (
    ESTADOS_PROCESSO_CONTAS_A_PAGAR,
    ESTADOS_PROCESSO_PAGOS,
    ESTADOS_PROCESSO_PAGOS_E_POSTERIORES,
    ESTADOS_PROCESSO_PRE_AUTORIZACAO,
    EstadoProcesso,
    GerenciadorProcesso,
    Processo,
    ReuniaoConselhoFiscal,
    StatusReuniaoConselho,
)
from .suporte import (
    STATUS_CONTINGENCIA,
    AssinaturaEletronica,
    CancelamentoProcessual,
    ContingenciaProcessual,
    DevolucaoProcessual,
    PendenciaProcessual,
    RegistroAcessoArquivoProcessual,
)

# Aliases legados para transição incremental dos módulos de views/serviços.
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
    "PARCELAS_DE_CONTRATO",
    "STATUS_CONTINGENCIA",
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
    "Contrato",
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
    "eh_tipo_parcelas_de_contrato",
    "gerar_faturas_do_mes",
]
