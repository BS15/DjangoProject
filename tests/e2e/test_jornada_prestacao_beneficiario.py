"""Jornada: o beneficiário presta contas da própria diária (verbas/gerenciar_prestacao.html).

Ele parte de "Minhas prestações", anexa o comprovante pelo editor de documentos (JS), confirma o resumo,
salva e encerra (confirm). Regressão: sem o campo ``next``, as ações da prestação redirecionavam para uma
rota inexistente (``gerenciar_prestacao``) e davam erro 500.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.pagamentos.models import TiposDocumento
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import Diaria, PrestacaoContasDiaria
from commons.workflow.carga import posicionar
from tests.conftest import pdf_bytes
from tests.e2e.navegador_django import navegador

pytestmark = pytest.mark.django_db


@pytest.fixture
def beneficiario(persona_factory):
    return persona_factory("beneficiario_e2e", perms=["verbas_indenizatorias.pode_visualizar_verbas"])


@pytest.fixture
def diaria(builder, beneficiario):
    credor = builder.credor(tipo="PF", nome="Conselheiro da Jornada", usuario=beneficiario.user)
    diaria = Diaria(
        beneficiario=credor, tipo_solicitacao="INICIAL", data_saida=date(2026, 9, 1),
        data_retorno=date(2026, 9, 2), cidade_origem="FLORIANOPOLIS", cidade_destino="JOINVILLE",
        objetivo="Fiscalização", quantidade_diarias=Decimal("1.5"), valor_total=Decimal("450.00"),
    )
    posicionar(diaria, EstadoVerba.PAGA)
    return diaria


def test_beneficiario_anexa_comprovante_e_encerra(beneficiario, diaria):
    tipo = TiposDocumento.objects.get(
        ativo=True, tipo_documento="COMPROVANTE DE HOSPEDAGEM",
        tipo_pagamento__tipo_pagamento__iexact="VERBAS INDENIZATÓRIAS",
    )

    with navegador(beneficiario.client) as nav:
        pagina = nav.abrir(reverse("verbas_indenizatorias:minha_prestacao_list"))
        page = pagina.page
        url = reverse("verbas_indenizatorias:prestacao_diaria_detail", args=[diaria.pk])
        pagina.agir("abre a prestação", page.click, f"a[href='{url}']")

        pagina.agir("adiciona documento", page.click, ".add-doc-row-btn")
        linha = "#document-list-comprovante .document-row:last-child"
        pagina.agir("escolhe o tipo", page.select_option, f"{linha} select[name$='-tipo']", str(tipo.pk))
        # Arquivo em memória: com caminho em disco o Chromium não repassa o conteúdo à rota interceptada.
        pagina.agir("anexa o PDF", page.set_input_files, f"{linha} input[type=file][name$='-arquivo']",
                    files=[{"name": "hotel.pdf", "mimeType": "application/pdf", "buffer": pdf_bytes()}])
        pagina.agir("salva", page.click, "text=Salvar Comprovantes")
        pagina.agir("confirma o resumo", page.click, "text=Confirmar e salvar")
        assert "Comprovantes atualizados com sucesso" in page.inner_text("body")
        prestacao = PrestacaoContasDiaria.objects.get(diaria=diaria)
        assert prestacao.documentos.count() == 1

        pagina.agir("encerra", page.click, "text=Encerrar Prestação")
        assert "Prestação de contas encerrada com sucesso" in page.inner_text("body")
        pagina.assert_sem_problemas()

    prestacao.refresh_from_db()
    assert prestacao.estado == PrestacaoContasDiaria.ESTADO_ENCERRADA
