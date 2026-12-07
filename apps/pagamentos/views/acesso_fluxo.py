"""Acesso às telas e ações de processo a partir da definição de workflow.

* ``tela_de_painel(rota, permissao)``: tela especializada ligada aos painéis cuja ``url`` é ``rota``.
  Sem painel na definição, responde "não configurada nesta instalação" (404) em vez de erro 500.
  Entra quem tem a ``permissao`` Django de sempre **ou** o papel de algum painel da tela.
* ``acao_de_fluxo(acao, permissao)``: action POST que dispara a ação ``acao``. Entra quem
  tem a ``permissao`` **ou** o papel de alguma transição com essa ação; o motor confere o papel
  de novo na transição. Sem a ação na definição, volta à home com mensagem em vez de erro 500.
* ``pode_operar_tela`` / ``pode_ver_processos``: as mesmas regras para o contexto dos templates.
"""

from __future__ import annotations

from functools import wraps

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render

from apps.pagamentos import fluxo
from commons.ui.fluxo import (
    paineis_da_rota,
    tela_configurada,
    usuario_tem_algum_papel,
    usuario_tem_papel,
)

PERMISSAO_VER_PROCESSOS = "pagamentos.pode_visualizar_processos_pagamento"


def pode_operar_tela(user, rota: str, permissao: str | None = None) -> bool:
    if not getattr(user, "is_authenticated", False):
        return False
    if permissao and user.has_perm(permissao):
        return True
    try:
        defn = fluxo.vigente()
    except LookupError:
        return False
    return any(usuario_tem_papel(user, defn, p.papel) for p in defn.paineis_da_rota(rota))


def pode_ver_processos(user) -> bool:
    """Permissão de leitura de processos ou algum papel (por grupo/permissão) no fluxo de processo."""
    return bool(
        getattr(user, "is_authenticated", False)
        and (user.has_perm(PERMISSAO_VER_PROCESSOS)
             or usuario_tem_algum_papel(user, fluxo.PROCESSO_PAGAMENTO))
    )


def _nao_configurada(request, rota):
    return render(
        request, "pagamentos/tela_nao_configurada.html",
        {"rota": rota, "titulo": "Tela não configurada"}, status=404,
    )


def tela_de_painel(rota: str, permissao: str | None = None):
    def decorador(view):
        @wraps(view)
        def envolvida(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not tela_configurada(fluxo.PROCESSO_PAGAMENTO, rota):
                return _nao_configurada(request, rota)
            if not pode_operar_tela(request.user, rota, permissao):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        envolvida.rota_painel = rota
        return envolvida
    return decorador



def exige_ver_processos(view, permissao=PERMISSAO_VER_PROCESSOS):
    """Leitura de processos: a permissão Django de sempre ou o papel de algum painel do fluxo."""
    @wraps(view)
    def envolvida(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not (request.user.has_perm(permissao) or pode_ver_processos(request.user)):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return envolvida


def acao_de_fluxo(acao: str, permissao: str | None = None):
    def decorador(view):
        @wraps(view)
        def envolvida(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not fluxo.origens(acao):
                messages.error(request, f"A ação '{acao}' não está configurada no fluxo de processos desta instalação.")
                return redirect("pagamentos:home_detail")
            if not ((permissao and request.user.has_perm(permissao)) or fluxo.usuario_pode(request.user, acao)):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return envolvida
    return decorador


def paineis_da_tela(rota: str):
    return paineis_da_rota(fluxo.PROCESSO_PAGAMENTO, rota)


__all__ = [
    "acao_de_fluxo", "exige_ver_processos", "paineis_da_tela", "pode_operar_tela", "pode_ver_processos",
    "tela_de_painel",
]
