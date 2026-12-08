from django.conf import settings
from django.contrib.auth.decorators import login_required, permission_required
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET

from apps.pagamentos.views.shared import render_filtered_list
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.filters import DiariaFilter
from apps.verbas_indenizatorias.forms import (
    ComprovanteDiariaFormSet,
    DiariaComSolicitacaoAssinadaForm,
    DiariaForm,
    diarias_elegiveis_para_reembolso,
    formset_novos_trechos,
)
from apps.verbas_indenizatorias.models import Diaria, PrestacaoContasDiaria
from apps.verbas_indenizatorias.services.autorizacao_diarias import (
    listar_diarias_pendentes_para_proponente,
)
from apps.verbas_indenizatorias.services.vinculos_diaria import (
    processos_vinculaveis_para_diaria,
)
from apps.verbas_indenizatorias.ui import DIARIAS
from commons.shared.query_tools import resolver_parametros_ordenacao

from ..shared.registry import _get_tipos_documento_verbas
from .access import (
    _e_backoffice_de_diarias,
    _pode_acessar_prestacao,
    _pode_editar_solicitacao,
    _pode_gerenciar_vinculo_diaria,
    _pode_ver_diaria,
)

PRESTACAO_REVIEW_QUEUE_KEY = 'prestacoes_review_queue'


def _obter_prestacao_sem_criar(diaria):
    try:
        return diaria.prestacao_contas
    except PrestacaoContasDiaria.DoesNotExist:
        return None


def _processos_vinculaveis_queryset():
    return processos_vinculaveis_para_diaria().select_related("credor").order_by("-id")


@require_GET
@permission_required("verbas_indenizatorias.pode_visualizar_verbas", raise_exception=True)
def diarias_list_view(request):
    queryset = Diaria.objects.select_related("beneficiario", "processo").order_by("-id")
    extra_context = {"spec": DIARIAS}
    if _pode_gerenciar_vinculo_diaria(request.user):
        extra_context["processos_vinculaveis"] = _processos_vinculaveis_queryset()

    return render_filtered_list(
        request,
        queryset=queryset,
        filter_class=DiariaFilter,
        template_name='verbas/diarias_list.html',
        items_key='diarias',
        filter_key='filter',
        extra_context=extra_context,
        sort_fields=DIARIAS.campos_ordenacao,
        default_ordem='numero_siscac',
        default_direcao='desc',
        tie_breaker='-id',
    )


@require_GET
@login_required
def add_diaria_view(request):
    """Qualquer funcionário solicita diária; ela segue para o proponente indicado."""
    return render(
        request,
        'verbas/add_diaria.html',
        {
            'form': DiariaForm(),
            'form_action_url': 'verbas_indenizatorias:add_diaria_action',
            'modo_solicitacao_assinada': False,
        },
    )


@require_GET
@permission_required("verbas_indenizatorias.pode_criar_diarias", raise_exception=True)
def add_diaria_assinada_view(request):
    return render(
        request,
        'verbas/add_diaria.html',
        {
            'form': DiariaComSolicitacaoAssinadaForm(),
            'form_action_url': 'verbas_indenizatorias:add_diaria_assinada_action',
            'modo_solicitacao_assinada': True,
        },
    )


@require_GET
@login_required
def gerenciar_diaria_view(request, pk):
    """Backoffice vê todas; os demais, as que cadastraram, recebem ou devem autorizar."""
    diaria = get_object_or_404(
        Diaria.objects.select_related('beneficiario', 'processo', 'prestacao_contas', 'meio_de_transporte'), id=pk
    )
    if not _pode_ver_diaria(request.user, diaria):
        return HttpResponseForbidden("Acesso negado a esta diária.")
    prestacao = _obter_prestacao_sem_criar(diaria)
    comprovantes = prestacao.documentos.select_related('tipo').all() if prestacao else []
    reembolsos_combustivel = list(diaria.reembolsos_combustivel.prefetch_related('trechos').order_by('id'))
    _anotar_cancelamento(reembolsos_combustivel)

    context = {
        'diaria': diaria,
        'prestacao': prestacao,
        'comprovantes': comprovantes,
        'tipos_documento': _get_tipos_documento_verbas(),
        'pode_gerenciar_vinculo_diaria': _pode_gerenciar_vinculo_diaria(request.user),
        'reembolsos_combustivel': reembolsos_combustivel,
        'pode_pedir_reembolso': pode_pedir_reembolso(request.user, diaria),
        'pode_solicitar': _pode_editar_solicitacao(request.user, diaria) and diaria.estado == 'rascunho',
        'backoffice_diarias': _e_backoffice_de_diarias(request.user),
        'documentos_diaria': diaria.documentos.select_related('tipo').all(),
        'documento_exigido_fora_jurisdicao': (
            getattr(settings, 'VERBAS_DOCUMENTO_EXIGIDO_FORA_JURISDICAO', '') or '').strip().upper(),
    }
    return render(request, 'verbas/gerenciar_diaria.html', context)


