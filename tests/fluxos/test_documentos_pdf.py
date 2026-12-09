"""Documentos PDF gerados pelo sistema: abrem, têm o texto esperado e não quebram com dados faltando.

Registros: ``apps/pagamentos/pdf_generators.py`` (FLUXO_DOCUMENT_REGISTRY) e
``apps/verbas_indenizatorias/pdf_generators.py`` (VERBAS_DOCUMENT_REGISTRY).
"""

import io

import pytest
from pypdf import PdfReader

from apps.pagamentos.domain_models import EstadoProcesso
from apps.pagamentos.pdf_generators import FLUXO_DOCUMENT_REGISTRY
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.pdf_generators import VERBAS_DOCUMENT_REGISTRY
from commons.shared.pdf_tools import gerar_documento_pdf
from tests.fabricas_verbas import diaria_veiculo_proprio

pytestmark = pytest.mark.django_db


def _texto(pdf_bytes) -> str:
    leitor = PdfReader(io.BytesIO(pdf_bytes))
    assert len(leitor.pages) >= 1
    return " ".join((pagina.extract_text() or "") for pagina in leitor.pages)


@pytest.fixture(autouse=True)
def _orgao(settings):
    settings.ORGAO_NOME_COMPLETO = "Conselho de Teste"


@pytest.fixture
def processo(builder):
    return builder.em_status(EstadoProcesso.ARQUIVADO)


@pytest.mark.parametrize(
    "tipo, trecho",
    [
        ("contabilizacao", "CONTABILIZA"),
        ("auditoria", "AUDITORIA"),
        ("autorizacao", "AUTORIZA"),
        ("conselho_fiscal", "CONSELHO FISCAL"),
    ],
)
def test_documentos_do_processo(processo, tipo, trecho):
    texto = _texto(gerar_documento_pdf(tipo, processo, FLUXO_DOCUMENT_REGISTRY))
    assert trecho in texto.upper()
    assert str(processo.pk) in texto


def test_parecer_do_conselho_cita_a_reuniao(processo):
    texto = _texto(
        gerar_documento_pdf(
            "conselho_fiscal", processo, FLUXO_DOCUMENT_REGISTRY, numero_reuniao=16
        )
    )
    assert "16ª Reunião" in texto


def test_documentos_do_processo_sem_lastro_nao_quebram(builder):
    processo = builder.em_status(EstadoProcesso.A_EMPENHAR, com_lastro=False)
    for tipo in ("contabilizacao", "auditoria", "autorizacao", "conselho_fiscal"):
        assert _texto(gerar_documento_pdf(tipo, processo, FLUXO_DOCUMENT_REGISTRY))


def test_termo_de_ateste_com_e_sem_fiscal(builder, persona_factory):
    processo = builder.em_status(EstadoProcesso.AGUARDANDO_LIQUIDACAO)
    fiscal = persona_factory("fiscal_contrato").user
    fiscal.first_name, fiscal.last_name = "Ana", "Fiscal"
    fiscal.save()
    nota = builder.nota_fiscal(processo, fiscal=fiscal)
    com_fiscal = type(nota).objects.get(
        pk=nota.pk
    )  # relação de liquidação lida do banco
    texto = _texto(gerar_documento_pdf("ateste", com_fiscal, FLUXO_DOCUMENT_REGISTRY))
    assert "TERMO DE LIQUIDAÇÃO E ATESTE" in texto and "Ana Fiscal" in texto
    assert com_fiscal.numero_nota_fiscal in texto

    sem_fiscal = builder.nota_fiscal(processo)
    assert "Fiscal Não Atribuído" in _texto(
        gerar_documento_pdf("ateste", sem_fiscal, FLUXO_DOCUMENT_REGISTRY)
    )


def test_tipo_desconhecido_e_recusado(processo):
    with pytest.raises(ValueError, match="não reconhecido"):
        gerar_documento_pdf("inexistente", processo, FLUXO_DOCUMENT_REGISTRY)


@pytest.mark.parametrize("estado", [EstadoVerba.RASCUNHO, EstadoVerba.APROVADA])
def test_scd_da_diaria(builder, estado):
    beneficiario = builder.credor(tipo="PF", nome="Maria Fiscal")
    diaria = diaria_veiculo_proprio(beneficiario, estado=estado)
    texto = _texto(gerar_documento_pdf("scd", diaria, VERBAS_DOCUMENT_REGISTRY))
    assert "Maria Fiscal" in texto
    assert "CHAPECO" in texto.upper()


def test_pcd_da_diaria(builder):
    diaria = diaria_veiculo_proprio(
        builder.credor(tipo="PF", nome="João Viajante"), estado=EstadoVerba.APROVADA
    )
    assert "João Viajante" in _texto(
        gerar_documento_pdf("pcd", diaria, VERBAS_DOCUMENT_REGISTRY)
    )
