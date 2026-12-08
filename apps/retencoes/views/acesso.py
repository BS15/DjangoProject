"""Acesso às ações de retenção a partir da definição de workflow.

Mesma regra do processo e do suprimento: entra quem tem a permissão Django de sempre **ou** o papel
que ``workflows/retencao_imposto.yaml`` atribui à ação. O motor confere o papel de novo em cada
transição.
"""

from __future__ import annotations

from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

from apps.retencoes import fluxo


def pode_acao(user, acao: str, permissoes=()) -> bool:
    if not getattr(user, "is_authenticated", False):
        return False
    if permissoes and user.has_perms(permissoes):
        return True
    return fluxo.usuario_tem_papel_da_acao(user, acao)


def acao_de_fluxo(acao: str, *permissoes: str):
    """View que dispara ``acao``: permissões Django (todas) ou o papel de alguma transição da ação."""
    def decorador(view):
        @wraps(view)
        def envolvida(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not pode_acao(request.user, acao, permissoes):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return envolvida
    return decorador