def pode_pedir_reembolso(user, diaria):
    """Reembolso de combustível é pedido junto com a diária: por quem a solicita (enquanto é rascunho),
    pelo backoffice de diárias ou pela gestão de reembolsos; só para diária de veículo próprio, sem
    outro reembolso ativo."""
    pode = _pode_editar_solicitacao(user, diaria) or user.has_perm('verbas_indenizatorias.pode_gerenciar_reembolsos')
    return pode and diarias_elegiveis_para_reembolso().filter(pk=diaria.pk).exists()


@require_GET
@login_required
def solicitar_reembolso_diaria_spoke_view(request, pk):
    """Pedido de reembolso de combustível da diária: os trechos feitos em veículo próprio."""
    diaria = get_object_or_404(Diaria.objects.select_related('beneficiario', 'meio_de_transporte'), id=pk)
    if not _pode_ver_diaria(request.user, diaria):
        return HttpResponseForbidden("Acesso negado a esta diária.")
    return render(request, 'verbas/solicitar_reembolso_diaria_spoke.html', {
        'diaria': diaria,
        'formset': formset_novos_trechos(diaria),
        'editavel': pode_pedir_reembolso(request.user, diaria),
    })


@require_GET
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def vinculo_diaria_spoke_view(request, pk):
    diaria = get_object_or_404(
        Diaria.objects.select_related('beneficiario', 'processo', 'prestacao_contas'),
        id=pk,
    )
    if not _pode_gerenciar_vinculo_diaria(request.user):
        return HttpResponseForbidden("Acesso negado para vinculação de diárias.")

    context = {
        'diaria': diaria,
        'processos_vinculaveis': _processos_vinculaveis_queryset(),
    }
    return render(request, 'verbas/vinculo_diaria_spoke.html', context)


@require_GET
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def devolucao_diaria_spoke_view(request, pk):
    """Devolução de diária = valor a receber (diária não utilizada), na lista única de valores a receber."""
    from django.contrib import messages
    from django.urls import reverse

    diaria = get_object_or_404(Diaria, id=pk)
    if not diaria.processo_id:
        messages.error(request, "A diária ainda não está em processo de pagamento: não há valor pago a devolver.")
        return redirect('verbas_indenizatorias:diaria_detail', pk=diaria.pk)
    return redirect(f"{reverse('valores_receber:novo')}?processo={diaria.processo_id}&diaria={diaria.pk}")


@require_GET
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def apostila_diaria_spoke_view(request, pk):
    diaria = get_object_or_404(Diaria.objects.select_related('beneficiario'), id=pk)
    context = {'diaria': diaria}
    return render(request, 'verbas/apostila_diaria_spoke.html', context)


@require_GET
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def cancelar_diaria_spoke_view(request, pk):
    from apps.pagamentos.services.cancelamentos import verba_esta_paga

    diaria = get_object_or_404(Diaria.objects.select_related('beneficiario', 'processo'), id=pk)
    context = {'diaria': diaria, 'entidade_paga': verba_esta_paga(diaria)}
    return render(request, 'verbas/cancelar_diaria_spoke.html', context)


