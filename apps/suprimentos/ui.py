"""Especificações das listagens de suprimentos (componente ``commons/ui/listas.py``)."""

from commons.ui.listas import AcaoLinha, Coluna, ListaSpec

SUPRIMENTOS = ListaSpec(
    nome="suprimentos",
    colunas=(
        Coluna("id", "# ID", tipo="id", ordenar_por="id"),
        Coluna("suprido.nome", "Suprido(a)", ordenar_por="suprido__nome", chave="suprido", classe="fw-medium",
               truncar=30),
        Coluna("lotacao", "Lotação", ordenar_por="lotacao", truncar=20),
        Coluna("inicio_periodo", "Período", tipo="template", ordenar_por="inicio_periodo", chave="periodo",
               classe="small text-muted fw-medium", template="suprimentos/listas/_periodo.html"),
        Coluna("valor_liquido", "Liberado", tipo="moeda", ordenar_por="valor_liquido", classe="text-end pe-3 text-primary"),
        Coluna("valor_gasto", "Gasto", tipo="moeda", ordenar_por="valor_gasto", classe="text-end pe-3 text-danger"),
        Coluna("status", "Status", tipo="status", ordenar_por="status__status_choice", classe="text-center"),
    ),
    acoes=(AcaoLinha("Visualizar", "suprimentos:suprimento_detail", "bi-eye", "btn-outline-primary"),),
    vazio="Nenhum suprimento encontrado.",
)
