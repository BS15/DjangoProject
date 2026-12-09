"""Integridade dos filtros de listagem (django-filters) de todos os apps.

Todo ``FilterSet`` do projeto herda de ``BaseStyledFilterSet``; este módulo os
descobre automaticamente e verifica, para cada um:

* sem parâmetros, o filtro não restringe nada (a listagem mostra tudo);
* todo campo do formulário recebe o estilo Bootstrap padronizado;
* nenhum filtro declarado levanta exceção com uma entrada típica digitada pelo
  usuário — uma exceção aqui é um HTTP 500 na tela de listagem. Entradas
  inválidas devem virar erro de formulário, nunca exceção de banco.

Um filtro novo entra na verificação sem nenhum ajuste neste arquivo.
"""

from __future__ import annotations

import django_filters
import pytest
from django.urls import reverse

# Importa os módulos para registrar as subclasses de BaseStyledFilterSet.
import apps.cadastros.filters
import apps.demandas.filters
import apps.pagamentos.filters
import apps.retencoes.filters
import apps.suprimentos.filters
import apps.valores_receber.filters
import apps.verbas_indenizatorias.filters  # noqa: F401
from commons.shared.filters import BaseStyledFilterSet

pytestmark = pytest.mark.integridade


def _filtersets_do_projeto():
    encontrados = set()
    pendentes = [BaseStyledFilterSet]
    while pendentes:
        for sub in pendentes.pop().__subclasses__():
            pendentes.append(sub)
            if sub.__module__.startswith("apps.") and sub.__module__.endswith(".filters"):
                encontrados.add(sub)
    return sorted(encontrados, key=lambda c: f"{c.__module__}.{c.__name__}")


FILTERSETS = _filtersets_do_projeto()


def _id(fs):
    return f"{fs.__module__.split('.')[1]}.{fs.__name__}"


def _entrada_tipica(nome, filtro) -> dict[str, str]:
    """Parâmetros GET que um usuário poderia enviar para o filtro ``nome``."""
    if isinstance(filtro, django_filters.DateFromToRangeFilter):
        return {f"{nome}_min": "2026-01-01", f"{nome}_max": "2026-12-31"}
    if isinstance(filtro, django_filters.RangeFilter):
        return {f"{nome}_min": "1", f"{nome}_max": "999"}
    if isinstance(filtro, (django_filters.DateFilter, django_filters.DateTimeFilter)):
        return {nome: "2026-01-01"}
    if isinstance(filtro, (django_filters.NumberFilter, django_filters.ModelChoiceFilter)):
        return {nome: "1"}
    if isinstance(filtro, django_filters.BooleanFilter):
        return {nome: "true"}
    if isinstance(filtro, django_filters.ChoiceFilter):
        return {nome: "qualquer"}
    # Campos de texto livre: o usuário digita um nome/termo.
    return {nome: "Fulano"}


def _casos_por_filtro():
    for fs in FILTERSETS:
        for nome, filtro in fs.base_filters.items():
            yield pytest.param(fs, nome, filtro, id=f"{_id(fs)}.{nome}")


def test_descoberta_encontra_os_filtros_de_todos_os_apps():
    apps_com_filtro = {fs.__module__.split(".")[1] for fs in FILTERSETS}
    assert apps_com_filtro == {"cadastros", "demandas", "pagamentos", "retencoes", "suprimentos", "valores_receber",
                               "verbas_indenizatorias"}


@pytest.mark.django_db
@pytest.mark.parametrize("filterset", FILTERSETS, ids=_id)
def test_sem_parametros_nao_restringe_a_listagem(filterset):
    queryset = filterset._meta.model.objects.all()
    filtro = filterset({}, queryset=queryset)

    assert filtro.is_valid()
    assert list(filtro.qs) == list(queryset)


@pytest.mark.django_db
@pytest.mark.parametrize("filterset", FILTERSETS, ids=_id)
def test_campos_recebem_estilo_bootstrap(filterset):
    filtro = filterset({}, queryset=filterset._meta.model.objects.none())

    assert filtro.form.fields, "FilterSet sem campos"
    for nome, campo in filtro.form.fields.items():
        assert "form-control" in campo.widget.attrs.get("class", ""), nome


@pytest.mark.django_db
@pytest.mark.parametrize("filterset", FILTERSETS, ids=_id)
def test_formulario_renderiza(filterset):
    html = filterset({}, queryset=filterset._meta.model.objects.none()).form.as_p()
    assert "<input" in html or "<select" in html


@pytest.mark.django_db
@pytest.mark.parametrize("filterset, nome, filtro", list(_casos_por_filtro()))
def test_entrada_tipica_nao_levanta_excecao(filterset, nome, filtro):
    """Entrada típica gera resultado ou erro de formulário — nunca exceção (HTTP 500)."""
    dados = _entrada_tipica(nome, filtro)
    instancia = filterset(dados, queryset=filterset._meta.model.objects.all())

    list(instancia.qs)


# ---------------------------------------------------------------------------
# Efeito visível ao usuário: o painel fiscal responde com os filtros aplicados.
# ---------------------------------------------------------------------------
@pytest.mark.django_db
@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"visao": "nf", "emitente": "Fulano"}, id="nf-emitente"),
        pytest.param({"visao": "individual", "emitente": "Fulano"}, id="individual-emitente"),
        pytest.param({"visao": "processo", "processo": "12a"}, id="processo-numero-invalido"),
        pytest.param({"visao": "nf", "processo": "12a"}, id="nf-numero-invalido"),
        pytest.param({"visao": "individual", "processo_lancamento": "12a"}, id="individual-numero-invalido"),
        pytest.param({"visao": "nf", "ano": "2026", "mes": "1"}, id="nf-competencia"),
        pytest.param({"visao": "processo", "processo": "1", "credor": "Fulano"}, id="processo-credor"),
        pytest.param({"visao": "individual", "nota_fiscal": "NF-1"}, id="individual-nota"),
    ],
)
def test_painel_impostos_com_filtros_responde_200(persona_factory, params):
    persona = persona_factory("fiscal", perms=["retencoes.pode_visualizar_retencoes"])

    resposta = persona.get(reverse("retencoes:impostos_list"), params)

    assert resposta.status_code == 200


@pytest.mark.django_db
@pytest.mark.parametrize(
    "params, campo",
    [
        ({"visao": "nf", "processo": "12a"}, "notas_fiscais"),
        ({"visao": "processo", "processo": "12a"}, "processos"),
        ({"visao": "individual", "processo_lancamento": "12a"}, "retencoes"),
    ],
    ids=["nf", "processo", "individual"],
)
def test_painel_impostos_numero_invalido_mostra_lista_vazia_e_erro(persona_factory, builder, params, campo):
    from decimal import Decimal

    from apps.retencoes.models import CodigosImposto, RetencaoImposto

    nota = builder.nota_fiscal(builder.criar())
    codigo = CodigosImposto.objects.create(codigo="FLT-X", is_active=True)
    RetencaoImposto.objects.create(nota_fiscal=nota, codigo=codigo, valor=Decimal("10.00"))
    persona = persona_factory("fiscal", perms=["retencoes.pode_visualizar_retencoes"])

    sem_filtro = persona.get(reverse("retencoes:impostos_list"), {"visao": params["visao"]})
    assert list(sem_filtro.context[campo]), "cenário precisa de registros visíveis sem filtro"

    resposta = persona.get(reverse("retencoes:impostos_list"), params)

    assert resposta.status_code == 200
    assert list(resposta.context[campo]) == []
    assert "invalid-feedback" in resposta.content.decode()