@require_GET
@login_required
def minhas_diarias_list_view(request):
    """Diárias que o usuário solicitou ou recebe: ponto de entrada de qualquer funcionário."""
    from django.db.models import Q

    diarias = (
        Diaria.objects.filter(Q(criado_por=request.user) | Q(beneficiario__usuario=request.user))
        .select_related('beneficiario', 'proponente', 'prestacao_contas')
        .distinct()
        .order_by('-data_saida', '-id')
    )
    return render(request, 'verbas/minhas_diarias_list.html', {
        'diarias': diarias,
        'status_aberta': PrestacaoContasDiaria.ESTADO_ABERTA,
    })


@require_GET
@login_required
def minha_prestacao_list_view(request):
    """Prestações do usuário logado como beneficiário (credor vinculado); não depende de grupo."""
    from apps.cadastros.models import Credor

    credor = getattr(request.user, 'credor_vinculado', None)
    if not credor:
        credor = Credor.objects.filter(usuario=request.user).first()

    diarias = Diaria.objects.none()
    if credor:
        diarias = (
            Diaria.objects.filter(beneficiario=credor)
            .select_related('prestacao_contas')
        )
        ordem, direcao, order_field = resolver_parametros_ordenacao(
            request,
            campos_permitidos={
                'numero_siscac': 'numero_siscac',
                'periodo': 'data_saida',
                'destino': 'cidade_destino',
                'valor_total': 'valor_total',
                'status_diaria': 'estado',
                'status_prestacao': 'prestacao_contas__estado',
            },
            default_ordem='numero_siscac',
            default_direcao='desc',
        )
        diarias = diarias.order_by(order_field, '-id')
    else:
        ordem, direcao = 'numero_siscac', 'desc'

    context = {
        'credor': credor,
        'diarias': diarias,
        'ordem': ordem,
        'direcao': direcao,
        'status_aberta': PrestacaoContasDiaria.ESTADO_ABERTA,
        'status_encerrada': PrestacaoContasDiaria.ESTADO_ENCERRADA,
        'status_aceita': PrestacaoContasDiaria.ESTADO_ACEITA,
    }
    return render(request, 'verbas/minha_prestacao_list.html', context)


def _motivo_da_ultima_devolucao(prestacao):
    """Motivo da devolução para correção, enquanto a prestação está de volta com o beneficiário."""
    if prestacao is None or prestacao.estado != PrestacaoContasDiaria.ESTADO_ABERTA:
        return ""
    from django.contrib.contenttypes.models import ContentType

    from commons.workflow.models import TransicaoRegistro

    registro = TransicaoRegistro.objects.filter(
        content_type=ContentType.objects.get_for_model(prestacao), object_id=prestacao.pk,
    ).order_by("-criado_em", "-pk").first()
    if registro is None or registro.transicao != "devolver_para_correcao":
        return ""
    return registro.justificativa


@require_GET
@login_required
def gerenciar_prestacao_view(request, pk):
    diaria = get_object_or_404(Diaria.objects.select_related('beneficiario', 'processo', 'prestacao_contas'), id=pk)
    if not _pode_acessar_prestacao(request.user, diaria):
        return HttpResponseForbidden("Acesso negado para prestação de contas desta diária.")

    prestacao = _obter_prestacao_sem_criar(diaria)
    if prestacao is None:
        prestacao = PrestacaoContasDiaria(diaria=diaria, estado=PrestacaoContasDiaria.ESTADO_ABERTA)  # só para a tela
        comprovantes = []
    else:
        comprovantes = prestacao.documentos.select_related('tipo').all()
    pode_editar = prestacao.aberta
    comprovante_formset = ComprovanteDiariaFormSet(instance=prestacao, prefix='comprovante')

    context = {
        'diaria': diaria,
        'prestacao': prestacao,
        'comprovantes': comprovantes,
        'tipos_documento': _get_tipos_documento_verbas(),
        'pode_editar': pode_editar,
        'comprovante_formset': comprovante_formset,
        'motivo_devolucao': _motivo_da_ultima_devolucao(prestacao),
        'total_docs_prestacao': prestacao.documentos.count() if prestacao.pk else 0,
    }
    return render(request, 'verbas/gerenciar_prestacao.html', context)


