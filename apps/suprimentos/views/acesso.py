"""Acesso às telas e ações de suprimento a partir das definições de workflow.

Mesma regra do processo (``apps/pagamentos/views/acesso_fluxo.py``): entra quem tem as permissões
Django de sempre **ou** o papel que a definição atribui à ação/painel. O motor confere o papel de
novo na transição; a tela continua conferindo o que depende do registro (vínculo do suprido,
segregação de funções).
"""

from __future__ import annotations

from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from apps.suprimentos import fluxo
from commons.ui.fluxo import definicao, tela_configurada, usuario_tem_papel


def _tem_permissoes(user, permissoes) -> bool:
    return bool(permissoes) and user.has_perms(permissoes)


def pode_acao(user, workflow: str, acao: str, permissoes=()) -> bool:
    if not getattr(user, "is_authenticated", False):
        return False
    return _tem_permissoes(user, permissoes) or fluxo.usuario_tem_papel_da_acao(user, workflow, acao)


def pode_operar_tela(user, workflow: str, rota: str, permissoes=()) -> bool:
    if not getattr(user, "is_authenticated", False):
        return False
    if _tem_permissoes(user, permissoes):
        return True
    defn = definicao(workflow)
    return bool(defn) and any(usuario_tem_papel(user, defn, p.papel) for p in defn.paineis_da_rota(rota))


def acao_de_fluxo(workflow: str, acao: str, *permissoes: str):
    """View que dispara ``acao``: permissões Django (todas) ou o papel de alguma transição da ação."""
    def decorador(view):
        @wraps(view)
        def envolvida(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not pode_acao(request.user, workflow, acao, permissoes):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return envolvida
    return decorador


def tela_de_painel(workflow: str, rota: str, *permissoes: str):
    """Tela ligada aos painéis cuja ``url`` é ``rota``; sem painel na definição, "não configurada"."""
    def decorador(view):
        @wraps(view)
        def envolvida(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not tela_configurada(workflow, rota):
                return render(request, "pagamentos/tela_nao_configurada.html",
                              {"rota": rota, "titulo": "Tela não configurada"}, status=404)
            if not pode_operar_tela(request.user, workflow, rota, permissoes):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        envolvida.rota_painel = rota
        return envolvida
    return decorador
