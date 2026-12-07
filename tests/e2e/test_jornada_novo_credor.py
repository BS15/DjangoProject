"""Jornada: cadastro de credor (cadastros/add_credor.html) com o backend real.

A máscara do CPF/CNPJ segue o tipo (PF/PJ) e o cadastro aceita o documento mascarado.
"""

import re

import pytest
from django.urls import reverse

from apps.cadastros.models import Credor
from tests.e2e.navegador_django import navegador

pytestmark = pytest.mark.django_db

CPF_VALIDO = "52998224725"
CNPJ_VALIDO = "11222333000181"


@pytest.fixture
def pagina(personas):
    with navegador(personas["admin"].client) as nav:
        pagina = nav.abrir(reverse("cadastros:credor_create"))
        yield pagina
        pagina.assert_sem_problemas()


@pytest.mark.parametrize(
    "tipo,digitos,mascarado",
    [("PF", CPF_VALIDO, "529.982.247-25"), ("PJ", CNPJ_VALIDO, "11.222.333/0001-81")],
)
def test_mascara_segue_o_tipo_e_cadastro_grava(pagina, tipo, digitos, mascarado):
    page = pagina.page
    pagina.agir("escolhe tipo", page.select_option, "#id_tipo", tipo)
    # Digitação com intervalo, como a de uma pessoa (sem ele a máscara embaralha os dígitos).
    pagina.agir("digita documento", page.locator("#id_cpf_cnpj").press_sequentially, digitos, delay=30)
    assert page.input_value("#id_cpf_cnpj") == mascarado

    page.fill("#id_nome", f"Credor {tipo} da Jornada")
    antes = Credor.objects.count()
    pagina.agir("salva credor", page.click, "#mainForm button[type=submit]")

    assert Credor.objects.count() == antes + 1, page.inner_text("body")[:600]
    credor = Credor.objects.latest("id")
    assert credor.tipo == tipo
    assert re.sub(r"\D", "", credor.cpf_cnpj) == digitos
