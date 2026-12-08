"""Recolhimento de retenções: credor e prazo por código, guia antes da autorização.

Decisão do Gui (2026-12-08, rodada 6 da simulação): o processo de recolhimento nasce com o credor e o
vencimento legal configurados no código de imposto; a guia (valor e vencimento, com multa e juros se
atrasada) entra antes de o processo ir para autorização; o prazo legal vencido é aviso, não bloqueio.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso, Processo
from apps.retencoes.models import (
    CodigosImposto,
    DocumentoPagamentoImposto,
    RetencaoImposto,
)
from apps.retencoes.services.impostos import (
    CREDOR_ORGAO_ARRECADADOR,
    agrupar_retencoes_em_recolhimentos,
    anexar_guia_recolhimento,
    confirmar_recolhimento,
    prazo_legal_do_recolhimento,
)
from commons.workflow.api import get_workflow
from commons.workflow.carga import posicionar
from tests.conftest import avancar, baixa_do_recolhimento, mensagens, pdf_bytes

pytestmark = pytest.mark.django_db

GRUPO_OPERADOR_RETENCOES = "OPERADOR(A) DE RETENÇÕES"
GRUPO_CONTAS_A_PAGAR = "FUNCIONARIO(A) CONTAS A PAGAR"


@pytest.fixture
def fiscal(persona_factory):
    return persona_factory("fiscal", grupos=[GRUPO_OPERADOR_RETENCOES])


@pytest.fixture
def receita(builder):
    return builder.credor(nome="Receita Federal do Brasil")


@pytest.fixture
def codigo_federal(receita):
    return CodigosImposto.objects.create(
        codigo="6190", aliquota=Decimal("9.45"), regra_competencia="pagamento",
        credor_recolhimento=receita, dia_vencimento_recolhimento=20,
    )


@pytest.fixture
def retencao(builder, codigo_federal):
    def criar(valor=Decimal("94.50"), data_pagamento=date(2026, 12, 3), codigo=None):
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
        nota = builder.nota_fiscal(processo, valor=Decimal("1000.00"))
        return RetencaoImposto.objects.create(
            nota_fiscal=nota, beneficiario=builder.credor(), codigo=codigo or codigo_federal, valor=valor,
            data_pagamento=data_pagamento, rendimento_tributavel=Decimal("1000.00"),
        )
    return criar


def _pdf(nome="darf.pdf"):
    return SimpleUploadedFile(nome, pdf_bytes(), content_type="application/pdf")


def _guia_paga(recolhimento):
    """Semeia o lançamento do processo de recolhimento (a guia foi paga)."""
    posicionar(Processo.objects.get(pk=recolhimento.processo_recolhimento_id), "lancado_aguardando_comprovante")


def _agrupar(usuario, *retencoes):
    resultado = agrupar_retencoes_em_recolhimentos(list(retencoes), usuario)
    retencoes[0].refresh_from_db()
    recolhimento = DocumentoPagamentoImposto.objects.get(processo_recolhimento=retencoes[0].processo_pagamento)
    return resultado, recolhimento


@pytest.mark.parametrize(
    ("dia", "competencia", "esperado"),
    [
        (20, date(2026, 12, 1), date(2027, 1, 20)),
        (31, date(2027, 1, 1), date(2027, 2, 28)),
        (10, date(2027, 3, 1), date(2027, 4, 10)),
        (None, date(2027, 3, 1), None),
    ],
)
def test_prazo_legal_no_mes_seguinte_a_competencia(dia, competencia, esperado):
    codigo = CodigosImposto(codigo="X", dia_vencimento_recolhimento=dia)
    assert prazo_legal_do_recolhimento(codigo, competencia) == esperado


def test_processo_nasce_com_credor_e_prazo_do_codigo(fiscal, retencao, receita, settings):
    _, recolhimento = _agrupar(fiscal.user, retencao())
    processo = recolhimento.processo_recolhimento
    assert processo.credor == receita
    assert processo.data_vencimento == date(2027, 1, 20)


def test_codigo_sem_configuracao_nasce_a_definir_com_aviso(fiscal, retencao):
    codigo = CodigosImposto.objects.create(codigo="1708", regra_competencia="pagamento")
    resultado, recolhimento = _agrupar(fiscal.user, retencao(codigo=codigo))
    processo = recolhimento.processo_recolhimento
    assert processo.credor.nome == CREDOR_ORGAO_ARRECADADOR
    assert processo.data_vencimento is None
    avisos = " ".join(resultado.avisos)
    assert "credor do recolhimento" in avisos and "sem vencimento" in avisos


def test_prazo_legal_vencido_avisa_sem_bloquear(fiscal, retencao):
    resultado, recolhimento = _agrupar(fiscal.user, retencao(data_pagamento=date(2025, 1, 10)))
    assert any("prazo legal venceu em 20/02/2025" in a for a in resultado.avisos)
    assert recolhimento.prazo_legal_vencido
    painel = fiscal.get(reverse("retencoes:impostos_list"), {"visao": "recolhimento"})
    assert "Prazo legal vencido" in painel.content.decode()


def test_sem_guia_nao_vai_para_autorizacao(fiscal, retencao):
    _, recolhimento = _agrupar(fiscal.user, retencao())
    processo = recolhimento.processo_recolhimento
    erros = get_workflow(processo).verificar(processo, "enviar_para_autorizacao")
    assert any("Anexe a guia" in e for e in erros), erros


def test_guia_antes_da_autorizacao_define_valor_e_vencimento(fiscal, retencao, persona_factory):
    _, recolhimento = _agrupar(fiscal.user, retencao())
    anexar_guia_recolhimento(recolhimento.pk, _pdf(), "101,30", "2027-02-05", fiscal.user)
    recolhimento.refresh_from_db()
    processo = recolhimento.processo_recolhimento
    processo.refresh_from_db()
    assert recolhimento.guia_id and not recolhimento.comprovante_id
    assert processo.valor_liquido == Decimal("101.30")
    assert processo.data_vencimento == date(2027, 2, 5)
    assert recolhimento.encargos == Decimal("6.80")

    contas = persona_factory("contas", grupos=[GRUPO_CONTAS_A_PAGAR])
    avancar(processo, "a_pagar_enviado_autorizacao", contas.user)
    processo.refresh_from_db()
    assert processo.estado == "a_pagar_enviado_autorizacao"

    with pytest.raises(ValidationError, match="antes de o Processo"):
        anexar_guia_recolhimento(recolhimento.pk, _pdf(), "101.30", "2027-02-05", fiscal.user)


def test_guia_menor_que_o_retido_e_recusada(fiscal, retencao):
    _, recolhimento = _agrupar(fiscal.user, retencao())
    with pytest.raises(ValidationError, match="menor que o total retido"):
        anexar_guia_recolhimento(recolhimento.pk, _pdf(), "90.00", "2027-01-20", fiscal.user)


def test_trocar_guia_antes_da_autorizacao(fiscal, retencao):
    _, recolhimento = _agrupar(fiscal.user, retencao())
    anexar_guia_recolhimento(recolhimento.pk, _pdf(), "94.50", "2027-01-20", fiscal.user)
    primeira = recolhimento.__class__.objects.get(pk=recolhimento.pk).guia_id
    anexar_guia_recolhimento(recolhimento.pk, _pdf("darf2.pdf"), "94.50", "2027-01-19", fiscal.user)
    recolhimento.refresh_from_db()
    assert recolhimento.guia_id != primeira
    assert recolhimento.processo_recolhimento.documentos.filter(pk=primeira).count() == 0
    assert recolhimento.vencimento_guia == date(2027, 1, 19)


def test_retencao_tardia_descarta_a_guia_com_aviso(fiscal, retencao):
    _, recolhimento = _agrupar(fiscal.user, retencao())
    anexar_guia_recolhimento(recolhimento.pk, _pdf(), "94.50", "2027-01-20", fiscal.user)
    resultado = agrupar_retencoes_em_recolhimentos([retencao(valor=Decimal("50.00"))], fiscal.user)
    recolhimento.refresh_from_db()
    processo = recolhimento.processo_recolhimento
    processo.refresh_from_db()
    assert resultado.processos_atualizados == [processo]
    assert any("guia anexada" in a and "descartada" in a for a in resultado.avisos)
    assert recolhimento.guia_id is None and recolhimento.valor_guia is None
    assert processo.valor_liquido == Decimal("144.50")
    assert processo.data_vencimento == date(2027, 1, 20)


def test_comprovante_unico_vem_da_baixa_e_aguarda_confirmacao(fiscal, retencao):
    """Gui (08/12): o comprovante é um só, o do contas a pagar na baixa; vai para o recolhimento e espera
    a confirmação do operador de retenções."""
    r1 = retencao()
    _, recolhimento = _agrupar(fiscal.user, r1)
    baixa_do_recolhimento(recolhimento, fiscal.user, comprovante=False)
    with pytest.raises(ValidationError, match="ainda não chegou"):
        confirmar_recolhimento(recolhimento.pk, fiscal.user)
    baixa_do_recolhimento(recolhimento, fiscal.user)
    processo = recolhimento.processo_recolhimento
    comprovantes = processo.documentos.filter(tipo__tipo_documento__iexact="Comprovante de Pagamento")
    assert list(comprovantes.values_list("pk", flat=True)) == [recolhimento.comprovante_id]
    r1.refresh_from_db()
    assert r1.estado == "agrupada"  # aguardando a confirmação

    confirmar_recolhimento(recolhimento.pk, fiscal.user)
    recolhimento.refresh_from_db()
    r1.refresh_from_db()
    assert recolhimento.documentacao_completa()
    assert r1.estado == "recolhida"


def test_pela_tela_guia_baixa_e_confirmacao(fiscal, retencao):
    r1 = retencao()
    _, recolhimento = _agrupar(fiscal.user, r1)
    resposta = fiscal.post(
        reverse("retencoes:anexar_guia_recolhimento_action"),
        {"recolhimento_id": recolhimento.pk, "guia_arquivo": _pdf(), "valor_guia": "94.50",
         "vencimento_guia": "2027-01-20"},
        follow=True,
    )
    assert any("Guia anexada" in m for m in mensagens(resposta)), mensagens(resposta)
    html = resposta.content.decode()
    assert "20/01/2027" in html
    assert reverse("retencoes:confirmar_recolhimento_action") not in html  # baixa ainda não feita

    baixa_do_recolhimento(recolhimento, fiscal.user)
    html = fiscal.get(reverse("retencoes:impostos_list"), {"visao": "recolhimento"}).content.decode()
    assert reverse("retencoes:confirmar_recolhimento_action") in html

    resposta = fiscal.post(
        reverse("retencoes:confirmar_recolhimento_action"), {"recolhimento_id": recolhimento.pk}, follow=True,
    )
    assert any("confirmado" in m for m in mensagens(resposta)), mensagens(resposta)
    recolhimento.refresh_from_db()
    assert recolhimento.documentacao_completa()


def test_pela_tela_guia_sem_valor_mostra_erro(fiscal, retencao):
    _, recolhimento = _agrupar(fiscal.user, retencao())
    resposta = fiscal.post(
        reverse("retencoes:anexar_guia_recolhimento_action"),
        {"recolhimento_id": recolhimento.pk, "guia_arquivo": _pdf(), "vencimento_guia": "2027-01-20"},
        follow=True,
    )
    assert any("Informe o valor da guia" in m for m in mensagens(resposta))


def test_baixa_pelo_motor_liga_o_comprovante_ao_recolhimento(fiscal, retencao, persona_factory):
    """A transição registrar_comprovante (etapa de comprovantes do contas a pagar) leva o comprovante ao
    recolhimento pelo efeito comprovante_para_o_recolhimento; a conferência espera a confirmação."""
    from django.core.files.base import ContentFile

    from apps.pagamentos.domain_models import DocumentoProcesso, TiposDeDocumento
    from apps.pagamentos.domain_models.documentos import ComprovanteDePagamento

    _, recolhimento = _agrupar(fiscal.user, retencao())
    anexar_guia_recolhimento(recolhimento.pk, _pdf(), "94.50", "2099-12-31", fiscal.user)
    processo = Processo.objects.get(pk=recolhimento.processo_recolhimento_id)
    posicionar(processo, "lancado_aguardando_comprovante")
    tipo, _ = TiposDeDocumento.objects.get_or_create(
        tipo_documento__iexact="Comprovante de Pagamento", defaults={"tipo_documento": "Comprovante de Pagamento"})
    doc = DocumentoProcesso.objects.create(processo=processo, tipo=tipo, ordem=99,
                                          arquivo=ContentFile(pdf_bytes(), name="Comprovante_Proc_1.pdf"))
    ComprovanteDePagamento.objects.create(processo=processo, valor_pago=Decimal("94.50"),
                                          data_pagamento=date(2026, 12, 15), tipo=tipo,
                                          arquivo=ContentFile(pdf_bytes(), name="Comprovante_Proc_1.pdf"))
    processo.data_pagamento = date(2026, 12, 15)
    processo.save(update_fields=["data_pagamento"])

    contas = persona_factory("contas", grupos=[GRUPO_CONTAS_A_PAGAR])
    processo.transicionar("registrar_comprovante", contas.user)
    recolhimento.refresh_from_db()
    assert recolhimento.comprovante_id == doc.pk
    assert not recolhimento.comprovante_confirmado_em
    processo.refresh_from_db()
    erros = get_workflow(processo).verificar(processo, "conferir")
    assert any("operador de retenções" in e for e in erros), erros


def test_guia_com_encargos_anuncia_o_ressarcimento(fiscal, retencao):
    """Multa e juros ficam no processo de recolhimento; o sinal encargos_de_atraso é o gancho do fluxo de
    valores a receber (ressarcimento pelo servidor responsável)."""
    from apps.retencoes.sinais import encargos_de_atraso

    recebidos = []

    def ouvir(sender, recolhimento, valor, usuario, **kwargs):
        recebidos.append((recolhimento.pk, valor, usuario))

    encargos_de_atraso.connect(ouvir)
    try:
        _, recolhimento = _agrupar(fiscal.user, retencao())
        anexar_guia_recolhimento(recolhimento.pk, _pdf(), "94.50", "2027-01-20", fiscal.user)
        assert recebidos == []  # guia sem encargos
        anexar_guia_recolhimento(recolhimento.pk, _pdf(), "101.30", "2027-02-05", fiscal.user)
        anexar_guia_recolhimento(recolhimento.pk, _pdf(), "94.50", "2027-01-20", fiscal.user)
    finally:
        encargos_de_atraso.disconnect(ouvir)
    assert recebidos == [(recolhimento.pk, Decimal("6.80"), fiscal.user), (recolhimento.pk, Decimal("0.00"), fiscal.user)]
