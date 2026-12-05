"""Infraestrutura de fluxo: filas de revisao, aprovacao/recusa e formularios."""

from collections.abc import Callable
from dataclasses import dataclass

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from apps.pagamentos.domain_models import (
    Contingencia,
    Devolucao,
    Processo,
)
from apps.pagamentos.forms import PendenciaForm
from apps.pagamentos.services.revisao_fluxo import (
    aprovar_processo_por_id,
    registrar_recusa_processo,
)
from apps.retencoes.models import RetencaoImposto

from .audit_builders import _get_unified_history


def _iniciar_fila_sessao(request, queue_key, fallback_view, detail_view, extra_args=None):
    """Inicia uma fila de revisão na sessão a partir dos processos enviados via POST.

    Quando há seleção válida, persiste os IDs na sessão e redireciona para a
    primeira tela de detalhe. Requisições que não sejam POST retornam para a
    view de fallback.
    """
    if request.method != "POST":
        return redirect(fallback_view, **(extra_args or {}))

    ids_raw = request.POST.getlist("processo_ids")
    process_ids = [int(pid) for pid in ids_raw if pid.isdigit()]

    if not process_ids:
        messages.warning(request, "Selecione ao menos um processo para iniciar a revisão.")
        return redirect(fallback_view, **(extra_args or {}))

    request.session[queue_key] = process_ids
    request.session.modified = True
    return redirect(detail_view, pk=process_ids[0])


def _handle_queue_navigation(
    request,
    pk,
    action,
    queue_key,
    fallback_view,
    *,
    fallback_kwargs=None,
    session_keys_to_clear=None,
):
    """Processa a navegação entre itens de uma fila de revisão.

    Trata as ações de saída, avanço e retorno, devolvendo um redirecionamento
    imediato quando necessário ou os metadados da fila para a renderização da
    tela atual.
    """
    fallback_kwargs = fallback_kwargs or {}
    session_keys_to_clear = session_keys_to_clear or []

    queue = request.session.get(queue_key, [])
    current_index = queue.index(pk) if pk in queue else -1
    next_pk = queue[current_index + 1] if 0 <= current_index < len(queue) - 1 else None
    prev_pk = queue[current_index - 1] if current_index > 0 else None

    if action == "sair":
        request.session.pop(queue_key, None)
        for session_key in session_keys_to_clear:
            request.session.pop(session_key, None)
        request.session.modified = True
        return redirect(fallback_view, **fallback_kwargs)

    if action == "pular":
        if next_pk:
            return redirect(request.resolver_match.view_name, pk=next_pk)
        messages.info(request, "Não há mais processos na fila. Retornando ao painel.")
        request.session.pop(queue_key, None)
        for session_key in session_keys_to_clear:
            request.session.pop(session_key, None)
        request.session.modified = True
        return redirect(fallback_view, **fallback_kwargs)

    if action == "voltar":
        if prev_pk:
            return redirect(request.resolver_match.view_name, pk=prev_pk)
        messages.info(request, "Não há processo anterior na fila.")
        return redirect(request.resolver_match.view_name, pk=pk)

    return None, queue, current_index, next_pk, prev_pk


@dataclass(frozen=True)
class FilaRevisao:
    """Fila de revisão guardada na sessão (conferência, contabilização, conselho).

    ``destino_fim`` recebe o processo e devolve ``(view, kwargs)`` para onde ir quando a fila acaba.
    """

    queue_key: str
    detail_view: str
    destino_fim: Callable[[Processo], tuple[str, dict]]
    session_keys_to_clear: tuple[str, ...] = ()

    def limpar(self, request):
        request.session.pop(self.queue_key, None)
        for chave in self.session_keys_to_clear:
            request.session.pop(chave, None)
        request.session.modified = True

    def seguir(self, request, processo):
        """Depois de aprovar/recusar ``processo``: abre o próximo da fila ou encerra a fila."""
        fila = request.session.get(self.queue_key, [])
        if processo.pk in fila:
            restantes = fila[fila.index(processo.pk) + 1:]
            if restantes:
                return redirect(self.detail_view, pk=restantes[0])
        view, kwargs = self.destino_fim(processo)
        self.limpar(request)
        return redirect(view, **kwargs)

    def ativa_para(self, request, pk) -> bool:
        return request.POST.get("fila") == "1" and pk in request.session.get(self.queue_key, [])


