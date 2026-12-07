"""Jornada: hub da diária (verbas/gerenciar_diaria.html) com o backend real.

Os formulários de ação copiam o ``csrftoken`` do cookie antes de enviar (``data-csrf-sync``); sem
cookie, avisam e não enviam. Aqui o fluxo feliz: rascunho → "Solicitar Autorização".
"""

from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import Diaria
from commons.workflow.carga import posicionar
from tests.e2e.navegador_django import navegador

pytestmark = pytest.mark.django_db


@pytest.fixture
def diaria(builder, personas):
    d = Diaria(
        beneficiario=builder.credor(tipo="PF"), proponente=personas["admin"].user, tipo_solicitacao="INICIAL",
        data_saida=date(2026, 7, 1), data_retorno=date(2026, 7, 2), cidade_origem="FLORIANOPOLIS",
        cidade_destino="LAGES", objetivo="Fiscalização", quantidade_diarias=Decimal("1.5"),
        valor_total=Decimal("450.00"),
    )
    d._bypass_domain_seal = True
    posicionar(d, EstadoVerba.RASCUNHO)
    return d


def test_solicitar_autorizacao_envia_com_csrf_do_cookie(personas, diaria):
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("verbas_indenizatorias:diaria_detail", kwargs={"pk": diaria.pk}))
        page = pagina.page
        assert "csrftoken=" in page.evaluate("document.cookie")

        pagina.agir("solicita autorização", page.click, "form[data-csrf-sync='true'] button[type=submit]")

        assert not pagina.visita.dialogos, pagina.visita.dialogos
        diaria.refresh_from_db()
        assert diaria.estado == EstadoVerba.SOLICITADA
        pagina.assert_sem_problemas()
