"""Verbas indenizatórias e prestação de contas sobre o motor de workflow (Fase 3): migração e prestação."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.verbas_indenizatorias.models import Diaria, PrestacaoContasDiaria

# ---------------------------------------------------------------------------
# Prestação de contas da diária: aberta -> encerrada -> aceita
# ---------------------------------------------------------------------------


@pytest.fixture
def diaria(builder):
    return Diaria.objects.create(
        beneficiario=builder.credor(tipo="PF"), tipo_solicitacao="INICIAL",
        data_saida=date(2026, 6, 1), data_retorno=date(2026, 6, 2), cidade_origem="FLORIANOPOLIS",
        cidade_destino="BRASILIA", objetivo="Reunião", quantidade_diarias=Decimal("1.5"),
    )


@pytest.fixture
def superusuario(db):
    return get_user_model().objects.create_user(username="super_prestacao", is_superuser=True)


@pytest.mark.django_db
class TestPrestacaoNoMotor:
    def test_nasce_aberta(self, diaria):
        prestacao = PrestacaoContasDiaria.objects.create(diaria=diaria)
        assert prestacao.estado == PrestacaoContasDiaria.ESTADO_ABERTA
        assert prestacao.aberta

    def test_encerrar_e_aceitar(self, diaria, superusuario, builder):
        from apps.verbas_indenizatorias.services.prestacao import (
            aceitar_prestacao,
            encerrar_prestacao,
        )

        processo = builder.criar()
        prestacao = PrestacaoContasDiaria.objects.create(diaria=diaria)
        encerrar_prestacao(prestacao, superusuario)
        prestacao.refresh_from_db()
        assert prestacao.estado == PrestacaoContasDiaria.ESTADO_ENCERRADA
        assert prestacao.encerrado_por == superusuario

        aceitar_prestacao(prestacao, superusuario, processo)
        prestacao.refresh_from_db()
        assert prestacao.estado == PrestacaoContasDiaria.ESTADO_ACEITA

    def test_aceita_nao_e_aceita_de_novo(self, diaria, superusuario, builder):
        from apps.verbas_indenizatorias.services.prestacao import aceitar_prestacao

        processo = builder.criar()
        prestacao = PrestacaoContasDiaria.objects.create(diaria=diaria)
        aceitar_prestacao(prestacao, superusuario, processo)
        prestacao.refresh_from_db()
        assert prestacao.encerrado_por == superusuario, "Aceitar a prestação aberta registra o encerramento."
        with pytest.raises(ValidationError, match="já foi aceita"):
            aceitar_prestacao(prestacao, superusuario, processo)


# ---------------------------------------------------------------------------
# Migração 0004: status (FK de catálogo / texto) -> estado (código)
# ---------------------------------------------------------------------------
ANTES = [("verbas_indenizatorias", "0003_remove_apostila_add_contingencia")]
DEPOIS = [("verbas_indenizatorias", "0004_estado_workflow")]


@pytest.mark.django_db(transaction=True)
class TestMigracao0004:
    def _migrar(self, alvo):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(alvo)
        return executor.loader.project_state(alvo).apps

    def _credor(self, apps, sufixo):
        """Id de um credor criado pelo modelo atual: a tabela de cadastros não volta com as verbas."""
        from apps.cadastros.models import Credor

        return Credor.objects.create(nome=f"Credor {sufixo}", cpf_cnpj=f"1234567890{sufixo}", tipo="PF").pk

    def _status(self, apps, rotulo):
        Status = apps.get_model("verbas_indenizatorias", "StatusChoicesVerbasIndenizatorias")
        return Status.objects.get_or_create(status_choice=rotulo)[0]

    def _diaria(self, apps, rotulo, sufixo, dia):
        saida = date(2026, 1, 1) + timedelta(days=dia)
        return apps.get_model("verbas_indenizatorias", "Diaria").objects.create(
            beneficiario_id=self._credor(apps, sufixo), tipo_solicitacao="INICIAL", data_saida=saida,
            data_retorno=saida, cidade_origem="A", cidade_destino="B", objetivo="x",
            quantidade_diarias=Decimal(1), status=self._status(apps, rotulo) if rotulo else None,
        )

    def _limpar(self):
        apps = self._migrar(ANTES)
        from apps.cadastros.models import Credor

        for nome in ("PrestacaoContasDiaria", "Diaria", "Jeton"):
            apps.get_model("verbas_indenizatorias", nome).objects.all().delete()
        self._migrar(MigrationExecutor(connection).loader.graph.leaf_nodes())
        Credor.objects.filter(nome__startswith="Credor ").delete()

    def test_copia_rotulo_para_codigo(self):
        try:
            apps = self._migrar(ANTES)
            enviada = self._diaria(apps, "ENVIADA PARA PAGAMENTO", "1", 0)
            cancelada = self._diaria(apps, "CANCELADO / ANULADO", "2", 10)
            Jeton = apps.get_model("verbas_indenizatorias", "Jeton")
            jeton = Jeton.objects.create(
                beneficiario_id=self._credor(apps, "3"), numero_sequencial="J-M", reuniao="1",
                data_evento=date(2026, 1, 1), valor_total=Decimal(1),
            )
            prestacao = apps.get_model("verbas_indenizatorias", "PrestacaoContasDiaria").objects.create(
                diaria=enviada, status="ENCERRADA",
            )

            apps = self._migrar(DEPOIS)
            Diaria_ = apps.get_model("verbas_indenizatorias", "Diaria")
            assert Diaria_.objects.get(pk=enviada.pk).estado == "enviada_pagamento"
            assert Diaria_.objects.get(pk=cancelada.pk).estado == "cancelado"
            assert Diaria_.objects.get(pk=enviada.pk).workflow_versao == "1"
            assert apps.get_model("verbas_indenizatorias", "Jeton").objects.get(pk=jeton.pk).estado == "rascunho"
            Prestacao = apps.get_model("verbas_indenizatorias", "PrestacaoContasDiaria")
            assert Prestacao.objects.get(pk=prestacao.pk).estado == "encerrada"
        finally:
            self._limpar()

    def test_rotulo_desconhecido_interrompe_a_migracao(self):
        try:
            apps = self._migrar(ANTES)
            self._diaria(apps, "STATUS INVENTADO", "4", 20)
            with pytest.raises(RuntimeError, match="STATUS INVENTADO"):
                self._migrar(DEPOIS)
        finally:
            self._limpar()