@require_GET
@permission_required("verbas_indenizatorias.pode_autorizar_diarias", raise_exception=True)
def painel_autorizacao_diarias_view(request):
    diarias_pendentes = listar_diarias_pendentes_para_proponente(request.user)
    ordem = request.GET.get('ordem', 'numero_sequencial')
    if ordem not in {'numero_sequencial', 'beneficiario', 'saida', 'retorno', 'destino', 'quantidade_diarias', 'valor_total'}:
        ordem = 'numero_sequencial'
    direcao = request.GET.get('direcao', 'desc')
    if direcao not in {'asc', 'desc'}:
        direcao = 'desc'

    sort_keys = {
        'numero_sequencial': lambda item: item['diaria'].numero_siscac or item['diaria'].id,
        'beneficiario': lambda item: (item['diaria'].beneficiario.nome or '').lower(),
        'saida': lambda item: item['diaria'].data_saida,
        'retorno': lambda item: item['diaria'].data_retorno,
        'destino': lambda item: (item['diaria'].cidade_destino or '').lower(),
        'quantidade_diarias': lambda item: item['diaria'].quantidade_diarias or 0,
        'valor_total': lambda item: item['diaria'].valor_total or 0,
    }
    diarias_pendentes = sorted(diarias_pendentes, key=sort_keys[ordem], reverse=(direcao == 'desc'))
    return render(request, 'verbas/painel_autorizacao_diarias.html', {
        'diarias_pendentes': diarias_pendentes,
        'ordem': ordem,
        'direcao': direcao,
    })


@require_GET
@permission_required('verbas_indenizatorias.visualizar_prestacao_contas', raise_exception=True)
def painel_revisar_prestacoes_view(request):
    prestacoes = PrestacaoContasDiaria.objects.select_related('diaria__beneficiario')

    status = (request.GET.get('status') or '').strip()
    beneficiario = (request.GET.get('beneficiario') or '').strip()
    periodo_de = parse_date((request.GET.get('periodo_de') or '').strip())
    periodo_ate = parse_date((request.GET.get('periodo_ate') or '').strip())

    if status in {
        PrestacaoContasDiaria.ESTADO_ABERTA, PrestacaoContasDiaria.ESTADO_ENCERRADA, PrestacaoContasDiaria.ESTADO_ACEITA,
    }:
        prestacoes = prestacoes.filter(estado=status)
    if beneficiario:
        prestacoes = prestacoes.filter(diaria__beneficiario__nome__icontains=beneficiario)
    if periodo_de:
        prestacoes = prestacoes.filter(diaria__data_saida__gte=periodo_de)
    if periodo_ate:
        prestacoes = prestacoes.filter(diaria__data_retorno__lte=periodo_ate)

    ordem, direcao, order_field = resolver_parametros_ordenacao(
        request,
        campos_permitidos={
            'prestacao': 'id',
            'diaria': 'diaria__numero_siscac',
            'beneficiario': 'diaria__beneficiario__nome',
            'periodo': 'diaria__data_saida',
            'status': 'estado',
        },
        default_ordem='prestacao',
        default_direcao='desc',
    )
    prestacoes = prestacoes.order_by(order_field, '-id')

    context = {
        'prestacoes': prestacoes,
        'ordem': ordem,
        'direcao': direcao,
        'filtro_status': status,
        'filtro_beneficiario': beneficiario,
        'filtro_periodo_de': request.GET.get('periodo_de') or '',
        'filtro_periodo_ate': request.GET.get('periodo_ate') or '',
        'status_aberta': PrestacaoContasDiaria.ESTADO_ABERTA,
        'status_encerrada': PrestacaoContasDiaria.ESTADO_ENCERRADA,
        'status_aceita': PrestacaoContasDiaria.ESTADO_ACEITA,
    }
    return render(request, 'verbas/painel_revisar_prestacoes.html', context)


