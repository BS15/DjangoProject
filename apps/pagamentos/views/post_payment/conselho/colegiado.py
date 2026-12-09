"""Conselho Fiscal com vários membros: membros, pauta do período, distribuição, análise e conclusão.

Presidência (ou permissão ``pagamentos.pode_presidir_conselho``): cadastra membros, define o período,
monta a pauta do período, distribui e conclui a reunião. Cada conselheiro vê a sua parte e registra a
análise dos processos de que é relator. Regras em ``apps/pagamentos/services/conselho_fiscal.py``.
"""

from __future__ import annotations

from datetime import date
from functools import wraps

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.pagamentos.domain_models import (
    AnaliseConselho,
    MembroConselhoFiscal,
    ReuniaoConselhoFiscal,
    StatusReuniaoConselho,
)
from apps.pagamentos.services import conselho_fiscal as servico

PERM_CONSELHO = "pagamentos.pode_auditar_conselho"
PERM_PRESIDIR = "pagamentos.pode_presidir_conselho"


def _exige(teste, permissoes):
    """Entra quem passa no ``teste`` ou tem uma das ``permissoes`` (declaradas para a auditoria de rotas)."""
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


def _do_conselho(user):
    return user.has_perm(PERM_CONSELHO) or servico.pode_presidir(user)


def _executar(request, funcao, sucesso, destino):
    try:
        resultado = funcao()
    except ValidationError as exc:
        for msg in exc.messages:
            messages.error(request, msg)
    except PermissionDenied as exc:
        messages.error(request, str(exc) or "Ação não permitida.")
    else:
        mensagem = sucesso(resultado) if callable(sucesso) else sucesso
        if mensagem:
            messages.success(request, mensagem)
    return redirect(*destino) if isinstance(destino, tuple) else redirect(destino)


def _data(valor):
    try:
        return date.fromisoformat(valor) if valor else None
    except ValueError as exc:
        raise ValidationError(f"Data inválida: {valor}") from exc


# ------------------------------------------------------------------------------------------- membros
@require_GET
@_exige(_do_conselho, (PERM_CONSELHO, PERM_PRESIDIR))
def membros_conselho_view(request):
    usuarios = get_user_model().objects.filter(is_active=True).order_by("first_name", "username")
    return render(request, "pagamentos/conselho_membros.html", {
        "membros": MembroConselhoFiscal.objects.select_related("usuario"),
        "usuarios": usuarios,
        "funcoes": MembroConselhoFiscal.FUNCAO_CHOICES,
        "pode_presidir": servico.pode_presidir(request.user),
    })


@require_POST
@_exige(servico.pode_presidir, (PERM_PRESIDIR,))
def salvar_membro_conselho_action(request: HttpRequest) -> HttpResponse:
    def salvar():
        pk = request.POST.get("membro")
        membro = get_object_or_404(MembroConselhoFiscal, pk=pk) if pk else MembroConselhoFiscal()
        if not pk:
            membro.usuario = get_object_or_404(get_user_model(), pk=request.POST.get("usuario") or 0)
        membro.funcao = request.POST.get("funcao") or MembroConselhoFiscal.TITULAR
        membro.inicio_mandato = _data(request.POST.get("inicio_mandato"))
        membro.fim_mandato = _data(request.POST.get("fim_mandato"))
        membro.participa_distribuicao = request.POST.get("participa_distribuicao") == "on"
        # Edição: o checkbox "ativo" desmarcado não é enviado; inclusão: membro novo nasce ativo.
        membro.ativo = request.POST.get("ativo") == "on" if request.POST.get("ativo_presente") else True
        if not membro.inicio_mandato:
            raise ValidationError("Informe o início do mandato.")
        membro.full_clean()
        membro.save()
        return membro
    return _executar(request, salvar, lambda m: f"{m} salvo.", "pagamentos:membros_conselho_list")


# -------------------------------------------------------------------------------------------- minha parte
@require_GET
@_exige(_do_conselho, (PERM_CONSELHO, PERM_PRESIDIR))
def minha_parte_conselho_view(request):
    membro = servico.membro_do_usuario(request.user)
    analises = AnaliseConselho.objects.none()
    if membro:
        analises = (AnaliseConselho.objects.filter(relator=membro, reuniao__status__in=servico.REUNIAO_ATIVA)
                    .select_related("reuniao", "processo__credor", "processo__tipo_pagamento")
                    .order_by("reuniao__numero", "situacao", "-pontuacao_risco", "processo__data_pagamento"))
    return render(request, "pagamentos/conselho_minha_parte.html", {
        "membro": membro, "analises": analises,
        "pendentes": [a for a in analises if not a.concluida],
    })


