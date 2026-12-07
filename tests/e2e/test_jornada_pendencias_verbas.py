"""Jornada: pendências do processo de verbas (verbas/editar_processo_verbas_pendencias.html).

"Adicionar Pendência" clona a linha vazia do formset (``__prefix__`` → índice) e incrementa
``TOTAL_FORMS``; o envio grava todas as linhas novas.
"""

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso
from apps.pagamentos.domain_models.catalogos import TiposPendencia
from tests.e2e.navegador_django import navegador

pytestmark = pytest.mark.django_db


def test_adicionar_linhas_e_salvar_pendencias(personas, builder):
    processo = builder.criar(EstadoProcesso.A_EMPENHAR, tipo="VERBAS INDENIZATÓRIAS")
    TiposPendencia.objects.get_or_create(tipo_pendencia="DOCUMENTO FALTANTE")  # catálogo vem do admin
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(
            reverse("verbas_indenizatorias:processo_verbas_edit_pendencias", kwargs={"pk": processo.pk})
        )
        page = pagina.page
        iniciais = int(page.input_value("#id_pendencia-TOTAL_FORMS"))

        for i in range(2):
            pagina.agir("adiciona linha", page.click, "#add-pendencia-btn")
            indice = iniciais + i
            seletor_tipo = f"select[name='pendencia-{indice}-tipo']"
            opcoes = page.locator(f"{seletor_tipo} option").evaluate_all(
                "els => els.map(e => e.value).filter(v => v)"
            )
            assert opcoes, "sem tipos de pendência para escolher"
            page.select_option(seletor_tipo, opcoes[0])
            page.fill(f"[name='pendencia-{indice}-descricao']", f"Pendência {i + 1} da jornada")
        assert page.input_value("#id_pendencia-TOTAL_FORMS") == str(iniciais + 2)

        pagina.agir("salva pendências", page.click, "#mainForm button[type=submit]")

        descricoes = set(processo.pendencias.values_list("descricao", flat=True))
        assert {"Pendência 1 da jornada", "Pendência 2 da jornada"} <= descricoes, page.inner_text("body")[:600]
        pagina.assert_sem_problemas()
