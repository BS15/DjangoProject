"""Paineis GET de gerenciamento de reunioes do conselho."""

from django.db.models import Count
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from apps.pagamentos import fluxo
from apps.pagamentos.domain_models import Processo, ReuniaoConselho
from apps.pagamentos.forms import PendenciaForm
from apps.pagamentos.services import conselho_fiscal, risco_conselho
from apps.pagamentos.views.acesso_fluxo import pode_operar_tela, tela_de_painel
from commons.integracoes.models import ReferenciaExterna
from commons.integracoes.sistema_processos import obter_backend
from commons.shared.query_tools import resolver_parametros_ordenacao


@require_GET
@tela_de_painel("pagamentos:conselho_list", "pagamentos.pode_auditar_conselho")
def gerenciar_reunioes_view(request):
    """Exibe listagem de reunioes cadastradas do conselho fiscal."""
    ordem, direcao, order_field = resolver_parametros_ordenacao(
        request,
        campos_permitidos={
            "numero": "numero",
            "data_reuniao": "data_reuniao",
            "trimestre_referencia": "trimestre_referencia",
            "status": "status",
        },
        default_ordem="numero",
        default_direcao="desc",
    )
    reunioes = ReuniaoConselho.objects.annotate(total_processos=Count("processos_em_pauta")).order_by(order_field, "-id")
    context = {
        "reunioes": reunioes,
        "ordem": ordem,
        "direcao": direcao,
        "pode_interagir": pode_operar_tela(request.user, "pagamentos:conselho_list", "pagamentos.pode_auditar_conselho"),
    }
    return render(request, "pagamentos/gerenciar_reunioes.html", context)


@require_GET
@tela_de_painel("pagamentos:conselho_list", "pagamentos.pode_auditar_conselho")
def montar_pauta_reuniao_view(request, reuniao_id):
    """Exibe montagem de pauta de uma reuniao especifica do conselho."""
    reuniao = get_object_or_404(ReuniaoConselho, id=reuniao_id)

    processos_na_pauta = reuniao.processos_em_pauta.all().order_by("data_pagamento")
    processos_elegiveis = Processo.objects.filter(
        estado__in=fluxo.origens("aprovar_conselho"),
        reuniao_conselho__isnull=True,
    ).order_by("data_pagamento")

    context = {
        "reuniao": reuniao,
        "processos_na_pauta": processos_na_pauta,
        "processos_elegiveis": processos_elegiveis,
        "pode_interagir": pode_operar_tela(request.user, "pagamentos:conselho_list", "pagamentos.pode_auditar_conselho"),
    }
    return render(request, "pagamentos/montar_pauta_conselho.html", context)


@require_GET
@tela_de_painel("pagamentos:conselho_list", "pagamentos.pode_auditar_conselho")
def analise_reuniao_view(request, reuniao_id):
    """Exibe painel de analise dos processos da pauta da reuniao."""
    reuniao = get_object_or_404(ReuniaoConselho, id=reuniao_id)
    processos_na_pauta = list(reuniao.processos_em_pauta.all().order_by("data_pagamento"))
    analises = {a.processo_id: a for a in reuniao.analises.select_related("relator__usuario")}
    for processo in processos_na_pauta:
        processo.analise_conselho = analises.get(processo.pk)
    # Painel por risco: maior pontuação primeiro (no modo integral, só ordena e destaca).
    processos_na_pauta.sort(key=lambda p: -(p.analise_conselho.pontuacao_risco if p.analise_conselho else 0))
    ativa = reuniao.status in conselho_fiscal.REUNIAO_ATIVA
    pendencias = conselho_fiscal.pendencias_para_concluir(reuniao) if ativa else []
    context = {
        "reuniao": reuniao,
        "processos": processos_na_pauta,
        "pendencia_form": PendenciaForm(),
        "pode_interagir": True,
        "pode_presidir": conselho_fiscal.pode_presidir(request.user) and ativa,
        "carga": conselho_fiscal.carga_por_relator(reuniao) if analises else [],
        "membros_distribuicao": conselho_fiscal.membros_da_distribuicao(reuniao),
        "fora_da_pauta": conselho_fiscal.fora_da_pauta(reuniao).count(),
        "pendencias_conclusao": pendencias,
        # O parecer aprova em lote: só a deliberação pode faltar.
        "pendencias_parecer": [p for p in pendencias if "aguardam a deliberação" not in p],
        "criterios": ReuniaoConselho.CRITERIO_CHOICES,
        "modo_revisao": risco_conselho.modo(),
        "fora_da_amostra": sum(1 for a in analises.values() if not a.selecionada),
        "sistema_processos_ativo": obter_backend().ativo,
        "parecer_externo": ReferenciaExterna.do_objeto(reuniao, tipo=ReferenciaExterna.PARECER).first(),
    }
    return render(request, "pagamentos/analise_reuniao.html", context)


__all__ = ["analise_reuniao_view", "gerenciar_reunioes_view", "montar_pauta_reuniao_view"]
