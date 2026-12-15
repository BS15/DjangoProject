"""Telas dos valores a receber: lista única, cadastro manual, detalhe e ações do fluxo.

Acesso: permissão Django **ou** o papel que ``workflows/valor_a_receber.yaml`` atribui à ação (mesma
regra do processo, do suprimento e das retenções). O motor confere o papel de novo em cada transição.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from apps.pagamentos import contingencias
from apps.pagamentos.models import Processo
from apps.valores_receber import fluxo, services
from apps.valores_receber.filters import ValorAReceberFilter
from apps.valores_receber.forms import (
    AjusteContingenciaForm,
    AutorizacaoDescontoForm,
    DecisaoForm,
    DefesaForm,
    DispensaContraditorioForm,
    JustificativaForm,
    NotificacaoForm,
    RecebimentoForm,
    ValorAReceberForm,
)
from apps.valores_receber.models import ValorAReceber
from commons.shared.views import apply_filterset
from commons.workflow.models import TransicaoRegistro

logger = logging.getLogger(__name__)

PERM_VER = "valores_receber.pode_visualizar_valores_a_receber"
PERM_GERIR = "valores_receber.pode_gerir_valores_a_receber"
PERM_DECIDIR = "valores_receber.pode_decidir_contraditorio"


def pode_ver(user) -> bool:
    return bool(getattr(user, "is_authenticated", False)) and (
        user.has_perm(PERM_VER) or user.has_perm(PERM_GERIR) or user.has_perm(PERM_DECIDIR)
        or user.has_perm("pagamentos.pode_auditar_conselho")
    )


def pode_gerir(user) -> bool:
    return bool(getattr(user, "is_authenticated", False)) and (
        user.has_perm(PERM_GERIR) or fluxo.usuario_tem_papel_da_acao(user, fluxo.VALOR_A_RECEBER, fluxo.ACAO_NOTIFICAR)
    )


def pode_decidir(user) -> bool:
    return bool(getattr(user, "is_authenticated", False)) and (
        user.has_perm(PERM_DECIDIR)
        or fluxo.usuario_tem_papel_da_acao(user, fluxo.VALOR_A_RECEBER, fluxo.ACAO_REJEITAR_DEFESA)
    )


PERMS_VER = (PERM_VER, PERM_GERIR, PERM_DECIDIR)
PERMS_GERIR = (PERM_GERIR,)
PERMS_DECIDIR = (PERM_DECIDIR,)


def _exige(teste, permissoes):
    """Entra quem passa no ``teste`` (permissões declaradas em ``permissoes`` ou o papel do YAML)."""
    def decorador(view):
        @wraps(view)
        def envolvida(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not (teste(request.user) or any(request.user.has_perm(p) for p in permissoes)):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return envolvida
    return decorador


def _erros(request, exc: ValidationError):
    for msg in exc.messages:
        messages.error(request, msg)


# ---------------------------------------------------------------------------------------------- lista
@require_http_methods(["GET"])
@_exige(pode_ver, PERMS_VER)
def lista_view(request):
    queryset = ValorAReceber.objects.select_related("devedor", "processo_origem")
    filtro = apply_filterset(request, ValorAReceberFilter, queryset)
    valores = list(filtro.qs.order_by("-criado_em", "-id"))
    em_aberto = set(fluxo.estados_com_etiqueta(fluxo.VALOR_A_RECEBER, fluxo.EM_ABERTO))
    recebido = sum((v.total_recebido for v in valores), Decimal(0))
    a_receber = sum((v.saldo_a_receber for v in valores if v.estado in em_aberto), Decimal(0))
    return render(request, "valores_receber/lista.html", {
        "filter": filtro, "valores": valores, "total_recebido": recebido, "total_a_receber": a_receber,
        "pode_gerir": pode_gerir(request.user),
    })


# ------------------------------------------------------------------------------------------- cadastro
@require_http_methods(["GET", "POST"])
@_exige(pode_gerir, PERMS_GERIR)
def novo_view(request):
    if request.method == "POST":
        form = ValorAReceberForm(request.POST)
        if form.is_valid():
            dados = form.cleaned_data
            processo = dados["processo_origem"]
            try:
                obj = services.criar_valor_a_receber(
                    processo=processo, motivo=dados["motivo"], valor=dados["valor"], descricao=dados["descricao"],
                    usuario=request.user, natureza=dados["natureza"], tipo_devedor=dados["tipo_devedor"],
                    devedor=dados.get("devedor"), data_limite=dados.get("data_limite"),
                    diaria=_diaria_do_get(request, processo), suprimento=_suprimento_do_get(request, processo),
                )
            except ValidationError as exc:
                _erros(request, exc)
            else:
                messages.success(request, f"Valor a receber #{obj.pk} registrado em \"{obj.rotulo_estado}\".")
                return redirect("valores_receber:detalhe", pk=obj.pk)
    else:
        inicial = {"natureza": ValorAReceber.IRREGULARIDADE}
        processo = Processo.objects.filter(pk=request.GET.get("processo") or 0).select_related("credor").first()
        if processo:
            inicial.update(processo_origem=processo.pk, devedor=processo.credor_id)
        diaria = _diaria_do_get(request, processo)
        if diaria:
            inicial.update(devedor=diaria.beneficiario_id, tipo_devedor=ValorAReceber.DEVEDOR_SERVIDOR,
                           motivo=ValorAReceber.MOTIVO_DIARIA_NAO_UTILIZADA, natureza=ValorAReceber.ACERTO_REGULAR)
        suprimento = _suprimento_do_get(request, processo)
        if suprimento:
            inicial.update(devedor=suprimento.suprido_id, tipo_devedor=ValorAReceber.DEVEDOR_SERVIDOR)
        form = ValorAReceberForm(initial=inicial)
    return render(request, "valores_receber/novo.html", {
        "form": form, "query": request.GET.urlencode(),
    })


def _diaria_do_get(request, processo):
    from apps.verbas_indenizatorias.models import Diaria

    pk = request.GET.get("diaria")
    if not (pk and processo):
        return None
    return Diaria.objects.filter(pk=pk, processo=processo).first()


def _suprimento_do_get(request, processo):
    from apps.suprimentos.models import SuprimentoDeFundos

    pk = request.GET.get("suprimento")
    if not (pk and processo):
        return None
    return SuprimentoDeFundos.objects.filter(pk=pk, processo=processo).first()


# -------------------------------------------------------------------------------------------- detalhe
@require_http_methods(["GET"])
@_exige(pode_ver, PERMS_VER)
def detalhe_view(request, pk):
    obj = get_object_or_404(ValorAReceber.objects.select_related("devedor", "processo_origem", "diaria", "suprimento"),
                            pk=pk)
    user = request.user
    devedor = services.eh_o_devedor(user, obj)
    gerir = pode_gerir(user) and not devedor
    decidir = pode_decidir(user) and not devedor
    pode = {
        "editar": gerir and fluxo.tem_etiqueta(obj, fluxo.EDITAVEL),
        "notificar": gerir and fluxo.usuario_pode(user, obj, fluxo.ACAO_NOTIFICAR),
        "dispensar": gerir and fluxo.usuario_pode(user, obj, fluxo.ACAO_DISPENSAR_CONTRADITORIO)
        and not getattr(settings, "VALORES_RECEBER_CONTRADITORIO_OBRIGATORIO", False),
        "contingencia": gerir and user.has_perm("pagamentos.operador_contas_a_pagar")
        and not contingencias.ativas(obj.contingencias.all()).exists(),
        "defesa": gerir and fluxo.usuario_pode(user, obj, fluxo.ACAO_REGISTRAR_DEFESA),
        "decidir": decidir and fluxo.usuario_pode(user, obj, fluxo.ACAO_REJEITAR_DEFESA),
        "acolher": decidir and fluxo.usuario_pode(user, obj, fluxo.ACAO_ACOLHER_DEFESA),
        "cancelar": gerir and fluxo.usuario_pode(user, obj, fluxo.ACAO_CANCELAR) and not obj.recebimentos.exists(),
        "receber": gerir and fluxo.tem_etiqueta(obj, fluxo.ACEITA_RECEBIMENTO),
        "autorizacao": gerir and obj.tipo_devedor == ValorAReceber.DEVEDOR_SERVIDOR
        and not fluxo.estado_final(obj),
    }
    return render(request, "valores_receber/detalhe.html", {
        "obj": obj, "pode": pode,
        "recebimentos": obj.recebimentos.select_related("registrado_por", "processo_compensacao").order_by("data_devolucao", "pk"),
        "trilha": TransicaoRegistro.do_objeto(obj).select_related("usuario"),
        "form_edicao": ValorAReceberForm(instance=obj, edicao=True) if pode["editar"] else None,
        "form_notificacao": NotificacaoForm(), "form_defesa": DefesaForm(), "form_decisao": DecisaoForm(),
        "form_cancelar": JustificativaForm(), "form_dispensa": DispensaContraditorioForm(),
        "form_ajuste": AjusteContingenciaForm(),
        "contingencias": obj.contingencias.order_by("-data_solicitacao"), "form_autorizacao": AutorizacaoDescontoForm(),
        "form_recebimento": RecebimentoForm(initial={"valor": obj.saldo_a_receber}),
    })


# --------------------------------------------------------------------------------------------- ações
def _acao(teste, permissoes):
    def decorador(view):
        @require_POST
        @_exige(teste, permissoes)
        @wraps(view)
        def envolvida(request, pk):
            obj = get_object_or_404(ValorAReceber, pk=pk)
            try:
                mensagem = view(request, obj)
            except ValidationError as exc:
                _erros(request, exc)
            except PermissionDenied as exc:
                messages.error(request, str(exc) or "Ação não permitida.")
            else:
                if mensagem:
                    messages.success(request, mensagem)
            return redirect("valores_receber:detalhe", pk=obj.pk)
        return envolvida
    return decorador


def _form_valido(form):
    if not form.is_valid():
        raise ValidationError([f"{form.fields[c].label if c in form.fields else c}: {' '.join(e)}"
                               for c, e in form.errors.items()])
    return form.cleaned_data


@_acao(pode_gerir, PERMS_GERIR)
def editar_action(request, obj):
    dados = _form_valido(ValorAReceberForm(request.POST, instance=ValorAReceber.objects.get(pk=obj.pk), edicao=True))
    services.atualizar_apuracao(obj, dados, request.user)
    return "Dados da apuração atualizados."


@_acao(pode_gerir, PERMS_GERIR)
def notificar_action(request, obj):
    dados = _form_valido(NotificacaoForm(request.POST, request.FILES))
    services.notificar(obj, notificacao=dados["notificacao"], notificado_em=dados["notificado_em"],
                       prazo_defesa=dados["prazo_defesa"], usuario=request.user)
    return "Notificação registrada: prazo de defesa aberto."


@_acao(pode_gerir, PERMS_GERIR)
def defesa_action(request, obj):
    dados = _form_valido(DefesaForm(request.POST, request.FILES))
    services.registrar_defesa(obj, defesa=dados["defesa"], recebida_em=dados["recebida_em"], usuario=request.user)
    return "Defesa juntada: aguardando decisão."


@_acao(pode_decidir, PERMS_DECIDIR)
def decidir_action(request, obj):
    dados = _form_valido(DecisaoForm(request.POST))
    acolher = dados["decisao"] == "acolher"
    services.decidir_defesa(obj, acolher=acolher, fundamentacao=dados["fundamentacao"], usuario=request.user)
    return "Defesa acolhida: valor cancelado." if acolher else "Cobrança liberada."


@_acao(pode_gerir, PERMS_GERIR)
def cancelar_action(request, obj):
    dados = _form_valido(JustificativaForm(request.POST))
    services.cancelar(obj, justificativa=dados["justificativa"], usuario=request.user)
    return "Valor a receber cancelado."


@_acao(pode_gerir, PERMS_GERIR)
def autorizacao_action(request, obj):
    dados = _form_valido(AutorizacaoDescontoForm(request.POST, request.FILES))
    services.anexar_autorizacao_desconto(obj, arquivo=dados["arquivo"], usuario=request.user)
    return "Autorização de desconto em folha anexada."


@_acao(pode_gerir, PERMS_GERIR)
def recebimento_action(request, obj):
    dados = _form_valido(RecebimentoForm(request.POST, request.FILES))
    services.registrar_recebimento(
        obj, valor=dados["valor"], data=dados["data"], comprovante=dados["comprovante"], usuario=request.user,
        forma=dados["forma"], processo_compensacao=dados.get("processo_compensacao"),
        observacao=dados.get("observacao", ""),
    )
    obj.refresh_from_db()
    return f"Recebimento registrado. Situação: {obj.rotulo_estado}."



@_acao(pode_gerir, PERMS_GERIR)
def dispensar_contraditorio_action(request, obj):
    dados = _form_valido(DispensaContraditorioForm(request.POST))
    services.dispensar_contraditorio(obj, justificativa=dados["justificativa"], ciente=dados["ciente"],
                                     usuario=request.user)
    return "Cobrança liberada sem contraditório (justificativa registrada na trilha)."


@_acao(pode_gerir, PERMS_GERIR)
def contingencia_action(request, obj):
    if not request.user.has_perm("pagamentos.operador_contas_a_pagar"):
        raise PermissionDenied("Abrir contingência é do contas a pagar.")
    form = AjusteContingenciaForm(request.POST)
    _form_valido(form)
    contingencia, cadeia = services.abrir_contingencia_de_ajuste(
        obj, ajuste=form.ajuste(), justificativa=form.cleaned_data["justificativa"], usuario=request.user,
    )
    return f"Contingência #{contingencia.pk} aberta. Aprovação: {' → '.join(cadeia)}."
