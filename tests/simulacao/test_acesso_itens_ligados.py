"""Itens ligados a uma diária visível: o agente abre a prestação e o reembolso pelo número.

Achado da revisão das rodadas: o beneficiário tentava detalhar a própria prestação (prestacao:N, que a tela
da diária mostra) e recebia erro de permissão, embora no GeCap a prestação esteja na tela da sua diária.
"""

import pytest

from apps.pagamentos.domain_models import EstadoProcesso
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.services.prestacao import obter_ou_criar_prestacao
from simulacao.agentes import Kit
from tests.fabricas_verbas import diaria_veiculo_proprio

pytestmark = pytest.mark.django_db


class _KitComCaixa(Kit):
    """Kit mínimo: só a caixa (refs visíveis) importa para _objeto."""

    def __init__(self, visiveis):  # noqa: D107 — não monta política nem balcão
        self._visiveis = set(visiveis)

    def refs_visiveis(self):
        return self._visiveis


def _diaria_com_prestacao(builder):
    processo = builder.em_status(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
    diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.PAGA, processo=processo)
    return diaria, obter_ou_criar_prestacao(diaria)


def test_prestacao_da_diaria_visivel_abre(builder):
    diaria, prestacao = _diaria_com_prestacao(builder)
    kit = _KitComCaixa({f"diaria:{diaria.pk}"})
    assert kit._objeto(f"prestacao:{prestacao.pk}") == prestacao


def test_prestacao_de_diaria_fora_da_caixa_continua_negada(builder):
    _, prestacao = _diaria_com_prestacao(builder)
    outra, _ = _diaria_com_prestacao(builder)
    kit = _KitComCaixa({f"diaria:{outra.pk}"})
    with pytest.raises(PermissionError):
        kit._objeto(f"prestacao:{prestacao.pk}")