@require_POST
@_exige(lambda u: u.has_perm(PERM_CONSELHO), (PERM_CONSELHO,))
def registrar_analise_conselho_action(request: HttpRequest, pk: int) -> HttpResponse:
    analise = get_object_or_404(AnaliseConselho.objects.select_related("reuniao", "processo"), pk=pk)
    destino = request.POST.get("voltar") or "pagamentos:minha_parte_conselho_list"
    if destino == "processo":
        destino = ("pagamentos:conselho_processo_detail", analise.processo_id)
    return _executar(
        request,
        lambda: servico.registrar_analise(analise, situacao=request.POST.get("situacao", ""),
                                          observacao=request.POST.get("observacao", ""), usuario=request.user),
        lambda a: f"Análise do processo #{a.processo_id} registrada: {a.get_situacao_display().lower()}.",
        destino if isinstance(destino, tuple) else "pagamentos:minha_parte_conselho_list",
    )


# --------------------------------------------------------------------------------------- presidência
def _reuniao(reuniao_id):
    return get_object_or_404(ReuniaoConselhoFiscal, pk=reuniao_id)


def _analise_reuniao(reuniao):
    return ("pagamentos:analise_reuniao_detail", reuniao.pk)


@require_POST
@_exige(servico.pode_presidir, (PERM_PRESIDIR,))
def definir_periodo_reuniao_action(request: HttpRequest, reuniao_id: int) -> HttpResponse:
    reuniao = _reuniao(reuniao_id)

    def salvar():
        if reuniao.status not in servico.REUNIAO_ATIVA:
            raise ValidationError("Reunião concluída.")
        reuniao.periodo_inicio = _data(request.POST.get("periodo_inicio"))
        reuniao.periodo_fim = _data(request.POST.get("periodo_fim"))
        if reuniao.periodo_inicio and reuniao.periodo_fim and reuniao.periodo_fim < reuniao.periodo_inicio:
            raise ValidationError("O fim do período não pode ser anterior ao início.")
        criterio = request.POST.get("criterio_distribuicao") or reuniao.criterio_distribuicao
        if criterio not in dict(ReuniaoConselhoFiscal.CRITERIO_CHOICES):
            raise ValidationError("Critério de distribuição inválido.")
        reuniao.criterio_distribuicao = criterio
        reuniao.save(update_fields=["periodo_inicio", "periodo_fim", "criterio_distribuicao"])
    return _executar(request, salvar, "Período e critério da reunião salvos.", _analise_reuniao(reuniao))


@require_POST
@_exige(servico.pode_presidir, (PERM_PRESIDIR,))
def montar_pauta_periodo_action(request: HttpRequest, reuniao_id: int) -> HttpResponse:
    reuniao = _reuniao(reuniao_id)
    return _executar(request, lambda: servico.montar_pauta_do_periodo(reuniao, request.user),
                     lambda n: f"{n} processo(s) do período incluído(s) na pauta.", _analise_reuniao(reuniao))


@require_POST
@_exige(servico.pode_presidir, (PERM_PRESIDIR,))
def distribuir_pauta_action(request: HttpRequest, reuniao_id: int) -> HttpResponse:
    reuniao = _reuniao(reuniao_id)

    def mensagem(resultado):
        texto = f"{resultado['distribuidos']} processo(s) distribuído(s)."
        if resultado["sem_relator"]:
            messages.warning(request, "Sem relator desimpedido (todos os membros são beneficiários): "
                             + ", ".join(f"#{pk}" for pk in resultado["sem_relator"]) + ".")
        return texto
    return _executar(
        request,
        lambda: servico.distribuir(reuniao, request.user, redistribuir=request.POST.get("redistribuir") == "on"),
        mensagem, _analise_reuniao(reuniao),
    )


@require_POST
@_exige(servico.pode_presidir, (PERM_PRESIDIR,))
def atribuir_relator_action(request: HttpRequest, pk: int) -> HttpResponse:
    analise = get_object_or_404(AnaliseConselho.objects.select_related("reuniao", "processo"), pk=pk)
    membro = get_object_or_404(MembroConselhoFiscal, pk=request.POST.get("relator") or 0)
    return _executar(request, lambda: servico.atribuir_relator(analise, membro, request.user),
                     lambda a: f"Processo #{a.processo_id} atribuído a {membro}.", _analise_reuniao(analise.reuniao))


