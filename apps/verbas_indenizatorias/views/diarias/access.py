"""Regras de acesso para prestação de contas de diárias."""


def _pode_acessar_prestacao(request_user, diaria):
    """Retorna True para credor vinculado ou operador financeiro autorizado."""
    credor = diaria.beneficiario
    if hasattr(credor, 'usuario') and credor.usuario and credor.usuario == request_user:
        return True
    return (
        request_user.has_perm('verbas_indenizatorias.operar_prestacao_contas')
        or request_user.has_perm('verbas_indenizatorias.visualizar_prestacao_contas')
        or request_user.has_perm('verbas_indenizatorias.analisar_prestacao_contas')
    )


def _pode_gerenciar_vinculo_diaria(user):
    """Retorna True para perfil de backoffice."""
    return user.has_perm("pagamentos.operador_contas_a_pagar")


__all__ = ["_pode_acessar_prestacao", "_pode_gerenciar_vinculo_diaria"]


# Solicitação de diária (regra do usuário, 2026-12-07): qualquer funcionário logado cadastra e
# solicita; a autorização é do proponente indicado. Fora do backoffice, cada um só vê as diárias que
# cadastrou, aquelas em que é o beneficiário ou as que deve autorizar como proponente.
def _e_backoffice_de_diarias(user):
    return user.has_perm("verbas_indenizatorias.pode_gerenciar_diarias")


def _e_dono_da_solicitacao(user, diaria):
    """Quem cadastrou a diária ou o beneficiário (usuário do credor)."""
    if not user.is_authenticated:
        return False
    if diaria.criado_por_id == user.pk:
        return True
    credor = diaria.beneficiario
    return bool(credor and credor.usuario_id == user.pk)


def _pode_ver_diaria(user, diaria):
    return (
        _e_backoffice_de_diarias(user)
        or _e_dono_da_solicitacao(user, diaria)
        or (diaria.proponente_id is not None and diaria.proponente_id == user.pk)
    )


def _pode_editar_solicitacao(user, diaria):
    """Solicitar e ajustar o roteiro: backoffice, ou o dono enquanto a diária é rascunho."""
    from apps.verbas_indenizatorias.constants import EstadoVerba

    return _e_backoffice_de_diarias(user) or (
        _e_dono_da_solicitacao(user, diaria) and diaria.estado == EstadoVerba.RASCUNHO
    )