@require_GET
@permission_required('verbas_indenizatorias.visualizar_prestacao_contas', raise_exception=True)
def revisar_prestacao_view(request, pk):
    prestacao = get_object_or_404(
        PrestacaoContasDiaria.objects.select_related('diaria__beneficiario', 'diaria__processo').prefetch_related('documentos__tipo'),
        pk=pk,
    )
    comprovantes = prestacao.documentos.select_related('tipo').all()
    diaria = prestacao.diaria

    fila = [int(pid) for pid in request.session.get(PRESTACAO_REVIEW_QUEUE_KEY, []) if str(pid).isdigit()]
    indice_atual = fila.index(pk) if pk in fila else -1
    proxima_prestacao = fila[indice_atual + 1] if 0 <= indice_atual < len(fila) - 1 else None
    prestacao_anterior = fila[indice_atual - 1] if indice_atual > 0 else None

    context = {
        'prestacao': prestacao,
        'comprovantes': comprovantes,
        'diaria': diaria,
        'processo_vinculado': diaria.processo,
        # Aceita a partir de aberta ou encerrada (pelo beneficiário); aceita uma vez só.
        'pode_aceitar': prestacao.estado != PrestacaoContasDiaria.ESTADO_ACEITA,
        'pode_devolver': prestacao.estado == PrestacaoContasDiaria.ESTADO_ENCERRADA,
        'in_review_queue': indice_atual >= 0,
        'queue_position': indice_atual + 1 if indice_atual >= 0 else 1,
        'queue_length': len(fila),
        'next_pk': proxima_prestacao,
        'prev_pk': prestacao_anterior,
    }
    return render(request, 'verbas/revisar_prestacao.html', context)


@require_GET
@permission_required("verbas_indenizatorias.pode_importar_diarias", raise_exception=True)
def download_template_diarias_xlsx(request):
    """Baixa uma planilha XLSX-modelo para importação de diárias."""
    # Import tardio para não bloquear o bootstrap do Django quando a dependência
    # opcional de exportação XLSX não estiver disponível no ambiente ativo.
    try:
        from openpyxl import Workbook
    except ModuleNotFoundError:
        return HttpResponse(
            "Exportação XLSX indisponível: dependência openpyxl não instalada no ambiente atual.",
            status=503,
        )

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Diarias"
    sheet.append(
        [
            "NOME_BENEFICIARIO",
            "DATA_SOLICITACAO",
            "DATA_SAIDA",
            "DATA_RETORNO",
            "CIDADE_ORIGEM",
            "CIDADE_DESTINO",
            "OBJETIVO",
            "TIPO_SOLICITACAO",
        ]
    )
    sheet.append(
        [
            "NOME DO BENEFICIARIO",
            "28/04/2026",
            "29/04/2026",
            "30/04/2026",
            "Florianopolis",
            "Blumenau",
            "Participacao em reuniao institucional",
            "INICIAL",
        ]
    )

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = 'attachment; filename="template_diarias.xlsx"'
    workbook.save(response)
    return response


__all__ = [
    'add_diaria_assinada_view',
    'add_diaria_view',
    'apostila_diaria_spoke_view',
    'cancelar_diaria_spoke_view',
    'devolucao_diaria_spoke_view',
    'diarias_list_view',
    'download_template_diarias_xlsx',
    'gerenciar_diaria_view',
    'gerenciar_prestacao_view',
    'minha_prestacao_list_view',
    'minhas_diarias_list_view',
    'painel_autorizacao_diarias_view',
    'painel_revisar_prestacoes_view',
    'revisar_prestacao_view',
    'vinculo_diaria_spoke_view',
]


def _anotar_cancelamento(reembolsos):
    """Reembolso cancelado mostra quem cancelou, quando e o motivo (o beneficiário não tinha como saber)."""
    from django.contrib.contenttypes.models import ContentType

    from commons.workflow.models import TransicaoRegistro

    cancelados = [r for r in reembolsos if r.estado == EstadoVerba.CANCELADO]
    if not cancelados:
        return
    registros = TransicaoRegistro.objects.filter(
        content_type=ContentType.objects.get_for_model(cancelados[0]),
        object_id__in=[r.pk for r in cancelados], estado_destino=EstadoVerba.CANCELADO,
    ).select_related("usuario").order_by("criado_em", "pk")
    por_reembolso = {registro.object_id: registro for registro in registros}  # o último vale
    for reembolso in cancelados:
        reembolso.cancelamento = por_reembolso.get(reembolso.pk)
