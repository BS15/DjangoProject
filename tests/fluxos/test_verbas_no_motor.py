"""Verbas indenizatórias e prestação de contas sobre o motor de workflow (Fase 3): prestação."""

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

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
