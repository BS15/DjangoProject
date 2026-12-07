"""Helpers de construção de dados para painéis de pagamento e ações em lote."""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count
from django.shortcuts import redirect

from apps.pagamentos import fluxo
from apps.pagamentos.domain_models import Boleto_Bancario, Processo
from apps.pagamentos.services.acoes_lote import (
    executar_transicao_em_lote,
    obter_processos_elegiveis,
)
from commons.shared.text_tools import ids_inteiros
from commons.workflow.api import get_workflow


def _obter_estatisticas_boletos(processo):
    """Retorna estatísticas de boletos e códigos de barras de um processo."""
    boleto_docs_qs = Boleto_Bancario.objects.select_related("tipo").filter(
        processo=processo,
        tipo__tipo_documento__icontains="boleto"
    )
    boleto_barcodes_list = [doc.codigo_barras for doc in boleto_docs_qs if doc.codigo_barras]
    return {
        "boleto_docs_count": boleto_docs_qs.count(),
        "boleto_barcodes_list": boleto_barcodes_list,
        "boleto_barcodes_count": len(boleto_barcodes_list),
    }


def _estados_agrupados(queryset):
    """Totais por estado, na ordem do fluxo, com o rótulo da definição do workflow."""
    estados = get_workflow(Processo).definicao.estados
    totais = dict(queryset.values_list("estado").annotate(total=Count("id")))
    return [
        {"estado": codigo, "rotulo": estado.rotulo, "total": totais[codigo]}
        for codigo, estado in estados.items() if codigo in totais
    ]


def _gerar_agrupamentos_contas_a_pagar(queryset):
    """Gera agregacoes dos filtros laterais da UI de contas a pagar."""
    return {
        # A data de pagamento só é definida ao vincular o comprovante; antes disso agrupa-se pelo vencimento.
        "datas_agrupadas": queryset.values("data_vencimento").annotate(total=Count("id")).order_by("data_vencimento"),
        "formas_agrupadas": queryset.values(
            "forma_pagamento__id", "forma_pagamento__forma_pagamento"
        ).annotate(total=Count("id")).order_by("forma_pagamento__forma_pagamento"),
        "statuses_agrupados": _estados_agrupados(queryset),
        "contas_agrupadas": queryset.values(
            "conta__id",
            "conta__banco",
            "conta__agencia",
            "conta__conta",
            "conta__titular__nome",
        ).annotate(total=Count("id")).order_by("conta__titular__nome", "conta__banco", "conta__agencia"),
    }


def _aplicar_filtros_contas_a_pagar(queryset, params):
    """Aplica os filtros manuais de contas a pagar com base nos parametros GET."""
    qs = queryset

    status = params.get("status")
    data = params.get("data")
    forma = params.get("forma")
    conta = params.get("conta")

    if status:
        qs = qs.filter(estado=status)

    if data:
        qs = qs.filter(data_vencimento__isnull=True) if data == "sem_data" else qs.filter(data_vencimento=data)

    if forma:
        if forma == "sem_forma":
            qs = qs.filter(forma_pagamento__isnull=True)
        elif forma.isdigit():
            qs = qs.filter(forma_pagamento__id=int(forma))

    if conta:
        if conta == "sem_conta":
            qs = qs.filter(conta__isnull=True)
        elif conta.isdigit():
            qs = qs.filter(conta__id=int(conta))

    return qs


def _build_detalhes_pagamento(processos):
    """Monta os detalhes operacionais de pagamento e consolida totais por forma.

    Classifica cada processo conforme os dados necessários para pagamento
    eletrônico, como código de barras, PIX, transferência ou remessa, e soma
    os valores líquidos por forma de pagamento.
    """
    detalhes = []
    totais = {}
    for p in processos:
        forma = p.forma_pagamento.forma_pagamento.lower() if p.forma_pagamento else ""
        forma_nome = p.forma_pagamento.forma_pagamento if p.forma_pagamento else "N/A"
        tipo = p.tipo_pagamento.tipo_pagamento.upper() if p.tipo_pagamento else ""

        if tipo == "GERENCIADOR/BOLETO BANCÁRIO" or "boleto" in forma or "gerenciador" in forma:
            estatisticas_boletos = _obter_estatisticas_boletos(p)
            dados_pagamento = {
                "tipo": "codigo_barras",
                "codigos_barras": estatisticas_boletos["boleto_barcodes_list"],
            }
        elif "pix" in forma:
            dados_pagamento = {
                "tipo": "pix",
                "chave_pix": (p.credor.chave_pix if p.credor and p.credor.chave_pix else ""),
            }
        elif "transfer" in forma or "ted" in forma:
            credor_conta = p.credor.conta if p.credor else None
            dados_pagamento = {
                "tipo": "transferencia",
                "banco": credor_conta.banco if credor_conta else "",
                "agencia": credor_conta.agencia if credor_conta else "",
                "conta": credor_conta.conta if credor_conta else "",
            }
        else:
            dados_pagamento = {"tipo": "remessa"}

        detalhes.append({"processo": p, "dados_pagamento": dados_pagamento})
        valor = p.valor_liquido or 0
        totais[forma_nome] = totais.get(forma_nome, 0) + valor
    return detalhes, totais


