"""Telas da caixa de entrada: lista, registro manual, triagem e ações do fluxo.

Acesso: permissão Django **ou** o papel que ``workflows/demanda_entrada.yaml`` atribui à ação (mesma
regra dos demais fluxos). O motor confere o papel de novo em cada transição.
"""

from __future__ import annotations

import logging
from functools import wraps
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from apps.demandas import fluxo, services
from apps.demandas.filters import DemandaFilter
from apps.demandas.forms import DemandaForm, JuntarForm, JustificativaForm, ReenvioForm
from apps.demandas.models import Demanda
from apps.pagamentos.models import TiposDocumento
from commons.shared.views import apply_filterset
from commons.workflow.models import TransicaoRegistro

logger = logging.getLogger(__name__)

PERM_VER = "demandas.pode_visualizar_demandas"
PERM_TRIAR = "demandas.pode_triar_demandas"

VISOES = {
    "caixa": "Na caixa",
    "devolvidas": "Devolvidas",
    "encerradas": "Encerradas",
    "todas": "Todas",
}


def pode_triar(user) -> bool:
    return bool(getattr(user, "is_authenticated", False)) and (
        user.has_perm(PERM_TRIAR) or fluxo.usuario_tem_papel_da_acao(user, fluxo.DEMANDA_ENTRADA, fluxo.ACAO_ACEITAR)
    )


def pode_ver(user) -> bool:
    return bool(getattr(user, "is_authenticated", False)) and (
        user.has_perm(PERM_VER) or pode_triar(user) or user.has_perm("pagamentos.pode_auditar_conselho")
    )


PERMS_VER = (PERM_VER, PERM_TRIAR, "pagamentos.pode_auditar_conselho")
PERMS_TRIAR = (PERM_TRIAR,)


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


def _form_valido(form):
    if not form.is_valid():
        raise ValidationError([f"{form.fields[c].label if c in form.fields else c}: {' '.join(e)}"
                               for c, e in form.errors.items()])
    return form.cleaned_data


def _estados_da_visao(visao):
    na_caixa = set(fluxo.estados_com_etiqueta(fluxo.DEMANDA_ENTRADA, fluxo.NA_CAIXA))
    todos = {codigo for codigo, _ in fluxo.escolhas_de_estado(fluxo.DEMANDA_ENTRADA)}
    from commons.workflow.carregador import repositorio

    defn = repositorio().obter(fluxo.DEMANDA_ENTRADA)
    devolvidas = {t.destino for t in defn.transicoes_por_acao(fluxo.ACAO_DEVOLVER)}
    if visao == "caixa":
        return na_caixa
    if visao == "devolvidas":
        return devolvidas
    if visao == "encerradas":
        return todos - na_caixa - devolvidas
    return None


# ---------------------------------------------------------------------------------------------- lista
@require_http_methods(["GET"])
@_exige(pode_ver, PERMS_VER)
def caixa_entrada_view(request):
    visao = request.GET.get("visao") or ("todas" if request.GET.get("estado") else "caixa")
    if visao not in VISOES:
        visao = "caixa"
    queryset = Demanda.objects.select_related("credor", "processo", "responsavel").prefetch_related("documentos")
    estados = _estados_da_visao(visao)
    if estados is not None:
        queryset = queryset.filter(estado__in=estados)
    filtro = apply_filterset(request, DemandaFilter, queryset)
    demandas = list(filtro.qs.order_by("recebida_em", "id") if visao == "caixa" else filtro.qs.order_by("-recebida_em", "-id"))
    contagem = {v: Demanda.objects.filter(estado__in=_estados_da_visao(v)).count() for v in ("caixa", "devolvidas")}
    return render(request, "demandas/lista.html", {
        "filter": filtro, "demandas": demandas, "visao": visao, "visoes": VISOES, "contagem": contagem,
        "pode_triar": pode_triar(request.user),
    })


# ------------------------------------------------------------------------------------------ registro
@require_http_methods(["GET", "POST"])
@_exige(pode_triar, PERMS_TRIAR)
def nova_view(request):
    if request.method == "POST":
        form = DemandaForm(request.POST, request.FILES)
        if form.is_valid():
            dados = dict(form.cleaned_data)
            arquivos = dados.pop("arquivos")
            try:
                demanda = services.registrar_demanda(dados=dados, arquivos=arquivos, usuario=request.user)
            except ValidationError as exc:
                _erros(request, exc)
            else:
                messages.success(request, f"Demanda #{demanda.pk} registrada na caixa de entrada.")
                return redirect("demandas:detalhe", pk=demanda.pk)
    else:
        form = DemandaForm()
    return render(request, "demandas/nova.html", {"form": form})


