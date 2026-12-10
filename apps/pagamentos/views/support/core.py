"""Views centrais de suporte: página inicial e detalhe de processo."""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Max
from django.shortcuts import get_object_or_404, redirect, render

from apps.pagamentos import fluxo
from apps.pagamentos.domain_models import Processo
from apps.pagamentos.filters import ProcessoFilter
from apps.pagamentos.views.acesso_fluxo import exige_ver_processos, pode_ver_processos
from apps.pagamentos.views.fluxo_generico import acoes_do_usuario
from apps.pagamentos.views.pre_payment.helpers import regras_edicao_processo
from apps.retencoes.models import DocumentoFiscal, RetencaoImposto
from commons.shared.query_tools import resolver_parametros_ordenacao

# Cabeçalhos ordenáveis de pagamentos/home.html (data-campo -> campo do ORM).
CAMPOS_ORDENACAO_HOME = {
    "id": "id",
    "credor": "credor__nome",
    "data_empenho": "data_empenho_ordem",
    "status": "estado",
    "tipo_pagamento": "tipo_pagamento__tipo_pagamento",
    "valor_liquido": "valor_liquido",
}


def _destino_sem_processos(user):
    """Tela de entrada de quem não vê processos e só tem acesso pelo vínculo do credor.

    Suprido → seus suprimentos; beneficiário de diária → suas prestações de contas; demais → suas
    diárias (qualquer funcionário solicita diária).
    """
    from apps.suprimentos.models import SuprimentoDeFundos
    from apps.verbas_indenizatorias.models import Diaria

    if SuprimentoDeFundos.objects.filter(suprido__usuario=user).exists():
        return "suprimentos:suprimentos_list"
    if Diaria.objects.filter(beneficiario__usuario=user).exists():
        return "verbas_indenizatorias:minha_prestacao_list"
    # Qualquer funcionário pode solicitar diária: é a tela de entrada de quem não tem outro papel.
    return "verbas_indenizatorias:minhas_diarias_list"


@login_required
def home_page(request):
    """Painel principal com listagem filtrada de processos.

    Quem não vê processos (servidor que é só suprido ou beneficiário) é levado à sua própria área,
    em vez de um 403 logo após o login (BUG-070).
    """
    if not pode_ver_processos(request.user):
        destino = _destino_sem_processos(request.user)
        if destino:
            return redirect(destino)
        raise PermissionDenied
    ordem, direcao, order_field = resolver_parametros_ordenacao(request, CAMPOS_ORDENACAO_HOME)
    queryset = (
        Processo.objects.select_related("credor", "tipo_pagamento")
        .annotate(data_empenho_ordem=Max("documentos_orcamentarios__data_empenho"))
        .order_by(order_field, "-id")
    )
    meu_filtro = ProcessoFilter(request.GET, queryset=queryset)
    return render(request, "pagamentos/home.html", {
        "meu_filtro": meu_filtro,
        "lista_processos": meu_filtro.qs,
        "ordem": ordem,
        "direcao": direcao,
    })


def _montar_spokes_hub(user, processo):
    """Decide quais spokes o Hub oferece, conforme permissão do usuário e status do processo."""
    regras = regras_edicao_processo(processo)
    pode_editar = user.has_perm("pagamentos.pode_editar_processos_pagamento")
    pode_operar = user.has_perm("pagamentos.operador_contas_a_pagar")
    edicao_liberada = pode_editar and not regras["bloqueado"] and not regras["verbas"]
    edicao_completa = edicao_liberada and not regras["somente_documentos"]
    # "Cancelar" aparece só quando o fluxo oferece a ação a partir do estado atual.
    cancelavel = fluxo.acao_disponivel(processo, "cancelar")
    return {
        "capa": edicao_completa,
        "documentos": edicao_liberada,
        "pendencias": edicao_completa,
        "fiscais": edicao_completa,
        "verbas": pode_editar and regras["verbas"],
        "contingencia": pode_operar,
        "cancelar": cancelavel and (pode_operar or fluxo.usuario_pode(user, "cancelar", processo)),
        "regras": regras,
        "pode_editar": pode_editar,
    }


@exige_ver_processos
def process_detail_view(request, pk):
    """Hub do processo: estado consolidado e cartões das spokes permitidas ao usuário."""
    processo = get_object_or_404(
        Processo.objects.select_related("credor", "tipo_pagamento"), id=pk
    )
    documentos_qs = processo.documentos.select_related("tipo").all().order_by("ordem", "id")
    pendencias_qs = processo.pendencias.select_related("tipo", "status").all().order_by("id")
    liquidacoes_qs = DocumentoFiscal.objects.select_related("nome_emitente").filter(
        processo=processo
    ).order_by("-data_emissao", "-id")
    retencoes_qs = RetencaoImposto.objects.select_related(
        "nota_fiscal",
        "codigo",
        "beneficiario",
    ).filter(nota_fiscal__processo=processo).order_by("-data_pagamento", "-id")

    documentos_page = Paginator(documentos_qs, 8).get_page(request.GET.get("docs_page"))
    pendencias_page = Paginator(pendencias_qs, 8).get_page(request.GET.get("pend_page"))
    liquidacoes_page = Paginator(liquidacoes_qs, 8).get_page(request.GET.get("liq_page"))
    retencoes_page = Paginator(retencoes_qs, 8).get_page(request.GET.get("ret_page"))

    from apps.pagamentos.integracao_sistema_processos import referencia_principal
    from commons.integracoes.fila import envios_do_objeto

    return render(request, "pagamentos/process_detail.html", {
        "processo": processo,
        "referencia_externa": referencia_principal(processo),
        "envio_registro_pendente": envios_do_objeto(processo).filter(evento="registro")
        .exclude(situacao__in=["enviado", "desistido"]).exists(),
        "spokes": _montar_spokes_hub(request.user, processo),
        "notas_nao_atestadas": liquidacoes_qs.filter(atestada=False).count(),
        "pendencias_abertas": pendencias_qs.filter(status__opcao_status__iexact="A RESOLVER").count(),
        "documentos_page": documentos_page,
        "pendencias_page": pendencias_page,
        "liquidacoes_page": liquidacoes_page,
        "retencoes_page": retencoes_page,
        # pagamentos.md §9: ação "avancar_para_pagamento" a partir do estado atual (BUG-056).
        "pode_avancar_para_pagamento": (
            fluxo.acao_disponivel(processo, "avancar_para_pagamento")
            and (request.user.has_perm("pagamentos.operador_contas_a_pagar")
                 or fluxo.usuario_pode(request.user, "avancar_para_pagamento", processo))
        ),
        # Transições do fluxo configurado que o usuário pode acionar agora (Hub genérico).
        "acoes_fluxo": acoes_do_usuario(processo, request.user),
    })


__all__ = ["home_page", "process_detail_view"]
