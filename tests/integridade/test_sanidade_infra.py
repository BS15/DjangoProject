"""Sanidade da própria infraestrutura de testes (personas e builder)."""

import pytest

from apps.pagamentos.domain_models import ProcessoStatus
from tests.conftest import ESTEIRA_FELIZ, status_de


@pytest.mark.django_db
@pytest.mark.parametrize("status", ESTEIRA_FELIZ)
def test_builder_coloca_processo_em_qualquer_status(builder, status):
    processo = builder.em_status(status)
    assert status_de(processo) == status


@pytest.mark.django_db
def test_personas_herdam_permissoes_dos_grupos_canonicos(personas):
    assert personas["operador"].user.has_perm("pagamentos.operador_contas_a_pagar")
    for perfil in ("operador", "supervisor"):  # BUG-011: backoffice cria e edita processos
        assert personas[perfil].user.has_perm("pagamentos.pode_editar_processos_pagamento")
    assert personas["ordenador"].user.has_perm("pagamentos.pode_autorizar_pagamento")
    assert personas["contador"].user.has_perm("pagamentos.pode_contabilizar")
    assert personas["conselheiro"].user.has_perm("pagamentos.pode_auditar_conselho")
    assert personas["operador_retencoes"].user.has_perm("retencoes.pode_agrupar_retencoes")
    assert not personas["sem_permissao"].user.has_perm("pagamentos.operador_contas_a_pagar")
    assert ProcessoStatus.ARQUIVADO == ESTEIRA_FELIZ[-1]
