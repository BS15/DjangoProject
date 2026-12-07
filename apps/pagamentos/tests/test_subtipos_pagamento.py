"""Subtipos de pagamento: documentos oferecidos, validação de coerência e formulário da capa."""

import pytest
from django.core.exceptions import ValidationError

from apps.pagamentos.domain_models import SubtiposPagamento, TiposDocumento
from apps.pagamentos.forms import ProcessoForm
from apps.pagamentos.services.revisao_fluxo import obter_tipos_documento_para_processo

pytestmark = pytest.mark.django_db


@pytest.fixture
def cenario(processo_factory, tipo_documento_factory):
    processo = processo_factory()
    tipo = processo.tipo_pagamento
    ferias = SubtiposPagamento.objects.create(tipo_pagamento=tipo, subtipo_pagamento="FÉRIAS")
    salario = SubtiposPagamento.objects.create(tipo_pagamento=tipo, subtipo_pagamento="SALÁRIO")
    docs = {
        "geral": tipo_documento_factory("GERAL"),
        "tipo": tipo_documento_factory("DO TIPO", tipo_pagamento=tipo),
        "ferias": TiposDocumento.objects.create(
            tipo_documento="RECIBO DE FÉRIAS", tipo_pagamento=tipo, subtipo_pagamento=ferias
        ),
        "salario": TiposDocumento.objects.create(
            tipo_documento="RELAÇÃO DA FOLHA", tipo_pagamento=tipo, subtipo_pagamento=salario
        ),
    }
    return processo, ferias, salario, docs


def _nomes(processo):
    return set(obter_tipos_documento_para_processo(processo).values_list("tipo_documento", flat=True))


def test_sem_subtipo_oferece_gerais_e_do_tipo(cenario):
    processo, _, _, _ = cenario
    assert _nomes(processo) >= {"GERAL", "DO TIPO"}
    assert not _nomes(processo) & {"RECIBO DE FÉRIAS", "RELAÇÃO DA FOLHA"}


def test_com_subtipo_soma_so_os_documentos_do_subtipo(cenario):
    processo, ferias, _, _ = cenario
    processo.subtipo_pagamento = ferias
    assert _nomes(processo) >= {"GERAL", "DO TIPO", "RECIBO DE FÉRIAS"}
    assert "RELAÇÃO DA FOLHA" not in _nomes(processo)


def test_processo_rejeita_subtipo_de_outro_tipo(cenario, processo_factory):
    processo, _, _, _ = cenario
    outro = processo_factory()
    alheio = SubtiposPagamento.objects.create(tipo_pagamento=outro.tipo_pagamento, subtipo_pagamento="X")
    processo.subtipo_pagamento = alheio
    with pytest.raises(ValidationError) as exc:
        processo.clean()
    assert "subtipo_pagamento" in exc.value.message_dict


def test_tipo_documento_herda_tipo_do_subtipo_e_rejeita_divergente(cenario, processo_factory):
    _, ferias, _, _ = cenario
    doc = TiposDocumento(tipo_documento="NOVO", subtipo_pagamento=ferias)
    doc.clean()
    assert doc.tipo_pagamento_id == ferias.tipo_pagamento_id

    outro_tipo = processo_factory().tipo_pagamento
    divergente = TiposDocumento(tipo_documento="NOVO", tipo_pagamento=outro_tipo, subtipo_pagamento=ferias)
    with pytest.raises(ValidationError):
        divergente.clean()


def test_formulario_marca_subtipos_com_o_tipo(cenario):
    processo, ferias, _, _ = cenario
    form = ProcessoForm(instance=processo, prefix="processo")
    html = str(form["subtipo_pagamento"])
    assert f'data-tipo="{ferias.tipo_pagamento_id}"' in html
    assert "data-subtipo-pagamento" in html


def test_formulario_esconde_subtipo_inativo_salvo_o_atual(cenario):
    processo, ferias, salario, _ = cenario
    salario.ativo = False
    salario.save()
    form = ProcessoForm(instance=processo, prefix="processo")
    assert salario not in form.fields["subtipo_pagamento"].queryset

    processo.subtipo_pagamento = salario
    form = ProcessoForm(instance=processo, prefix="processo")
    assert salario in form.fields["subtipo_pagamento"].queryset
    assert ferias in form.fields["subtipo_pagamento"].queryset
