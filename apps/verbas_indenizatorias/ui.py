"""Especificações das listagens de verbas (componente ``commons/ui/listas.py``).

Diárias, jetons, reembolsos e auxílios compartilham a mesma estrutura: seleção em lote para agrupar
verbas revisadas num processo de pagamento, status, beneficiário, valor e o processo gerado.
Só a coluna descritiva e a ação de gestão mudam.
"""

from commons.ui.listas import AcaoLinha, Bloqueio, Coluna, ListaSpec

AGUARDANDO_REVISAO = Bloqueio("bi-hourglass-split", "Aguardando revisão de contas a pagar")
JA_AGRUPADA = Bloqueio("bi-lock", "Já agrupado")


def bloqueio_agrupamento(verba):
    """Só verbas revisadas e ainda sem processo podem ser agrupadas para pagamento."""
    if verba.processo_id:
        return JA_AGRUPADA
    status = getattr(verba, "status", None)
    if status is None or (status.status_choice or "").upper() != "REVISADA":
        return AGUARDANDO_REVISAO
    return None


COL_NUMERO = Coluna("numero_sequencial", "Nº Seq.", ordenar_por="numero_sequencial", classe="fw-bold")
COL_STATUS = Coluna("status", "Status", tipo="status", ordenar_por="status__status_choice", vazio="Em Aberto")
COL_VALOR = Coluna("valor_total", "Valor Total", tipo="moeda", ordenar_por="valor_total", classe="text-success")
COL_TRECHO = Coluna("data_saida", "Trecho / Data", tipo="template", ordenar_por="data_saida",
                    template="verbas/listas/_trecho.html")
COL_PROCESSO = Coluna("processo", "Processo", tipo="template", ordenar_por="processo__id", classe="text-center",
                      template="verbas/listas/_processo.html")


def _beneficiario(rotulo):
    return Coluna("beneficiario.nome", rotulo, ordenar_por="beneficiario__nome", chave="beneficiario", vazio="---")


def _spec(nome, descricao, acao, vazio, beneficiario="Beneficiário", numero=COL_NUMERO, acoes_template=""):
    return ListaSpec(
        nome=nome,
        colunas=(numero, COL_STATUS, _beneficiario(beneficiario), *descricao, COL_VALOR, COL_PROCESSO),
        acoes=(acao,),
        acoes_template=acoes_template,
        vazio=vazio,
        nome_lote="verbas_selecionadas",
        bloqueio_lote=bloqueio_agrupamento,
    )


JETONS = _spec(
    "jetons",
    (Coluna("reuniao", "Sessão / Referência", ordenar_por="reuniao"),),
    AcaoLinha("Gerenciar", "verbas_indenizatorias:jeton_detail", "bi-gear", "btn-outline-primary py-0"),
    "Nenhum jeton encontrado.",
    beneficiario="Conselheiro(a)",
)

REEMBOLSOS = _spec(
    "reembolsos",
    (
        COL_TRECHO,
        Coluna("distancia_km", "Cálculo (KM x R$)", tipo="template", template="verbas/listas/_calculo_reembolso.html"),
    ),
    AcaoLinha("Editar", "verbas_indenizatorias:reembolso_edit", "bi-gear", "btn-outline-primary py-0"),
    "Nenhum reembolso encontrado.",
)

AUXILIOS = _spec(
    "auxilios",
    (Coluna("objetivo", "Motivo / Evento", ordenar_por="objetivo", vazio="Não informado"),),
    AcaoLinha("Editar", "verbas_indenizatorias:auxilio_edit", "bi-gear", "btn-outline-primary py-0"),
    "Nenhum auxílio encontrado.",
)

DIARIAS = _spec(
    "diarias",
    (COL_TRECHO,),
    AcaoLinha("Gerenciar", "verbas_indenizatorias:diaria_detail", "bi-gear", "btn-outline-primary py-0"),
    "Nenhuma diária encontrada.",
    numero=Coluna("numero_siscac", "Nº SISCAC", ordenar_por="numero_siscac", classe="fw-bold"),
    acoes_template="verbas/listas/_acao_vincular_diaria.html",
)
