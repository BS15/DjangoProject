"""Reembolso de combustível cancelado, visto na tela da diária (achado da rodada 5 com agentes, C23).

Antes a linha dizia "km e valor a informar pelo contas a pagar" mesmo cancelado, sem motivo nem autor:
o beneficiário não sabia se ainda tinha algo a fazer.
"""

from decimal import Decimal

from django.urls import reverse

from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import ReembolsoCombustivel
from commons.workflow.carga import posicionar
from tests.conftest import mensagens
from tests.fabricas_verbas import diaria_veiculo_proprio

MOTIVO = "São José é limítrofe de Florianópolis: abaixo da distância mínima."


def test_tela_da_diaria_mostra_reembolso_cancelado_com_motivo_e_autor(builder, personas):
    diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.APROVADA)
    reembolso = ReembolsoCombustivel.objects.create(diaria=diaria, numero_sequencial="R-9",
                                                    preco_combustivel=Decimal("6.350"))
    posicionar(reembolso, EstadoVerba.APROVADA)
    operador = personas["operador"]
    url_diaria = reverse("verbas_indenizatorias:diaria_detail", args=[diaria.pk])
    assert "km e valor a informar pelo contas a pagar" in operador.get(url_diaria).content.decode()

    resposta = operador.post(reverse("verbas_indenizatorias:cancelar_reembolso_action", args=[reembolso.pk]),
                             {"justificativa": MOTIVO}, follow=True)
    reembolso.refresh_from_db()
    assert reembolso.estado == EstadoVerba.CANCELADO, mensagens(resposta)

    tela = operador.get(url_diaria).content.decode()
    assert "km e valor a informar pelo contas a pagar" not in tela
    assert "cancelado, não será pago" in tela
    assert "abaixo da distância mínima" in tela
    nome = operador.user.get_full_name() or operador.user.username
    assert f"por {nome}" in tela
