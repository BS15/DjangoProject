"""Processo sobre o motor de workflow (Fase 2): carga, transições novas e migração de dados.

``docs/arquitetura/plano_reestruturacao_workflow.md`` §Fase 2. As transições do fluxo principal
estão cobertas pelos testes de fluxo feliz e de exceções; aqui ficam as peças novas.
"""

from decimal import Decimal

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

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
# Encerramento da prestação de contas do suprimento
# ---------------------------------------------------------------------------
class TestEncerrarPrestacaoSuprimento:
    @pytest.fixture
    def gestor(self, persona_factory):
        return persona_factory("gestor_sf", perms=["suprimentos.pode_gerir_prestacao_contas_suprimento"]).user

    def test_leva_processo_de_suprimento_a_conferencia_sem_comprovante_bancario(self, builder, gestor):
        processo = builder.criar(EstadoProcesso.A_PAGAR_AUTORIZADO, tipo="SUPRIMENTO DE FUNDOS")
        processo.transicionar("encerrar_prestacao_suprimento", gestor)
        assert status_de(processo) == EstadoProcesso.PAGO_EM_CONFERENCIA
        assert _registros(processo)[-1] == (
            "encerrar_prestacao_suprimento", "a_pagar_autorizado", "pago_em_conferencia",
        )

    def test_nao_vale_para_processo_que_nao_e_de_suprimento(self, builder, gestor):
        processo = builder.criar(EstadoProcesso.A_PAGAR_AUTORIZADO)
        with pytest.raises(TransicaoBloqueada):
            processo.transicionar("encerrar_prestacao_suprimento", gestor)
        assert status_de(processo) == EstadoProcesso.A_PAGAR_AUTORIZADO

    def test_exige_papel_de_gestor_de_suprimentos(self, builder, personas):
        processo = builder.criar(EstadoProcesso.A_PAGAR_AUTORIZADO, tipo="SUPRIMENTO DE FUNDOS")
        with pytest.raises(TransicaoBloqueada):
            processo.transicionar("encerrar_prestacao_suprimento", personas["sem_permissao"].user)
        assert status_de(processo) == EstadoProcesso.A_PAGAR_AUTORIZADO

    def test_processo_ja_pago_nao_e_origem(self, builder, gestor):
        processo = builder.criar(EstadoProcesso.PAGO_A_CONTABILIZAR, tipo="SUPRIMENTO DE FUNDOS")
        with pytest.raises(TransicaoBloqueada):
            processo.transicionar("encerrar_prestacao_suprimento", gestor)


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


# ---------------------------------------------------------------------------
# Migração 0009: status (FK de catálogo) -> estado (código)
# ---------------------------------------------------------------------------
ANTES = [("pagamentos", "0008_cancelamento_processo_opcional")]
DEPOIS = [("pagamentos", "0009_processo_estado_workflow")]


@pytest.mark.django_db(transaction=True)
class TestMigracao0009:
    def _migrar(self, alvo):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(alvo)
        return executor.loader.project_state(alvo).apps

    def _processo_antigo(self, apps, rotulo):
        status = apps.get_model("pagamentos", "StatusOpcoesProcesso").objects.get_or_create(opcao_status=rotulo)[0]
        credor = apps.get_model("cadastros", "Credor").objects.create(nome="Credor Migração", cpf_cnpj="12345678901")
        forma = apps.get_model("pagamentos", "FormasPagamento").objects.get_or_create(forma_pagamento="PIX")[0]
        tipo = apps.get_model("pagamentos", "TiposPagamento").objects.get_or_create(tipo_pagamento="CONTAS FIXAS")[0]
        return apps.get_model("pagamentos", "Processo").objects.create(
            credor=credor, forma_pagamento=forma, tipo_pagamento=tipo, status=status,
            valor_bruto=Decimal("10.00"), valor_liquido=Decimal("10.00"),
        )

    def test_copia_rotulo_para_codigo(self):
        try:
            apps = self._migrar(ANTES)
            pago = self._processo_antigo(apps, "PAGO - EM CONFERÊNCIA")
            extinto = self._processo_antigo(apps, "Pago - Em Contabilização")
            apps = self._migrar(DEPOIS)
            Proc = apps.get_model("pagamentos", "Processo")
            assert Proc.objects.get(pk=pago.pk).estado == "pago_em_conferencia"
            assert Proc.objects.get(pk=extinto.pk).estado == "pago_a_contabilizar"
            assert Proc.objects.get(pk=pago.pk).workflow_versao == "1"
        finally:
            self._migrar(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def test_rotulo_desconhecido_interrompe_a_migracao(self):
        try:
            apps = self._migrar(ANTES)
            self._processo_antigo(apps, "STATUS INVENTADO")
            with pytest.raises(RuntimeError, match="STATUS INVENTADO"):
                self._migrar(DEPOIS)
        finally:
            apps = self._migrar(ANTES)
            apps.get_model("pagamentos", "Processo").objects.all().delete()
            self._migrar(MigrationExecutor(connection).loader.graph.leaf_nodes())
