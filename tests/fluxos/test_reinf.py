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
        processo = builder.criar("a_pagar_pendente_autorizacao")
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


def test_pessoa_fisica_nao_vai_para_evento_de_pessoa_juridica(retencao_reinf):
    """PF exige R-4010 (ainda não suportado): a geração recusa em vez de declarar no R-4020."""
    retencao_reinf(tipo_credor="PF", documento="52998224725")
    with pytest.raises(ValueError, match="R-4010"):
        _xmls()


def test_ids_de_evento_sao_unicos_no_lote(retencao_reinf):
    retencao_reinf(documento="45997418000153")
    retencao_reinf(serie="S2000", documento="11444777000161")
    ids = [_evento(v).get("Id") for k, v in _xmls().items() if "/R2010_" in k or "/R4020_" in k]
    assert len(ids) == 2 and len(set(ids)) == 2
    assert all(i.startswith("ID1" + CNPJ_ORGAO) and len(i) == 36 for i in ids)


def test_competencia_aceita_formato_iso(retencao_reinf, persona_factory):
    from django.urls import reverse

    retencao_reinf()
    operador = persona_factory("reinf", grupos=["OPERADOR(A) DE RETENÇÕES"])
    resposta = operador.post(reverse("retencoes:gerar_lote_reinf_action"), {"competencia": "2026-02"})
    assert resposta.status_code == 200
    assert operador.post(reverse("retencoes:gerar_lote_reinf_action"),
                         {"competencia": "13/2026"}).status_code == 400


@pytest.mark.parametrize("serie,pasta", [("S4000", "Federais_R4020/R4020_"), ("S2000", "INSS_R2010/R2010_")])
def test_evento_tem_id(retencao_reinf, serie, pasta):
    retencao_reinf(serie=serie)
    xml_evento = next(v for k, v in _xmls().items() if k.startswith(pasta))
    assert _evento(xml_evento).get("Id")


def test_ambiente_reinf_e_configuravel(retencao_reinf, settings):
    settings.REINF_TP_AMB = "1"
    retencao_reinf()
    xml_evento = next(v for k, v in _xmls().items() if k.startswith("Federais_R4020/R4020_"))
    assert _evento(xml_evento).find("{*}ideEvento/{*}tpAmb").text == "1"


def test_r4020_identifica_o_prestador(retencao_reinf):
    retencao_reinf(documento="45997418000153")
    xml_evento = next(v for k, v in _xmls().items() if k.startswith("Federais_R4020/R4020_"))
    assert _evento(xml_evento).find("{*}idePJ/{*}cnpjPrestador").text == "45997418000153"


def test_r2010_identifica_o_prestador(retencao_reinf):
    retencao_reinf(serie="S2000", documento="45997418000153")
    xml_evento = next(v for k, v in _xmls().items() if k.startswith("INSS_R2010/R2010_"))
    assert "45997418000153" in xml_evento.replace(CNPJ_ORGAO, "")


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


def test_contadora_abre_o_painel_e_transmite_sem_o_botao_de_gerar(retencao_reinf, persona_factory):
    """D9: quem transmite a EFD-Reinf é a contadora. Ela precisa abrir o painel (a transmissão está lá); o botão
    de gerar o lote fica só com o operador de retenções (simulação de retenções, 2026-12-08: dava 403)."""
    from django.urls import reverse

    retencao_reinf()
    contadora = persona_factory("contadora_reinf", grupos=["CONTADOR(A)"])
    painel = contadora.get(reverse("retencoes:reinf_list"), {"mes": "2", "ano": "2026"})
    assert painel.status_code == 200
    html = painel.content.decode()
    assert reverse("retencoes:transmitir_lote_reinf_action") in html
    assert reverse("retencoes:gerar_lote_reinf_action") not in html
    assert contadora.post(reverse("retencoes:gerar_lote_reinf_action"), {"competencia": "02/2026"}).status_code == 403