# ------------------------------------------------------------------------------------------- triagem
@require_http_methods(["GET"])
@_exige(pode_ver, PERMS_VER)
def detalhe_view(request, pk):
    demanda = get_object_or_404(
        Demanda.objects.select_related("credor", "tipo_pagamento", "subtipo_pagamento", "processo", "responsavel"),
        pk=pk,
    )
    user = request.user
    triar = pode_triar(user)
    editavel = triar and fluxo.tem_etiqueta(demanda, fluxo.EDITAVEL)
    pode = {
        "editar": editavel,
        "assumir": triar and fluxo.usuario_pode(user, demanda, fluxo.ACAO_ASSUMIR),
        "aceitar": triar and fluxo.usuario_pode(user, demanda, fluxo.ACAO_ACEITAR)
        and user.has_perm("pagamentos.pode_editar_processos_pagamento"),
        "devolver": triar and fluxo.usuario_pode(user, demanda, fluxo.ACAO_DEVOLVER),
        "reenvio": triar and fluxo.usuario_pode(user, demanda, fluxo.ACAO_REGISTRAR_REENVIO),
        "descartar": triar and fluxo.usuario_pode(user, demanda, fluxo.ACAO_DESCARTAR),
    }
    tipos = TiposDocumento.objects.filter(ativo=True).select_related("tipo_pagamento", "subtipo_pagamento")
    if demanda.tipo_pagamento_id:
        tipos = tipos.filter(tipo_pagamento__in=[demanda.tipo_pagamento_id, None])
    else:
        tipos = tipos.filter(tipo_pagamento__isnull=True)
    return render(request, "demandas/detalhe.html", {
        "demanda": demanda, "pode": pode,
        "documentos": demanda.documentos.select_related("tipo", "documento_processo").order_by("ordem", "id"),
        "avisos": services.avisos(demanda) if not fluxo.estado_final(demanda) else [],
        "tipos_documento": tipos.order_by("tipo_documento"),
        "trilha": TransicaoRegistro.do_objeto(demanda).select_related("usuario"),
        "form_edicao": DemandaForm(instance=demanda, edicao=True) if editavel else None,
        "form_juntar": JuntarForm(), "form_justificativa": JustificativaForm(), "form_reenvio": ReenvioForm(),
        "url_criar_processo": reverse("pagamentos:processo_create") + "?" + urlencode({"demanda": demanda.pk}),
    })


# --------------------------------------------------------------------------------------------- ações
def _acao(view):
    @require_POST
    @_exige(pode_triar, PERMS_TRIAR)
    @wraps(view)
    def envolvida(request, pk):
        demanda = get_object_or_404(Demanda, pk=pk)
        try:
            resultado = view(request, demanda)
        except ValidationError as exc:
            _erros(request, exc)
        except PermissionDenied as exc:
            messages.error(request, str(exc) or "Ação não permitida.")
        else:
            if isinstance(resultado, str):
                messages.success(request, resultado)
            elif resultado is not None:
                return resultado
        return redirect("demandas:detalhe", pk=demanda.pk)
    return envolvida


@_acao
def editar_action(request, demanda):
    dados = _form_valido(DemandaForm(request.POST, instance=Demanda.objects.get(pk=demanda.pk), edicao=True))
    services.atualizar_demanda(demanda, dados, request.user)
    return "Dados da demanda atualizados."


@_acao
def organizar_documentos_action(request, demanda):
    tipos = {str(t.pk): t for t in TiposDocumento.objects.all()}
    itens = []
    for doc in demanda.documentos.all():
        try:
            ordem = int(request.POST.get(f"ordem_{doc.pk}") or doc.ordem)
        except ValueError:
            ordem = doc.ordem
        itens.append({
            "documento": doc, "ordem": ordem, "tipo": tipos.get(request.POST.get(f"tipo_{doc.pk}") or ""),
            "incluir": request.POST.get(f"incluir_{doc.pk}") == "on",
        })
    services.organizar_documentos(demanda, itens, request.user)
    return "Documentos organizados."


@_acao
def assumir_action(request, demanda):
    services.assumir(demanda, request.user)
    return "Triagem assumida."


@_acao
def juntar_action(request, demanda):
    if not request.user.has_perm("pagamentos.pode_editar_processos_pagamento"):
        raise PermissionDenied("Juntar documentos a processo exige permissão de editar processos.")
    dados = _form_valido(JuntarForm(request.POST))
    processo = dados["processo"]
    services.juntar_a_processo(demanda, processo, request.user, ciente=dados["ciente"])
    messages.success(request, f"Demanda juntada ao processo #{processo.pk}: documentos copiados.")
    return redirect("pagamentos:process_detail", pk=processo.pk)


@_acao
def devolver_action(request, demanda):
    dados = _form_valido(JustificativaForm(request.POST))
    services.devolver(demanda, justificativa=dados["justificativa"], usuario=request.user)
    contato = f" ({demanda.remetente_contato})" if demanda.remetente_contato else ""
    return f"Demanda devolvida. Comunique a justificativa a {demanda.remetente_nome}{contato}."


@_acao
def reenvio_action(request, demanda):
    dados = _form_valido(ReenvioForm(request.POST, request.FILES))
    services.registrar_reenvio(demanda, arquivos=dados["arquivos"], observacao=dados["observacao"],
                               usuario=request.user)
    return "Reenvio registrado: a demanda voltou para a caixa de entrada."


@_acao
def descartar_action(request, demanda):
    dados = _form_valido(JustificativaForm(request.POST))
    services.descartar(demanda, justificativa=dados["justificativa"], usuario=request.user)
    return "Demanda descartada."
