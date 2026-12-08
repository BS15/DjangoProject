"""Recolhimento de imposto (DocumentoPagamentoImposto): modelo, registro e turnpike.

Regra: um recolhimento (relação + guia + comprovante) por código de imposto × competência
(docs/qualidade/plano_correcao_retencoes.md, Etapa 6).
"""

from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError

from apps.pagamentos.domain_models import EstadoProcesso
from apps.retencoes.models import (
    CodigosImposto,
    DocumentoPagamentoImposto,
    RetencaoImposto,
)
from apps.retencoes.services.impostos import (
    confirmar_recolhimento,
    vincular_comprovante_do_processo,
)
from commons.workflow.api import get_workflow

pytestmark = pytest.mark.django_db

LANCADO = EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE
CONFERENCIA = EstadoProcesso.PAGO_EM_CONFERENCIA


@pytest.fixture
def codigo():
    return CodigosImposto.objects.create(codigo="1708", regra_competencia="emissao")


@pytest.fixture
def processo_impostos(processo_factory, add_documento_processo, add_comprovante):
    """Processo de IMPOSTOS pronto para o turnpike de comprovantes, exceto pelo recolhimento."""
    processo = processo_factory(status=LANCADO, tipo_pagamento_nome="IMPOSTOS")
    processo.valor_liquido = Decimal("100.00")
    processo.save(update_fields=["valor_liquido"])
    add_documento_processo(processo, tipo_nome="COMPROVANTE DE PAGAMENTO", nome_arquivo="lastro.pdf")
    add_comprovante(processo, valor_pago=Decimal("100.00"))
    return processo


@pytest.fixture
def recolhimento_factory(codigo, add_documento_processo):
    def criar(processo, *, relatorio=True, guia=True, comprovante=True):
        def doc(nome):
            return add_documento_processo(processo, tipo_nome=nome.upper(), nome_arquivo=f"{nome}.pdf")
        return DocumentoPagamentoImposto.objects.create(
            codigo_imposto=codigo,
            competencia=date(2026, 4, 1),
            processo_recolhimento=processo,
            relatorio=doc("relacao") if relatorio else None,
            guia=doc("guia") if guia else None,
            comprovante=doc("comprovante") if comprovante else None,
        )
    return criar


def _erros_recolhimento(processo):
    return [e for e in get_workflow(processo).verificar(processo, "registrar_comprovante") if "recolhimento" in e.lower()]


def _pdf(nome, pdf_bytes):
    return SimpleUploadedFile(nome, pdf_bytes, content_type="application/pdf")


class TestModelo:
    def test_um_recolhimento_por_codigo_e_competencia(self, processo_factory, recolhimento_factory, codigo):
        recolhimento_factory(processo_factory(tipo_pagamento_nome="IMPOSTOS"))
        with pytest.raises(IntegrityError):
            DocumentoPagamentoImposto.objects.create(
                codigo_imposto=codigo,
                competencia=date(2026, 4, 1),
                processo_recolhimento=processo_factory(tipo_pagamento_nome="IMPOSTOS"),
            )

    def test_competencia_normalizada_para_o_dia_primeiro(self, processo_factory, codigo):
        recolhimento = DocumentoPagamentoImposto.objects.create(
            codigo_imposto=codigo, competencia=date(2026, 4, 17),
            processo_recolhimento=processo_factory(tipo_pagamento_nome="IMPOSTOS"),
        )
        assert recolhimento.competencia == date(2026, 4, 1)
        assert not recolhimento.documentacao_completa()


class TestTurnpike:
    def test_processo_impostos_sem_recolhimento_e_bloqueado(self, processo_impostos):
        assert _erros_recolhimento(processo_impostos)

    @pytest.mark.parametrize("faltando", ["relatorio", "guia"])
    def test_recolhimento_incompleto_bloqueia(self, processo_impostos, recolhimento_factory, faltando):
        recolhimento_factory(processo_impostos, **{faltando: False})
        assert _erros_recolhimento(processo_impostos)

    def test_baixa_nao_espera_comprovante_do_recolhimento(self, processo_impostos, recolhimento_factory):
        """O comprovante do recolhimento é o da própria baixa: ele não pode ser pré-requisito dela."""
        recolhimento_factory(processo_impostos, comprovante=False)
        assert _erros_recolhimento(processo_impostos) == []

    def test_conferencia_espera_a_confirmacao_do_recolhimento(self, processo_factory, recolhimento_factory, admin_user):
        processo = processo_factory(status=CONFERENCIA, tipo_pagamento_nome="IMPOSTOS")
        recolhimento = recolhimento_factory(processo)
        erros = get_workflow(processo).verificar(processo, "conferir")
        assert any("aguarda a confirmação do operador de retenções" in e for e in erros), erros
        confirmar_recolhimento(recolhimento.pk, admin_user)
        erros = get_workflow(processo).verificar(processo, "conferir")
        assert not any("operador de retenções" in e for e in erros), erros

    def test_recolhimento_completo_libera(self, processo_impostos, recolhimento_factory):
        recolhimento_factory(processo_impostos)
        assert _erros_recolhimento(processo_impostos) == []

    def test_processo_que_nao_e_de_impostos_ignora_recolhimento(self, processo_factory):
        processo = processo_factory(status=LANCADO)
        assert _erros_recolhimento(processo) == []


class TestConfirmarRecolhimento:
    def test_comprovante_da_baixa_vai_para_o_recolhimento_e_a_confirmacao_recolhe(
        self, processo_factory, recolhimento_factory, add_nota_fiscal, codigo, admin_user, add_documento_processo
    ):
        processo = processo_factory(tipo_pagamento_nome="IMPOSTOS", status=LANCADO)
        recolhimento = recolhimento_factory(processo, comprovante=False)
        nota = add_nota_fiscal(processo_factory(), atestada=True)
        retencao = RetencaoImposto.objects.create(
            nota_fiscal=nota, codigo=codigo, valor=Decimal("10.00"), processo_pagamento=processo,
        )
        retencao.transicionar("agrupar", admin_user)

        comprovante = add_documento_processo(processo, tipo_nome="Comprovante de Pagamento", nome_arquivo="comp.pdf")
        vincular_comprovante_do_processo(processo)
        recolhimento.refresh_from_db()
        assert recolhimento.comprovante_id == comprovante.pk  # o mesmo arquivo da baixa
        assert not recolhimento.documentacao_completa()

        confirmar_recolhimento(recolhimento.pk, admin_user)
        recolhimento.refresh_from_db()
        retencao.refresh_from_db()
        assert recolhimento.documentacao_completa()
        assert recolhimento.comprovante_confirmado_por == admin_user
        assert retencao.rotulo_estado == "RECOLHIDA"

    def test_reconfirmacao_e_recusada(self, processo_factory, recolhimento_factory, admin_user):
        recolhimento = recolhimento_factory(processo_factory(tipo_pagamento_nome="IMPOSTOS"))
        confirmar_recolhimento(recolhimento.pk, admin_user)
        with pytest.raises(ValidationError, match="já foi confirmado"):
            confirmar_recolhimento(recolhimento.pk, admin_user)

    def test_sem_comprovante_da_baixa_nao_confirma(self, processo_factory, recolhimento_factory, admin_user):
        recolhimento = recolhimento_factory(processo_factory(tipo_pagamento_nome="IMPOSTOS"), comprovante=False)
        with pytest.raises(ValidationError, match="ainda não chegou"):
            confirmar_recolhimento(recolhimento.pk, admin_user)
        recolhimento.refresh_from_db()
        assert not recolhimento.comprovante_confirmado_em
