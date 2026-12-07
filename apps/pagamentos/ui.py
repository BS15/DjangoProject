"""Especificações das listagens de processos (componente ``commons/ui/listas.py``).

Cada fila declara aqui suas colunas, ações e filtros; o template só posiciona o componente e a
view usa ``campos_ordenacao`` da mesma especificação, para que cabeçalho clicável e ordenação no
servidor nunca divirjam.
"""

from commons.ui.listas import AcaoLinha, Coluna, FiltroRapido, ListaSpec

COL_ID = Coluna("id", "#", tipo="id", ordenar_por="id")
COL_CREDOR = Coluna("credor", "Credor", ordenar_por="credor__nome")
COL_EMPENHO = Coluna("n_nota_empenho", "Empenho", ordenar_por="n_nota_empenho", chave="empenho")
COL_DATA_PAGAMENTO = Coluna("data_pagamento", "Data Pagamento", tipo="data", ordenar_por="data_pagamento")
COL_VALOR_LIQUIDO = Coluna("valor_liquido", "Valor Líquido", tipo="moeda", ordenar_por="valor_liquido")
COL_STATUS = Coluna("status", "Status", tipo="status", ordenar_por="status__opcao_status")

CONFERENCIA = ListaSpec(
    nome="conferencia",
    colunas=(
        COL_ID,
        COL_CREDOR,
        COL_EMPENHO,
        COL_DATA_PAGAMENTO,
        COL_VALOR_LIQUIDO,
        Coluna("alertas", "Alertas", tipo="template", template="pagamentos/listas/_alertas.html"),
    ),
    acoes=(AcaoLinha("Conferir", "pagamentos:conferencia_processo_detail", "bi-clipboard-check", "btn-primary"),),
    filtros_rapidos=(
        FiltroRapido("com_pendencia", "Com Pendências", "danger"),
        FiltroRapido("com_retencao", "Com Retenção", "warning"),
        FiltroRapido("com_ambos", "Ambos", "dark"),
        FiltroRapido("sem_pendencias", "Sem Pendências", "success"),
    ),
    vazio="Nenhum processo aguardando conferência.",
    nome_lote="processo_ids",
)

CONTABILIZACAO = ListaSpec(
    nome="contabilizacao",
    colunas=(COL_ID, COL_CREDOR, COL_DATA_PAGAMENTO, COL_VALOR_LIQUIDO, COL_STATUS),
    acoes=(AcaoLinha("Contabilizar", "pagamentos:contabilizacao_processo_detail", "bi-calculator", "btn-primary"),),
    vazio="Nenhum processo aguardando contabilização.",
    nome_lote="processo_ids",
)

AUTORIZACAO = ListaSpec(
    nome="autorizacao",
    colunas=(COL_ID, COL_CREDOR, COL_EMPENHO, COL_VALOR_LIQUIDO, COL_STATUS),
    acoes=(
        AcaoLinha("Detalhar", "pagamentos:process_detail", "bi-eye", "btn-outline-primary", so_com_permissao=False),
    ),
    acoes_template="pagamentos/listas/_acao_recusar_autorizacao.html",
    vazio="Nenhum processo aguardando autorização.",
    nome_lote="processos_selecionados",
)

ARQUIVADOS = ListaSpec(
    nome="arquivados",
    colunas=(
        COL_ID,
        COL_EMPENHO,
        Coluna("credor", "Credor", ordenar_por="credor__nome", classe="fw-medium"),
        Coluna("data_pagamento", "Data Pag.", tipo="data", ordenar_por="data_pagamento"),
        Coluna("valor_liquido", "Valor", tipo="moeda", ordenar_por="valor_liquido", classe="text-end pe-4"),
        Coluna("arquivo_final", "Acesso ao Processo", tipo="template", classe="text-center",
               template="pagamentos/listas/_acesso_arquivo_final.html"),
    ),
    vazio="Nenhum processo encontrado com os filtros aplicados.",
)

ARQUIVAMENTO_PENDENTES = ListaSpec(
    nome="arquivamento_pendentes",
    colunas=(
        Coluna("id", "# ID", tipo="id"),
        Coluna("n_nota_empenho", "Empenho"),
        Coluna("credor", "Credor", classe="fw-medium", truncar=40),
        Coluna("data_pagamento", "Data Pag.", tipo="data"),
        Coluna("valor_liquido", "Valor", tipo="moeda", classe="text-end pe-4"),
    ),
    acoes=(AcaoLinha("Revisar", "pagamentos:arquivar_processo_detail", "bi-search", "btn-outline-secondary shadow-sm"),),
    acoes_template="pagamentos/listas/_acao_arquivar.html",
    vazio="Nenhum processo pendente de arquivamento.",
)

CONTAS_A_PAGAR = ListaSpec(
    nome="contas_a_pagar",
    colunas=(
        COL_ID,
        Coluna("data_vencimento", "Vencimento", tipo="data", ordenar_por="data_vencimento",
               classe="fw-medium text-primary"),
        Coluna("credor", "Credor", ordenar_por="credor__nome", classe="fw-medium", truncar=35),
        Coluna("status", "Status", tipo="template", ordenar_por="status__opcao_status",
               template="pagamentos/listas/_status_contas_a_pagar.html"),
        Coluna("tipo_pagamento", "Tipo de Pagamento", ordenar_por="tipo_pagamento__tipo_pagamento"),
        Coluna("valor_liquido", "Valor Líquido", tipo="template", ordenar_por="valor_liquido",
               classe="text-end pe-4 fw-bold", template="pagamentos/listas/_valor_pendente.html"),
    ),
    acoes_template="pagamentos/listas/_acoes_contas_a_pagar.html",
    vazio="Nenhum processo pendente com os filtros selecionados.",
    nome_lote="processos_selecionados",
)
