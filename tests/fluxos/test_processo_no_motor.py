"""Processo sobre o motor de workflow (Fase 2): carga e transições novas.

``docs/arquitetura/plano_reestruturacao_workflow.md`` §Fase 2. As transições do fluxo principal
estão cobertas pelos testes de fluxo feliz e de exceções; aqui ficam as peças novas.
"""


import pytest

from apps.pagamentos.domain_models import EstadoProcesso, Processo
from commons.workflow.carga import posicionar
from commons.workflow.excecoes import TransicaoBloqueada
from commons.workflow.models import TransicaoRegistro
from tests.conftest import status_de

pytestmark = pytest.mark.django_db


def _registros(processo):
    return list(
        TransicaoRegistro.objects.filter(object_id=processo.pk, workflow="processo_pagamento")
        .order_by("id").values_list("transicao", "estado_origem", "estado_destino")
    )


# ---------------------------------------------------------------------------
# Estado só muda pelo motor
# ---------------------------------------------------------------------------
class TestEstadoProtegido:
    def test_save_comum_nao_muda_estado(self, builder):
        processo = builder.criar(EstadoProcesso.A_EMPENHAR)
        processo.estado = EstadoProcesso.ARQUIVADO
        with pytest.raises(Exception, match="estado"):
            processo.save()
        assert status_de(processo) == EstadoProcesso.A_EMPENHAR

    def test_update_em_massa_de_estado_e_recusado(self, builder):
        processo = builder.criar(EstadoProcesso.A_EMPENHAR)
        with pytest.raises(Exception, match="estado"):
            Processo.objects.filter(pk=processo.pk).update(estado=EstadoProcesso.ARQUIVADO)
        assert status_de(processo) == EstadoProcesso.A_EMPENHAR


class TestPosicionar:
    def test_grava_estado_e_registra_carga(self, builder):
        processo = builder.criar(EstadoProcesso.A_EMPENHAR)
        posicionar(processo, EstadoProcesso.PAGO_EM_CONFERENCIA)
        assert status_de(processo) == EstadoProcesso.PAGO_EM_CONFERENCIA
        assert _registros(processo)[-1] == ("__carga__", "a_empenhar", "pago_em_conferencia")

    def test_estado_inexistente_e_recusado(self, builder):
        processo = builder.criar(EstadoProcesso.A_EMPENHAR)
        with pytest.raises(TransicaoBloqueada, match="não existe"):
            posicionar(processo, "estado_inventado")
        assert status_de(processo) == EstadoProcesso.A_EMPENHAR


# ---------------------------------------------------------------------------
# Cancelamento do processo por verba ou suprimento cancelado
# ---------------------------------------------------------------------------
class TestCancelarPorVinculo:
    def test_gestor_de_verba_cancela_o_processo_com_justificativa(self, builder, persona_factory):
        gestor = persona_factory("jetons", perms=["verbas_indenizatorias.pode_gerenciar_jetons"]).user
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
        processo.transicionar("cancelar_por_vinculo", gestor, justificativa="Última verba cancelada")
        assert status_de(processo) == EstadoProcesso.CANCELADO_ANULADO
        registro = TransicaoRegistro.objects.filter(object_id=processo.pk).latest("id")
        assert registro.transicao == "cancelar_por_vinculo"
        assert registro.justificativa == "Última verba cancelada"
        assert registro.usuario == gestor

    def test_exige_justificativa(self, builder, persona_factory):
        gestor = persona_factory("jetons", perms=["verbas_indenizatorias.pode_gerenciar_jetons"]).user
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
        with pytest.raises(TransicaoBloqueada, match="justificativa"):
            processo.transicionar("cancelar_por_vinculo", gestor)

    def test_operador_sem_permissao_de_verba_nao_usa_o_caminho_vinculado(self, builder, personas):
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
        with pytest.raises(TransicaoBloqueada):
            processo.transicionar("cancelar_por_vinculo", personas["sem_permissao"].user, justificativa="x")
        assert status_de(processo) == EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO

    def test_estado_final_nao_e_cancelavel(self, builder, persona_factory):
        gestor = persona_factory("jetons", perms=["verbas_indenizatorias.pode_gerenciar_jetons"]).user
        processo = builder.criar(EstadoProcesso.ARQUIVADO)
        with pytest.raises(TransicaoBloqueada):
            processo.transicionar("cancelar_por_vinculo", gestor, justificativa="x")