def _consolidar_totais_pagamento(totais_a_pagar, totais_lancados):
    """Consolida totais por forma de pagamento e calcula somatorios gerais."""
    totais = {}
    for origem in (totais_a_pagar, totais_lancados):
        for forma, valor in origem.items():
            totais[forma] = totais.get(forma, 0) + valor

    total_a_pagar = sum(totais_a_pagar.values())
    total_lancados = sum(totais_lancados.values())
    total_geral = total_a_pagar + total_lancados

    return {
        "totais": totais,
        "total_a_pagar": total_a_pagar,
        "total_lancados": total_lancados,
        "total_geral": total_geral,
    }


def _executar_transicao_em_lote(ids, transicao, usuario, queryset_base=None):
    """Executa a transição do workflow em cada processo elegível (papel, guardas, efeitos e trilha)."""
    return executar_transicao_em_lote(ids, transicao, usuario, queryset_base=queryset_base)


def _processar_acao_lote(
    request,
    *,
    param_name,
    transicao,
    msg_sucesso,
    msg_vazio,
    redirect_to,
    msg_sem_elegiveis=None,
    msg_ignorados=None,
):
    """Executa a transição em lote nos processos que estão num estado de origem dela.

    Comunica, por mensagens, tanto os itens processados quanto os ignorados. Nas mensagens,
    ``{status_origem_esperado}`` é o rótulo do(s) estado(s) de origem da transição.
    """
    # Origens pela ação (``acao:`` da transição), em todas as versões carregadas.
    origens_acao = fluxo.origens(transicao)
    if not origens_acao:
        messages.error(request, f"A ação '{transicao}' não está configurada no fluxo de processos desta instalação.")
        return redirect("pagamentos:home_detail")
    status_origem_esperado = fluxo.rotulos_estados(origens_acao)
    selecionados = request.POST.getlist(param_name)
    if not selecionados:
        valor_unico = request.POST.get(param_name)
        selecionados = [valor_unico] if valor_unico else []

    selecionados = ids_inteiros(selecionados)
    if not selecionados:
        messages.warning(request, msg_vazio)
        return redirect(redirect_to)

    elegiveis = obter_processos_elegiveis(ids=selecionados, transicao=transicao)
    count_elegiveis = elegiveis.count()
    count_ignorados = len(selecionados) - count_elegiveis

    if count_elegiveis > 0:
        try:
            _executar_transicao_em_lote(
                selecionados,
                transicao,
                usuario=request.user,
                queryset_base=elegiveis,
            )
        except ValidationError as exc:
            # Lote é atômico: a recusa de um processo pelo motor desfaz todo o lote.
            messages.error(request, "Nenhum processo foi atualizado. " + " ".join(exc.messages))
            return redirect(redirect_to)
        messages.success(request, msg_sucesso.format(count=count_elegiveis, processo_id=selecionados[0]))
    else:
        messages.error(
            request,
            (msg_sem_elegiveis or "Ação negada: nenhum processo elegível para transição de status.").format(
                status_origem_esperado=status_origem_esperado,
                count=0,
                processo_id=selecionados[0],
            ),
        )

    if count_ignorados > 0:
        messages.warning(
            request,
            (msg_ignorados or "{count} processo(s) ignorado(s) por estarem em outro estágio do fluxo.").format(
                count=count_ignorados,
                status_origem_esperado=status_origem_esperado,
            ),
        )

    return redirect(redirect_to)


__all__ = [
    "_aplicar_filtros_contas_a_pagar",
    "_build_detalhes_pagamento",
    "_consolidar_totais_pagamento",
    "_executar_transicao_em_lote",
    "_gerar_agrupamentos_contas_a_pagar",
    "_obter_estatisticas_boletos",
    "_processar_acao_lote",
]
