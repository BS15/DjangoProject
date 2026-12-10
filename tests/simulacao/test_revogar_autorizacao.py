"""O Balcão revoga o envio de um processo autorizado pela tela genérica do Hub."""

import pytest

from apps.pagamentos.domain_models import EstadoProcesso as S
from simulacao.balcao import Balcao

pytestmark = pytest.mark.django_db


def test_balcao_revoga_autorizacao_pelo_hub(builder, personas):
    processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
    processo.transicionar("autorizar", personas["ordenador"].user)
    processo.refresh_from_db()
    assert "revogar_autorizacao" in Balcao.ACOES_MAPEADAS

    resultado = Balcao("operador", personas["operador"].user).revogar_autorizacao(processo, "destino mudou")

    assert resultado.ok, resultado
    assert resultado.mudou_estado
    processo.refresh_from_db()
    assert processo.estado == "a_pagar_pendente_autorizacao"