def _processo_fila_detalhe_view(request, pk, *, permission, fila: FilaRevisao, template_name):
    """Tela de revisão de um processo dentro de uma fila (conferência, contabilização, conselho).

    Só navega (anterior, próximo, sair). Aprovar e recusar são feitos pelas actions da etapa
    (``aprovar_*_action``/``recusar_*_action``), que conferem a etapa do processo sob lock; os
    botões da tela postam nelas com ``fila=1`` para seguir para o próximo da fila (BUG-056).
    """
    processo = get_object_or_404(Processo, id=pk)
    view_fim, kwargs_fim = fila.destino_fim(processo)
    action = request.POST.get("action", "") if request.method == "POST" else ""
    nav_result = _handle_queue_navigation(
        request,
        pk,
        action,
        fila.queue_key,
        view_fim,
        fallback_kwargs=kwargs_fim,
        session_keys_to_clear=list(fila.session_keys_to_clear),
    )
    if isinstance(nav_result, HttpResponse):
        return nav_result
    if request.method == "POST":
        # Ação desconhecida (inclusive os antigos "aprovar"/"rejeitar" da própria tela): apenas recarrega.
        return redirect(request.resolver_match.view_name, pk=pk)
    _, queue, current_index, next_pk, prev_pk = nav_result

    processo_pendencias = list(processo.pendencias.select_related("tipo", "status").order_by("-id")[:5])
    processo_retencoes = list(
        RetencaoImposto.objects.select_related("nota_fiscal", "codigo", "status", "beneficiario")
        .filter(nota_fiscal__processo=processo)
        .order_by("-data_pagamento", "-id")[:5]
    )
    processo_devolucoes = list(Devolucao.objects.filter(processo=processo).order_by("-data_devolucao", "-id")[:5])
    contingencias = Contingencia.objects.filter(processo=processo).select_related(
        "solicitante", "aprovado_por_supervisor", "aprovado_por_ordenador", "aprovado_por_conselho"
    ).order_by("-data_solicitacao")

    context = {
        "processo": processo,
        "pendencia_form": PendenciaForm(),
        "history_records": _get_unified_history(pk),
        "processo_pendencias": processo_pendencias,
        "processo_retencoes": processo_retencoes,
        "processo_devolucoes": processo_devolucoes,
        "contingencias": contingencias,
        "queue": queue,
        "em_fila": current_index >= 0,
        "current_index": current_index,
        "next_pk": next_pk,
        "prev_pk": prev_pk,
        "queue_length": len(queue),
        "queue_position": current_index + 1 if current_index >= 0 else 1,
        "pode_interagir": request.user.has_perm(permission),
    }
    return render(request, template_name, context)


def _aprovar_processo_view(
    request, pk, *, permission, new_status, success_message, redirect_to, status_origem, validar=None, fila=None
):
    """Processa uma aprovação simples por view com troca de status segura.

    Valida permissão, carrega o processo e delega a transição ao método de
    domínio para garantir turnpike e auditoria. ``status_origem`` é obrigatório:
    a ação só vale para processos na etapa correspondente (máquina de estados).
    """
    if request.method == "POST":
        if not request.user.has_perm(permission):
            raise PermissionDenied

        get_object_or_404(Processo, id=pk)
        try:
            processo = aprovar_processo_por_id(
                processo_id=pk,
                new_status=new_status,
                usuario=request.user,
                status_origem=status_origem,
                validar=validar,
            )
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return _voltar_apos_erro(request, pk, redirect_to, fila)

        messages.success(request, success_message.format(processo_id=processo.id))
        if fila and fila.ativa_para(request, pk):
            return fila.seguir(request, processo)

    return redirect(redirect_to)


def _recusar_processo_view(
    request, pk, *, permission, status_devolucao, error_message, redirect_to, status_origem, validar=None, fila=None
):
    """Processa a recusa de um processo registrando a pendência correspondente.

    Em caso de formulário válido, cria a pendência e devolve o processo ao
    estágio anterior definido para a etapa atual do fluxo. ``status_origem`` é
    obrigatório: processos fora da etapa da ação não são devolvidos.
    """
    processo = get_object_or_404(Processo, id=pk)
    if request.method == "POST":
        if not request.user.has_perm(permission):
            raise PermissionDenied
        form = PendenciaForm(request.POST)
        if form.is_valid():
            try:
                registrar_recusa_processo(
                    request_user=request.user,
                    processo=processo,
                    form=form,
                    status_devolucao=status_devolucao,
                    status_origem=status_origem,
                    validar=validar,
                )
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
                return _voltar_apos_erro(request, pk, redirect_to, fila)
            messages.error(request, error_message.format(processo_id=processo.id))
            if fila and fila.ativa_para(request, pk):
                return fila.seguir(request, processo)
        else:
            messages.warning(request, "Erro ao registrar recusa. Verifique os dados da pendência.")
            return _voltar_apos_erro(request, pk, redirect_to, fila)
    return redirect(redirect_to)


def _voltar_apos_erro(request, pk, redirect_to, fila):
    """Na fila, a recusa da ação volta à tela de revisão do processo (onde a mensagem aparece)."""
    if fila and fila.ativa_para(request, pk):
        return redirect(fila.detail_view, pk=pk)
    return redirect(redirect_to)


__all__ = [
    "FilaRevisao",
    "_aprovar_processo_view",
    "_handle_queue_navigation",
    "_iniciar_fila_sessao",
    "_processo_fila_detalhe_view",
    "_recusar_processo_view",
]
