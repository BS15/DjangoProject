"""Guardas e condições nativas, isoladas, e regras do catálogo."""

from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from commons.workflow.guardas import campos, relacoes
from commons.workflow.registro import CATALOGO, guarda


def _obj(**kw):
    return NS(**kw)


class _Item(NS):
    def __str__(self):
        return self.nome


def test_campo_preenchido_e_valor_positivo():
    assert campos.campo_preenchido(_obj(a=""), campo="a") == ["Preencha 'a'."]
    assert campos.campo_preenchido(_obj(a="x"), campo="a") == []
    assert campos.campo_preenchido(_obj(a=None), campo="a", mensagem="Faltou A") == ["Faltou A"]
    assert campos.valor_positivo(_obj(v=Decimal(0)), campo="v")
    assert campos.valor_positivo(_obj(v=None), campo="v")
    assert campos.valor_positivo(_obj(v=Decimal("0.01")), campo="v") == []


def test_caminho_pontilhado_e_elo_nulo():
    assert campos.campo_preenchido(_obj(credor=_obj(nome="ACME")), campo="credor.nome") == []
    assert campos.campo_preenchido(_obj(credor=None), campo="credor.nome") == ["Preencha 'credor.nome'."]


def test_condicoes():
    o = _obj(tipo="SUPRIMENTO DE FUNDOS", valor=Decimal(5000), urgente=True)
    assert campos.campo_igual(o, campo="urgente", valor=True)
    assert campos.campo_maior_que(o, campo="valor", limite="1000")
    assert not campos.campo_maior_que(o, campo="valor", limite=5000)
    assert campos.campo_contem(o, campo="tipo", texto="suprimento")


def test_guardas_de_relacao():
    itens = [_Item(nome="NF-1", ok=True, v=Decimal(10)), _Item(nome="NF-2", ok=False, v=Decimal(0))]
    o = _obj(itens=itens, total=Decimal(10))
    assert relacoes.exige_relacao(o, relacao="itens", minimo=3)
    assert relacoes.exige_relacao(o, relacao="itens", minimo=2) == []
    assert relacoes.todos_verdadeiros(o, relacao="itens", campo="ok") == ["Itens de 'itens' sem 'ok': NF-2."]
    assert relacoes.valores_positivos(o, relacao="itens", campos=["v"]) == ["Itens de 'itens' com valor inválido (<= 0): NF-2."]
    assert relacoes.soma_confere(o, relacao="itens", campo="v", alvo="total") == []
    o.total = Decimal("10.02")
    assert "diferença 0.02" in relacoes.soma_confere(o, relacao="itens", campo="v", alvo="total")[0]


def test_lista_longa_e_resumida():
    o = _obj(itens=[_Item(nome=f"I{i}", ok=False) for i in range(8)])
    assert relacoes.todos_verdadeiros(o, relacao="itens", campo="ok")[0].endswith("I4 e mais 3.")


def test_nome_duplicado_no_catalogo_e_recusado():
    with pytest.raises(ValueError, match="já registrada"):
        @guarda("campo_preenchido")
        def outra(obj, *, campo):
            return []


def test_catalogo_nativo_registrado():
    assert {"campo_preenchido", "valor_positivo", "exige_relacao", "todos_verdadeiros",
            "valores_positivos", "soma_confere"} <= set(CATALOGO.guardas)
    assert {"campo_igual", "campo_maior_que", "campo_contem"} <= set(CATALOGO.condicoes)