@require_POST
@_exige(servico.pode_presidir, (PERM_PRESIDIR,))
def concluir_reuniao_action(request: HttpRequest, reuniao_id: int) -> HttpResponse:
    reuniao = _reuniao(reuniao_id)
    if reuniao.status == StatusReuniaoConselho.CONCLUIDA:
        messages.info(request, "Reunião já concluída.")
        return redirect(*_analise_reuniao(reuniao))
    return _executar(request, lambda: servico.concluir_reuniao(reuniao, request.user),
                     f"{reuniao} concluída: todos os processos da pauta foram analisados e apreciados.",
                     _analise_reuniao(reuniao))


@require_POST
@_exige(servico.pode_presidir, (PERM_PRESIDIR,))
def recalcular_risco_reuniao_action(request: HttpRequest, reuniao_id: int) -> HttpResponse:
    reuniao = _reuniao(reuniao_id)

    def recalcular():
        servico._exigir_ativa(reuniao)
        return servico.preparar_pauta(reuniao)

    def mensagem(r):
        if r["modo"] == "risco":
            return f"Risco recalculado. {r['selecionadas']} processo(s) para análise (semente {r['semente']})."
        return "Risco recalculado. Revisão integral: todos os processos da pauta são analisados."
    return _executar(request, recalcular, mensagem, _analise_reuniao(reuniao))


@require_POST
@_exige(servico.pode_presidir, (PERM_PRESIDIR,))
def registrar_parecer_reuniao_action(request: HttpRequest, reuniao_id: int) -> HttpResponse:
    reuniao = _reuniao(reuniao_id)
    return _executar(
        request,
        lambda: servico.registrar_parecer(reuniao, numero=request.POST.get("parecer_numero", ""),
                                          arquivo=request.FILES.get("parecer_assinado"), usuario=request.user),
        lambda n: f"Parecer registrado: {n} processo(s) aprovado(s) e {reuniao} concluída.",
        _analise_reuniao(reuniao),
    )


@require_POST
@_exige(servico.pode_presidir, (PERM_PRESIDIR,))
def enviar_parecer_reuniao_action(request: HttpRequest, reuniao_id: int) -> HttpResponse:
    """Envia minuta + dossiê ao sistema de processos para assinatura (ICP); o retorno aprova em lote."""
    from apps.pagamentos.integracao_sistema_processos import enviar_parecer

    reuniao = _reuniao(reuniao_id)
    return _executar(request, lambda: enviar_parecer(reuniao, usuario=request.user),
                     "Minuta e dossiê enviados para assinatura no sistema de processos. Quando o parecer assinado "
                     "voltar, os processos serão aprovados e a reunião concluída.", _analise_reuniao(reuniao))


# ---------------------------------------------------------------------------------------------- dossiê
@require_GET
@_exige(_do_conselho, (PERM_CONSELHO, PERM_PRESIDIR))
def dossie_reuniao_pdf_view(request, reuniao_id):
    from apps.pagamentos.services import dossie_conselho

    reuniao = _reuniao(reuniao_id)
    resposta = HttpResponse(dossie_conselho.gerar_pdf(reuniao), content_type="application/pdf")
    resposta["Content-Disposition"] = f'inline; filename="dossie_reuniao_{reuniao.numero}.pdf"'
    return resposta


@require_GET
@_exige(_do_conselho, (PERM_CONSELHO, PERM_PRESIDIR))
def dossie_reuniao_planilha_view(request, reuniao_id):
    from apps.pagamentos.services import dossie_conselho

    reuniao = _reuniao(reuniao_id)
    resposta = HttpResponse(
        dossie_conselho.gerar_planilha(reuniao),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    resposta["Content-Disposition"] = f'attachment; filename="dossie_reuniao_{reuniao.numero}.xlsx"'
    return resposta


__all__ = [
    "atribuir_relator_action",
    "concluir_reuniao_action",
    "definir_periodo_reuniao_action",
    "distribuir_pauta_action",
    "dossie_reuniao_pdf_view",
    "dossie_reuniao_planilha_view",
    "enviar_parecer_reuniao_action",
    "membros_conselho_view",
    "minha_parte_conselho_view",
    "montar_pauta_periodo_action",
    "recalcular_risco_reuniao_action",
    "registrar_analise_conselho_action",
    "registrar_parecer_reuniao_action",
    "salvar_membro_conselho_action",
]
