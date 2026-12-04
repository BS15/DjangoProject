"""EFD-Reinf — geração de lotes (docs/modulos/modulo_fiscal.md, dicionarios_operacionais.md).

Testa o serviço ``gerar_lotes_reinf`` diretamente: o conteúdo dos XMLs é o que vai à Receita.
"""

import xml.etree.ElementTree as ET
from datetime import date
from decimal import Decimal

import pytest

from apps.retencoes.models import CodigosImposto, DadosContribuinte, RetencaoImposto
from apps.retencoes.services import gerar_lotes_reinf
from tests.conftest import ProcessoBuilder

pytestmark = pytest.mark.django_db

CNPJ_ORGAO = "11222333000181"
COMPETENCIA = date(2026, 2, 1)


@pytest.fixture
def contribuinte(db):
    return DadosContribuinte.objects.create(cnpj=CNPJ_ORGAO, razao_social="Órgão Teste")


@pytest.fixture
def retencao_reinf(db, contribuinte):
    builder = ProcessoBuilder()

    def criar(*, serie="S4000", tipo_credor="PJ", documento="45997418000153"):
        codigo, _ = CodigosImposto.objects.get_or_create(
            codigo=f"R{serie}", defaults={"serie_reinf": serie, "natureza_rendimento": "17001",
                                          "regra_competencia": "emissao"},
        )
        prestador = builder.credor(tipo=tipo_credor, cpf_cnpj=documento)
        processo = builder.criar("A PAGAR - PENDENTE AUTORIZAÇÃO")
        nota = builder.nota_fiscal(processo, valor=Decimal("1000.00"))
        nota.nome_emitente = prestador
        nota.data_emissao = date(2026, 2, 10)
        nota.save()
        return RetencaoImposto.objects.create(
            nota_fiscal=nota, beneficiario=prestador, codigo=codigo, valor=Decimal("15.00"),
            rendimento_tributavel=Decimal("1000.00"),
        )
    return criar


def _xmls():
    return gerar_lotes_reinf(COMPETENCIA.month, COMPETENCIA.year)


def _evento(xml_texto):
    raiz = ET.fromstring(xml_texto)
    return next(iter(raiz))


def test_gera_lotes_para_competencia(retencao_reinf):
    retencao_reinf()
    xmls = _xmls()
    assert "R-1000_Cadastro_Empresa.xml" in xmls
    assert any(nome.startswith("Federais_R4020/R4020_CNPJ_") for nome in xmls)


@pytest.mark.known_bug("BUG-046")
def test_pessoa_fisica_nao_vai_para_evento_de_pessoa_juridica(retencao_reinf):
    retencao_reinf(tipo_credor="PF", documento="52998224725")
    xmls = _xmls()
    assert not any("52998224725" in nome and "R4020" in nome for nome in xmls)


@pytest.mark.known_bug("BUG-047")
@pytest.mark.parametrize("serie,pasta", [("S4000", "Federais_R4020/R4020_"), ("S2000", "INSS_R2010/R2010_")])
def test_evento_tem_id(retencao_reinf, serie, pasta):
    retencao_reinf(serie=serie)
    xml_evento = next(v for k, v in _xmls().items() if k.startswith(pasta))
    assert _evento(xml_evento).get("Id")


@pytest.mark.known_bug("BUG-047")
def test_ambiente_reinf_e_configuravel(retencao_reinf, settings):
    settings.REINF_TP_AMB = "1"
    retencao_reinf()
    xml_evento = next(v for k, v in _xmls().items() if k.startswith("Federais_R4020/R4020_"))
    assert _evento(xml_evento).find("{*}ideEvento/{*}tpAmb").text == "1"


@pytest.mark.known_bug("BUG-051")
def test_r4020_identifica_o_prestador(retencao_reinf):
    retencao_reinf(documento="45997418000153")
    xml_evento = next(v for k, v in _xmls().items() if k.startswith("Federais_R4020/R4020_"))
    assert _evento(xml_evento).find("{*}idePJ/{*}cnpjPrestador").text == "45997418000153"


@pytest.mark.known_bug("BUG-051")
def test_r2010_identifica_o_prestador(retencao_reinf):
    retencao_reinf(serie="S2000", documento="45997418000153")
    xml_evento = next(v for k, v in _xmls().items() if k.startswith("INSS_R2010/R2010_"))
    assert "45997418000153" in xml_evento.replace(CNPJ_ORGAO, "")


@pytest.mark.known_bug("BUG-054")
def test_botao_gerar_lote_do_painel_funciona(retencao_reinf, persona_factory):
    """O formulário do painel envia a competência que ele mesmo exibe."""
    from django.urls import reverse

    retencao_reinf()
    operador = persona_factory("reinf", grupos=["OPERADOR(A) DE RETENÇÕES"])
    painel = operador.get(reverse("retencoes:reinf_list"), {"mes": "2", "ano": "2026"})
    assert painel.status_code == 200
    resposta = operador.post(reverse("retencoes:gerar_lote_reinf_action"),
                             {"competencia": painel.context["competencia_atual"]})
    assert resposta.status_code == 200, resposta.content[:200]
    assert resposta["Content-Type"] == "application/zip"
