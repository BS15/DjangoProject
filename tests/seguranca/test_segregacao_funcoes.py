"""Segregação de funções configurável: autorizador ≠ quem editou o processo; superusuário sem papéis
de workflow quando configurado."""

import pytest

from apps.pagamentos.domain_models import EstadoProcesso as S
from commons.workflow.excecoes import TransicaoBloqueada
from tests.conftest import avancar

pytestmark = pytest.mark.django_db


def _editar(obj, usuario, **campos):
    for campo, valor in campos.items():
        setattr(obj, campo, valor)
    obj._history_user = usuario
    obj.save()


@pytest.fixture
def ordenador(personas):
    return personas["ordenador"].user


@pytest.fixture
def operador(personas):
    return personas["operador"].user


class TestAutorizadorNaoEditouProcesso:
    def test_desligada_permite(self, settings, builder, ordenador):
        settings.PAGAMENTOS_AUTORIZADOR_NAO_EDITOU_PROCESSO = False
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        _editar(processo, ordenador, detalhamento="ajuste")
        processo.transicionar("autorizar", ordenador)
        assert processo.estado == S.A_PAGAR_AUTORIZADO

    def test_ligada_barra_quem_editou(self, settings, builder, ordenador):
        settings.PAGAMENTOS_AUTORIZADOR_NAO_EDITOU_PROCESSO = True
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        _editar(processo, ordenador, detalhamento="ajuste")
        with pytest.raises(TransicaoBloqueada, match="Segregação de funções"):
            processo.transicionar("autorizar", ordenador)

    def test_ligada_permite_quem_nao_editou(self, settings, builder, ordenador, operador):
        settings.PAGAMENTOS_AUTORIZADOR_NAO_EDITOU_PROCESSO = True
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        _editar(processo, operador, detalhamento="ajuste")
        processo.transicionar("autorizar", ordenador)
        assert processo.estado == S.A_PAGAR_AUTORIZADO

    def test_reautorizar_apos_revogacao_nao_conta_como_edicao(self, settings, builder, ordenador, operador):
        settings.PAGAMENTOS_AUTORIZADOR_NAO_EDITOU_PROCESSO = True
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        processo.transicionar("autorizar", ordenador)
        processo.transicionar("revogar_autorizacao", operador, justificativa="Pagamento adiado.")
        processo.refresh_from_db()
        avancar(processo, S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO, operador)
        processo.transicionar("autorizar", ordenador)
        assert processo.estado == S.A_PAGAR_AUTORIZADO


class TestSuperusuario:
    def test_padrao_superusuario_tem_papeis(self, settings, builder, personas):
        settings.WORKFLOW_SUPERUSUARIO_TEM_PAPEIS = True
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        processo.transicionar("autorizar", personas["admin"].user)
        assert processo.estado == S.A_PAGAR_AUTORIZADO

    def test_desligado_superusuario_nao_opera(self, settings, builder, personas):
        settings.WORKFLOW_SUPERUSUARIO_TEM_PAPEIS = False
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        with pytest.raises(TransicaoBloqueada):
            processo.transicionar("autorizar", personas["admin"].user)

    def test_desligado_superusuario_opera_pelo_grupo(self, settings, builder, personas):
        from django.contrib.auth.models import Group

        settings.WORKFLOW_SUPERUSUARIO_TEM_PAPEIS = False
        admin = personas["admin"].user
        admin.groups.add(Group.objects.get(name="ORDENADOR(A) DE DESPESA"))
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        processo.transicionar("autorizar", admin)
        assert processo.estado == S.A_PAGAR_AUTORIZADO
