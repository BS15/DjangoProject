"""Comportamento dos filtros de listagem: cada critério devolve os registros certos.

Complementa ``tests/integridade/test_filtros_listagem.py`` (que só garante que
nenhum filtro quebra) verificando o resultado de cada critério relevante.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from apps.cadastros.filters import CredorFilter
from apps.cadastros.models import Credor
from apps.pagamentos.domain_models import Contingencia, EstadoProcesso, Processo
from apps.pagamentos.filters import (
    AEmpenharFilter,
    ArquivamentoFilter,
    ContingenciaFilter,
    DevolucaoFilter,
    ProcessoFilter,
)
from apps.retencoes.filters import (
    DocumentoFiscalFilter,
    RetencaoIndividualFilter,
    RetencaoNotaFilter,
    RetencaoProcessoFilter,
)
from apps.retencoes.models import (
    CodigosImposto,
    DocumentoFiscal,
    RetencaoImposto,
    StatusChoicesRetencoes,
)


def _ids(qs):
    return sorted(obj.pk for obj in qs)


def _filtrar(filterset, dados, queryset):
    filtro = filterset(dados, queryset=queryset)
    assert filtro.is_valid(), filtro.errors
    return _ids(filtro.qs)


# ---------------------------------------------------------------------------
# Processos (ProcessoFilter / ArquivamentoFilter / AEmpenharFilter)
# ---------------------------------------------------------------------------
@pytest.fixture
def processos(builder):
    """Dois processos distintos em credor, empenho, datas e valores."""
    a = builder.criar(credor=builder.credor(nome="Papelaria Alfa"), valor=Decimal("500.00"))
    builder.documento_orcamentario(a, numero="2026NE000111")

    b = builder.criar(credor=builder.credor(nome="Construtora Beta"), valor=Decimal("5000.00"))
    Processo.objects.filter(pk=b.pk).update(data_pagamento=date(2026, 6, 15))  # a: 2026-02-01
    emp_b = builder.documento_orcamentario(b, numero="2025NE000999")
    emp_b.ano_exercicio = 2025
    emp_b.data_empenho = date(2025, 11, 20)
    emp_b.save()
    return a, b


@pytest.mark.parametrize(
    "dados, esperado",
    [
        ({"credor_nome": "alfa"}, "a"),
        ({"n_nota_empenho": "000999"}, "b"),
        ({"ano_exercicio": "2025"}, "b"),
        ({"data_empenho_min": "2026-01-01"}, "a"),
        ({"data_empenho_max": "2025-12-31"}, "b"),
        ({"data_pagamento_min": "2026-05-01", "data_pagamento_max": "2026-06-30"}, "b"),
        ({"valor_liquido_min": "1000"}, "b"),
        ({"valor_bruto_max": "1000"}, "a"),
        ({}, "ab"),
    ],
)
def test_processo_filter(processos, dados, esperado):
    a, b = processos
    por_letra = {"a": a.pk, "b": b.pk}

    assert _filtrar(ProcessoFilter, dados, Processo.objects.all()) == sorted(por_letra[x] for x in esperado)


def test_processo_filter_nao_duplica_com_varios_empenhos(builder, processos):
    a, _ = processos
    builder.documento_orcamentario(a, numero="2026NE000112")

    assert _filtrar(ProcessoFilter, {"n_nota_empenho": "2026NE"}, Processo.objects.all()) == [a.pk]
    assert _filtrar(ProcessoFilter, {"ano_exercicio": "2026"}, Processo.objects.all()) == [a.pk]
    assert _filtrar(ProcessoFilter, {"data_empenho_min": "2026-01-01"}, Processo.objects.all()) == [a.pk]


def test_processo_filter_ano_exercicio_invalido_vira_erro_de_formulario(processos):
    filtro = ProcessoFilter({"ano_exercicio": "dois mil"}, queryset=Processo.objects.all())

    assert not filtro.is_valid()
    assert "ano_exercicio" in filtro.errors


@pytest.mark.parametrize(
    "dados, esperado",
    [
        ({"credor_nome": "BETA"}, "b"),
        ({"n_nota_empenho": "000111"}, "a"),
        ({"valor_liquido_max": "600"}, "a"),
        ({"data_pagamento_max": "2026-03-01"}, "a"),
    ],
)
def test_arquivamento_filter(processos, dados, esperado):
    a, b = processos
    por_letra = {"a": a.pk, "b": b.pk}

    assert _filtrar(ArquivamentoFilter, dados, Processo.objects.all()) == [por_letra[x] for x in esperado]


def test_arquivamento_filter_expoe_apenas_criterios_operacionais():
    assert set(ArquivamentoFilter.base_filters) == {
        "credor_nome", "n_nota_empenho", "data_pagamento", "valor_liquido",
    }


def test_a_empenhar_nao_herda_filtros_automaticos_do_modelo():
    # Sem empenho, pagamento nem status: a fila só tem processos em A EMPENHAR, sem documento orçamentário.
    sem_efeito_na_fila = {"n_nota_empenho", "ano_exercicio", "data_empenho", "data_pagamento", "estado"}
    declarados_na_base = set(ProcessoFilter.declared_filters)
    assert set(AEmpenharFilter.base_filters) == (declarados_na_base - sem_efeito_na_fila) | {"tipo_pagamento"}


def test_a_empenhar_filtra_por_tipo_de_pagamento(builder):
    contas = builder.criar(EstadoProcesso.A_EMPENHAR, tipo="CONTAS FIXAS")
    builder.criar(EstadoProcesso.A_EMPENHAR, tipo="VERBAS INDENIZATÓRIAS")

    resultado = _filtrar(
        AEmpenharFilter, {"tipo_pagamento": contas.tipo_pagamento_id}, Processo.objects.all()
    )

    assert resultado == [contas.pk]


def test_a_empenhar_lista_apenas_tipos_de_pagamento_ativos(builder):
    ativo = builder.tipo_pagamento("CONTAS FIXAS")
    inativo = builder.tipo_pagamento("TIPO DESATIVADO")
    inativo.ativo = False
    inativo.save()

    opcoes = AEmpenharFilter({}, queryset=Processo.objects.none()).form.fields["tipo_pagamento"].queryset

    assert ativo in opcoes
    assert inativo not in opcoes


# ---------------------------------------------------------------------------
# Suporte (Devolução / Contingência)
# ---------------------------------------------------------------------------
def test_devolucao_filter_usa_input_date_nativo(db):
    from apps.pagamentos.domain_models import Devolucao

    campos = DevolucaoFilter({}, queryset=Devolucao.objects.none()).form.fields

    assert campos["data_devolucao__gte"].widget.attrs["type"] == "date"
    assert campos["data_devolucao__lte"].widget.attrs["type"] == "date"
    assert "form-control" in campos["data_devolucao__gte"].widget.attrs["class"]


def test_contingencia_filter_por_status_e_solicitante(builder, persona_factory):
    ana = persona_factory("ana").user
    bruno = persona_factory("bruno").user
    processo = builder.criar()
    pendente = Contingencia.objects.create(processo=processo, solicitante=ana, justificativa="x",
                                           dados_propostos={}, status="PENDENTE_SUPERVISOR")
    aprovada = Contingencia.objects.create(processo=processo, solicitante=bruno, justificativa="y",
                                           dados_propostos={}, status="APROVADA")
    qs = Contingencia.objects.all()

    assert _filtrar(ContingenciaFilter, {"status": "APROVADA"}, qs) == [aprovada.pk]
    assert _filtrar(ContingenciaFilter, {"solicitante__username": "ana_"}, qs) == [pendente.pk]
    assert _filtrar(ContingenciaFilter, {"processo__id": processo.pk}, qs) == _ids([pendente, aprovada])


def test_contingencia_filter_rejeita_status_fora_do_catalogo(db):
    filtro = ContingenciaFilter({"status": "INEXISTENTE"}, queryset=Contingencia.objects.none())

    assert not filtro.is_valid()


# ---------------------------------------------------------------------------
# Credores
# ---------------------------------------------------------------------------
def test_credor_filter(db):
    pf = Credor.objects.create(nome="Maria Souza", cpf_cnpj="52998224725", tipo="PF")
    pj = Credor.objects.create(nome="Souza Engenharia", cpf_cnpj="11222333000181", tipo="PJ", ativo=False)
    qs = Credor.objects.all()

    assert _filtrar(CredorFilter, {"nome": "souza"}, qs) == _ids([pf, pj])
    assert _filtrar(CredorFilter, {"cpf_cnpj": "222333"}, qs) == [pj.pk]
    assert _filtrar(CredorFilter, {"tipo": "PF"}, qs) == [pf.pk]
    assert _filtrar(CredorFilter, {"ativo": "false"}, qs) == [pj.pk]


# ---------------------------------------------------------------------------
# Retenções (painel fiscal)
# ---------------------------------------------------------------------------
@pytest.fixture
def cenario_fiscal(builder):
    """Duas notas em processos distintos, com retenções de códigos/status diferentes."""
    ir = CodigosImposto.objects.create(codigo="FLT-IR", is_active=True)
    iss = CodigosImposto.objects.create(codigo="FLT-ISS", is_active=True)
    aberta, _ = StatusChoicesRetencoes.objects.get_or_create(status_choice="FLT ABERTA", defaults={"is_active": True})
    paga, _ = StatusChoicesRetencoes.objects.get_or_create(status_choice="FLT PAGA", defaults={"is_active": True})

    emitente_a = builder.credor(nome="Gráfica Aurora", tipo="PJ")
    emitente_b = builder.credor(nome="Limpeza Boreal", tipo="PJ")
    proc_a = builder.criar(credor=emitente_a)
    proc_b = builder.criar(credor=emitente_b)

    nf_a = builder.nota_fiscal(proc_a, atestada=True)
    nf_a.nome_emitente = emitente_a
    nf_a.numero_nota_fiscal = "NF-1001"
    nf_a.data_emissao = date(2026, 1, 5)
    nf_a.save()

    nf_b = builder.nota_fiscal(proc_b, atestada=False)
    nf_b.nome_emitente = emitente_b
    nf_b.numero_nota_fiscal = "NF-2002"
    nf_b.data_emissao = date(2026, 4, 9)
    nf_b.save()

    ret_a = RetencaoImposto.objects.create(nota_fiscal=nf_a, beneficiario=emitente_a, codigo=ir,
                                           valor=Decimal("15.00"), status=aberta)
    ret_b = RetencaoImposto.objects.create(nota_fiscal=nf_b, beneficiario=emitente_b, codigo=iss,
                                           valor=Decimal("25.00"), status=paga)
    return {
        "ir": ir, "iss": iss, "aberta": aberta, "paga": paga,
        "emitente_a": emitente_a, "proc_a": proc_a, "proc_b": proc_b,
        "nf_a": nf_a, "nf_b": nf_b, "ret_a": ret_a, "ret_b": ret_b,
    }


def test_retencao_nota_filter(cenario_fiscal):
    c = cenario_fiscal
    qs = DocumentoFiscal.objects.all()

    assert _filtrar(RetencaoNotaFilter, {"mes": "4", "ano": "2026"}, qs) == [c["nf_b"].pk]
    assert _filtrar(RetencaoNotaFilter, {"processo": str(c["proc_a"].pk)}, qs) == [c["nf_a"].pk]
    assert _filtrar(RetencaoNotaFilter, {"imposto": c["iss"].pk}, qs) == [c["nf_b"].pk]
    assert _filtrar(RetencaoNotaFilter, {"status": c["aberta"].pk}, qs) == [c["nf_a"].pk]
    assert _filtrar(RetencaoNotaFilter, {"beneficiario": c["emitente_a"].pk}, qs) == [c["nf_a"].pk]
    assert _filtrar(RetencaoNotaFilter, {"emitente": "AURORA"}, qs) == [c["nf_a"].pk]


def test_retencao_processo_filter(cenario_fiscal):
    c = cenario_fiscal
    qs = Processo.objects.filter(pk__in=[c["proc_a"].pk, c["proc_b"].pk])

    assert _filtrar(RetencaoProcessoFilter, {"credor": "boreal"}, qs) == [c["proc_b"].pk]
    assert _filtrar(RetencaoProcessoFilter, {"processo": str(c["proc_a"].pk)}, qs) == [c["proc_a"].pk]
    assert _filtrar(RetencaoProcessoFilter, {"mes": "1"}, qs) == [c["proc_a"].pk]
    assert _filtrar(RetencaoProcessoFilter, {"status": c["paga"].pk}, qs) == [c["proc_b"].pk]


def test_retencao_individual_filter(cenario_fiscal):
    c = cenario_fiscal
    qs = RetencaoImposto.objects.all()

    assert _filtrar(RetencaoIndividualFilter, {"nota_fiscal": "1001"}, qs) == [c["ret_a"].pk]
    assert _filtrar(RetencaoIndividualFilter, {"processo_lancamento": str(c["proc_b"].pk)}, qs) == [c["ret_b"].pk]
    assert _filtrar(RetencaoIndividualFilter, {"imposto": c["ir"].pk}, qs) == [c["ret_a"].pk]
    assert _filtrar(RetencaoIndividualFilter, {"ano": "2026", "mes": "4"}, qs) == [c["ret_b"].pk]
    assert _filtrar(RetencaoIndividualFilter, {"emitente": "boreal"}, qs) == [c["ret_b"].pk]


@pytest.mark.parametrize(
    "filterset, campo, model",
    [
        (RetencaoNotaFilter, "processo", DocumentoFiscal),
        (RetencaoProcessoFilter, "processo", Processo),
        (RetencaoIndividualFilter, "processo_lancamento", RetencaoImposto),
    ],
)
def test_numero_do_processo_invalido_devolve_lista_vazia(cenario_fiscal, filterset, campo, model):
    filtro = filterset({campo: "12a"}, queryset=model.objects.all())

    assert model.objects.exists()
    assert not filtro.is_valid()
    assert campo in filtro.errors
    assert list(filtro.qs) == []


def test_erro_em_outro_campo_nao_esvazia_a_lista(cenario_fiscal):
    """Só o nº do processo é estrito; os demais campos inválidos seguem ignorados."""
    filtro = RetencaoIndividualFilter({"mes": "abril"}, queryset=RetencaoImposto.objects.all())

    assert "mes" in filtro.errors
    assert filtro.qs.count() == 2


def test_filtros_fiscais_ocultam_codigos_e_status_inativos(cenario_fiscal):
    c = cenario_fiscal
    c["iss"].is_active = False
    c["iss"].save()

    campos = RetencaoIndividualFilter({}, queryset=RetencaoImposto.objects.none()).form.fields

    assert c["ir"] in campos["imposto"].queryset
    assert c["iss"] not in campos["imposto"].queryset


def test_documento_fiscal_filter(cenario_fiscal):
    c = cenario_fiscal
    qs = DocumentoFiscal.objects.all()

    assert _filtrar(DocumentoFiscalFilter, {"numero_nota_fiscal": "2002"}, qs) == [c["nf_b"].pk]
    assert _filtrar(DocumentoFiscalFilter, {"nome_emitente__nome": "aurora"}, qs) == [c["nf_a"].pk]
    assert _filtrar(DocumentoFiscalFilter, {"atestada": "false"}, qs) == [c["nf_b"].pk]


def test_contingencia_filter_por_data_ignora_hora(builder, persona_factory):
    from datetime import timedelta

    from django.utils import timezone

    ana = persona_factory("ana").user
    processo = builder.criar()
    c = Contingencia.objects.create(processo=processo, solicitante=ana, justificativa="x",
                                    dados_propostos={}, status="PENDENTE_SUPERVISOR")
    hoje = timezone.localdate(c.data_solicitacao)
    qs = Contingencia.objects.all()

    assert _filtrar(ContingenciaFilter, {"data_solicitacao": hoje.isoformat()}, qs) == [c.pk]
    assert _filtrar(ContingenciaFilter, {"data_solicitacao": (hoje - timedelta(days=1)).isoformat()}, qs) == []
