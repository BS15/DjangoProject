"""Fluxo de Suprimento de Fundos — docs/fluxos/suprimento_fundos.md.

Fluxo feliz: concessão → despesas → envio da prestação → aprovação → encerramento
(suprimento ENCERRADO e processo PAGO - EM CONFERÊNCIA).
Exceções: saldo sem comprovante, termo de fidedignidade, despesa após encerramento,
cancelamento (com/sem devolução), selo de domínio, acesso contextual do suprido.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.urls import reverse

from apps.pagamentos.domain_models import (
    CancelamentoProcessual,
    DevolucaoProcessual,
    FormasDePagamento,
    Processo,
    ProcessoStatus,
    TiposDePagamento,
)
from apps.suprimentos.models import (
    DespesaSuprimento,
    PrestacaoContasSuprimento,
    StatusChoicesSuprimentoDeFundos,
    SuprimentoDeFundos,
)
from apps.suprimentos.services.processo_integration import FORMA_PAGAMENTO_SUPRIMENTO
from tests.conftest import pdf_upload, status_de

pytestmark = pytest.mark.django_db

PERMS_SUPRIDO = ["suprimentos.pode_adicionar_despesas_suprimento"]
PERMS_GESTOR = [
    "suprimentos.acesso_backoffice",
    "suprimentos.pode_gerenciar_concessao_suprimento",
    "suprimentos.pode_gerir_prestacao_contas_suprimento",
    "suprimentos.pode_encerrar_suprimento",
]


@pytest.fixture
def suprido(persona_factory, builder):
    persona = persona_factory("suprido", perms=PERMS_SUPRIDO)
    persona.credor = builder.credor(usuario=persona.user, tipo="PF")
    return persona


@pytest.fixture
def gestor(persona_factory):
    return persona_factory("gestor_supr", perms=PERMS_GESTOR)


@pytest.fixture
def novo_suprimento(suprido, builder):
    """Suprimento ABERTO com processo vinculado, semeado diretamente no banco.

    A concessão via HTTP é verificada isoladamente em ``test_concessao_cria_processo_a_empenhar``;
    semear aqui evita que um defeito na concessão esconda defeitos das etapas seguintes.
    """
    def criar(valor="500.00", taxa="10.00"):
        status_aberto, _ = StatusChoicesSuprimentoDeFundos.objects.get_or_create(status_choice="ABERTO")
        suprimento = SuprimentoDeFundos.objects.create(
            suprido=suprido.credor, lotacao="Fiscalização", valor_liquido=Decimal(valor), taxa_saque=Decimal(taxa),
            inicio_periodo=date(2026, 1, 1), fim_periodo=date(2026, 1, 31), data_recibo=date(2026, 1, 2),
            status=status_aberto,
        )
        processo = builder.criar(ProcessoStatus.A_EMPENHAR, tipo="SUPRIMENTO DE FUNDOS", credor=suprido.credor,
                                 valor=Decimal(valor))
        processo.valor_bruto = Decimal(valor) + Decimal(taxa)
        processo.save(update_fields=["valor_bruto"])
        suprimento.processo = processo
        suprimento.save(update_fields=["processo"])
        return suprimento
    return criar


def _dados_concessao(suprido, **extra):
    dados = {
        "suprido": suprido.credor.pk, "lotacao": "Fiscalização", "valor_liquido": "500.00", "taxa_saque": "10.00",
        "inicio_periodo": "2026-01-01", "fim_periodo": "2026-01-31", "data_recibo": "2026-01-02",
    }
    dados.update(extra)
    return dados


def _despesa(suprido, suprimento, valor="200.00"):
    return suprido.post(reverse("suprimentos:adicionar_despesa_action", args=[suprimento.pk]), {
        "data": "2026-01-10", "estabelecimento": "Papelaria Central", "nota_fiscal": "123",
        "detalhamento": "Material de expediente", "valor": valor, "arquivo": pdf_upload("nf.pdf"),
    })


def _enviar(suprido, suprimento, **extra):
    dados = {"confirma_fidedignidade": "on"}
    dados.update(extra)
    return suprido.post(reverse("suprimentos:enviar_prestacao_suprimento_action", args=[suprimento.pk]), dados)


def _prestacao(suprimento):
    return PrestacaoContasSuprimento.objects.get(suprimento=suprimento)


def _status_suprimento(suprimento):
    suprimento.refresh_from_db()
    return suprimento.status.status_choice.upper() if suprimento.status else ""


@pytest.mark.fluxo_feliz
class TestFluxoFelizSuprimento:
    def test_concessao_cria_processo_a_empenhar(self, gestor, suprido):
        assert gestor.get(reverse("suprimentos:suprimento_create")).status_code == 200
        resposta = gestor.post(reverse("suprimentos:add_suprimento_action"), _dados_concessao(suprido))
        assert resposta.status_code == 302
        suprimento = SuprimentoDeFundos.objects.latest("id")
        assert _status_suprimento(suprimento) == "ABERTO"
        processo = suprimento.processo
        assert processo is not None
        assert processo.tipo_pagamento.tipo_pagamento.upper() == "SUPRIMENTO DE FUNDOS"
        assert processo.forma_pagamento.forma_pagamento == FORMA_PAGAMENTO_SUPRIMENTO
        assert processo.credor == suprido.credor
        assert status_de(processo) == ProcessoStatus.A_EMPENHAR
        assert processo.valor_bruto == Decimal("510.00")  # valor_liquido + taxa_saque
        assert processo.valor_liquido == Decimal("500.00")
        assert processo.detalhamento == "Referente a suprimento de fundos da Fiscalização - mês 1/2026"

    def test_concessao_reutiliza_catalogos_existentes(self, gestor, suprido, builder):
        """Tipo e forma de pagamento já cadastrados (setup_headstart) são reaproveitados, sem duplicatas."""
        tipo = builder.tipo_pagamento("SUPRIMENTO DE FUNDOS")
        forma = builder.forma_pagamento(FORMA_PAGAMENTO_SUPRIMENTO)

        gestor.post(reverse("suprimentos:add_suprimento_action"), _dados_concessao(suprido))
        gestor.post(reverse("suprimentos:add_suprimento_action"), _dados_concessao(suprido))

        processos = [s.processo for s in SuprimentoDeFundos.objects.all()]
        assert len(processos) == 2
        assert {p.tipo_pagamento_id for p in processos} == {tipo.pk}
        assert {p.forma_pagamento_id for p in processos} == {forma.pk}
        assert TiposDePagamento.objects.filter(tipo_pagamento__iexact="SUPRIMENTO DE FUNDOS").count() == 1
        assert FormasDePagamento.objects.filter(forma_pagamento__iexact=FORMA_PAGAMENTO_SUPRIMENTO).count() == 1

    def test_falha_ao_criar_processo_nao_deixa_suprimento_orfao(self, gestor, suprido, monkeypatch):
        from apps.suprimentos.views.cadastro import actions

        def falha(*args, **kwargs):
            raise DatabaseError("falha simulada")

        monkeypatch.setattr(actions, "criar_processo_para_suprimento", falha)
        resposta = gestor.post(reverse("suprimentos:add_suprimento_action"), _dados_concessao(suprido))

        assert resposta.status_code == 302
        assert not SuprimentoDeFundos.objects.exists()
        assert not Processo.objects.exists()

    def test_suprido_lanca_despesa_com_prestacao_aberta(self, novo_suprimento, suprido):
        suprimento = novo_suprimento()
        _despesa(suprido, suprimento)
        assert DespesaSuprimento.objects.filter(suprimento=suprimento).count() == 1

    def test_envio_sem_saldo_remanescente(self, novo_suprimento, suprido):
        suprimento = novo_suprimento(valor="200.00", taxa="0")
        _despesa(suprido, suprimento, valor="200.00")
        _enviar(suprido, suprimento)
        assert _prestacao(suprimento).status == PrestacaoContasSuprimento.STATUS_ENVIADA

    @pytest.mark.known_bug("BUG-003")
    def test_aprovacao_encerra_suprimento_e_leva_processo_para_conferencia(self, novo_suprimento, suprido, gestor):
        suprimento = novo_suprimento(valor="500.00", taxa="0")
        _despesa(suprido, suprimento, valor="200.00")
        _enviar(suprido, suprimento, comprovante_devolucao=pdf_upload("gru.pdf"), data_devolucao="2026-02-01")
        prestacao = _prestacao(suprimento)
        assert prestacao.status == PrestacaoContasSuprimento.STATUS_ENVIADA

        assert gestor.get(reverse("suprimentos:revisar_prestacoes_list")).status_code == 200
        assert gestor.get(reverse("suprimentos:revisar_prestacao_detail", args=[prestacao.pk])).status_code == 200
        resposta = gestor.post(reverse("suprimentos:aprovar_prestacao_suprimento_action", args=[prestacao.pk]))

        prestacao.refresh_from_db()
        assert prestacao.status == PrestacaoContasSuprimento.STATUS_ENCERRADA
        assert _status_suprimento(suprimento) == "ENCERRADO"
        assert status_de(suprimento.processo) == ProcessoStatus.PAGO_EM_CONFERENCIA
        devolucao = DevolucaoProcessual.objects.get(processo=suprimento.processo)
        assert devolucao.valor_devolvido == Decimal("300.00")  # saldo remanescente
        assert resposta.status_code == 302

    @pytest.mark.known_bug("BUG-027")
    def test_hub_do_suprimento_abre(self, novo_suprimento, gestor, suprido):
        suprimento = novo_suprimento()
        for persona in (gestor, suprido):
            assert persona.get(reverse("suprimentos:suprimento_detail", args=[suprimento.pk])).status_code == 200


@pytest.mark.excecao
class TestExcecoesSuprimento:
    def test_saldo_remanescente_exige_comprovante_de_devolucao(self, novo_suprimento, suprido):
        suprimento = novo_suprimento(valor="500.00", taxa="0")
        _despesa(suprido, suprimento, valor="100.00")
        resposta = _enviar(suprido, suprimento)
        prestacao = PrestacaoContasSuprimento.objects.filter(suprimento=suprimento).first()
        assert prestacao is None or prestacao.status == PrestacaoContasSuprimento.STATUS_ABERTA
        assert resposta.status_code < 500

    def test_envio_exige_termo_de_fidedignidade(self, novo_suprimento, suprido):
        suprimento = novo_suprimento(valor="100.00", taxa="0")
        _despesa(suprido, suprimento, valor="100.00")
        suprido.post(reverse("suprimentos:enviar_prestacao_suprimento_action", args=[suprimento.pk]), {})
        prestacao = PrestacaoContasSuprimento.objects.filter(suprimento=suprimento).first()
        assert prestacao is None or prestacao.status == PrestacaoContasSuprimento.STATUS_ABERTA

    @pytest.mark.known_bug("BUG-028")
    def test_despesa_bloqueada_apos_envio_da_prestacao(self, novo_suprimento, suprido):
        """suprimento_fundos.md §3: despesas só enquanto a prestação estiver ABERTA."""
        suprimento = novo_suprimento(valor="100.00", taxa="0")
        _despesa(suprido, suprimento, valor="100.00")
        _enviar(suprido, suprimento)
        _despesa(suprido, suprimento, valor="50.00")
        assert DespesaSuprimento.objects.filter(suprimento=suprimento).count() == 1

    @pytest.mark.known_bug("BUG-003")
    def test_aprovacao_de_prestacao_nao_enviada_e_recusada(self, novo_suprimento, gestor):
        suprimento = novo_suprimento()
        from apps.suprimentos.services.prestacao import (
            obter_ou_criar_prestacao_suprimento,
        )

        prestacao = obter_ou_criar_prestacao_suprimento(suprimento)
        resposta = gestor.post(reverse("suprimentos:aprovar_prestacao_suprimento_action", args=[prestacao.pk]))
        prestacao.refresh_from_db()
        assert prestacao.status == PrestacaoContasSuprimento.STATUS_ABERTA
        assert resposta.status_code < 500

    def test_outro_suprido_nao_lanca_despesa(self, novo_suprimento, persona_factory, builder):
        intruso = persona_factory("intruso", perms=PERMS_SUPRIDO)
        builder.credor(usuario=intruso.user, tipo="PF")
        suprimento = novo_suprimento()
        resposta = _despesa(intruso, suprimento)
        assert resposta.status_code == 403
        assert not DespesaSuprimento.objects.exists()

    @pytest.mark.known_bug("BUG-027")
    def test_backoffice_com_gestao_de_concessao_acessa_qualquer_suprimento(self, novo_suprimento, persona_factory):
        """controle_acesso_contextual.md §3.1: backoffice com pode_gerenciar_concessao_suprimento tem acesso."""
        backoffice = persona_factory("bo", perms=PERMS_SUPRIDO + ["suprimentos.pode_gerenciar_concessao_suprimento"])
        suprimento = novo_suprimento()
        resposta = _despesa(backoffice, suprimento)
        assert resposta.status_code != 403

    @pytest.mark.known_bug("BUG-027")
    def test_operador_canonico_concede_suprimento(self, personas, builder):
        """Catálogo de grupos: FUNCIONARIO(A) CONTAS A PAGAR possui pode_gerenciar_concessao_suprimento
        ('abertura de novo suprimento e spoke de cancelamento')."""
        credor = builder.credor(tipo="PF")
        resposta = personas["operador"].post(reverse("suprimentos:add_suprimento_action"), {
            "suprido": credor.pk, "valor_liquido": "100.00", "taxa_saque": "0",
            "inicio_periodo": "2026-01-01", "fim_periodo": "2026-01-31",
        })
        assert resposta.status_code == 302
        assert SuprimentoDeFundos.objects.exists()

    def test_periodo_invertido_e_recusado(self, gestor, suprido):
        resposta = gestor.post(reverse("suprimentos:add_suprimento_action"), {
            "suprido": suprido.credor.pk, "valor_liquido": "100.00", "taxa_saque": "0",
            "inicio_periodo": "2026-02-01", "fim_periodo": "2026-01-01",
        })
        assert resposta.status_code < 500
        assert not SuprimentoDeFundos.objects.exists()

    def test_selo_de_dominio_bloqueia_despesa_em_processo_pago(self, novo_suprimento):
        suprimento = novo_suprimento()
        processo = suprimento.processo
        processo._atribuir_status_manual(ProcessoStatus.PAGO_EM_CONFERENCIA)
        processo.save(update_fields=["status"])
        with pytest.raises(ValidationError):
            DespesaSuprimento.objects.create(
                suprimento=suprimento, data=date(2026, 1, 10), estabelecimento="X", detalhamento="Y",
                valor=Decimal("10.00"), arquivo=pdf_upload(),
            )


@pytest.mark.excecao
class TestCancelamentoSuprimento:
    def _cancelar(self, gestor, suprimento, **dados):
        return gestor.post(reverse("suprimentos:cancelar_suprimento_action", args=[suprimento.pk]), dados)

    def test_spoke_de_cancelamento_abre(self, novo_suprimento, gestor):
        suprimento = novo_suprimento()
        assert gestor.get(reverse("suprimentos:cancelar_suprimento_spoke", args=[suprimento.pk])).status_code == 200

    @pytest.mark.known_bug("BUG-029")
    def test_cancelamento_de_suprimento_aberto(self, novo_suprimento, gestor):
        suprimento = novo_suprimento()
        self._cancelar(gestor, suprimento, justificativa="Concessão em duplicidade")
        assert _status_suprimento(suprimento) == ProcessoStatus.CANCELADO_ANULADO
        assert status_de(suprimento.processo) == ProcessoStatus.CANCELADO_ANULADO
        assert CancelamentoProcessual.objects.get(suprimento=suprimento).tipo == CancelamentoProcessual.TIPO_SUPRIMENTO

    def test_cancelamento_exige_justificativa(self, novo_suprimento, gestor):
        suprimento = novo_suprimento()
        resposta = self._cancelar(gestor, suprimento, justificativa="")
        assert _status_suprimento(suprimento) == "ABERTO"
        assert resposta.status_code < 500

    def _encerrar(self, suprimento):
        status, _ = StatusChoicesSuprimentoDeFundos.objects.get_or_create(status_choice="ENCERRADO")
        suprimento.status = status
        suprimento.save(update_fields=["status"])

    def test_suprimento_encerrado_sem_devolucao_e_recusado(self, novo_suprimento, gestor):
        suprimento = novo_suprimento()
        self._encerrar(suprimento)
        resposta = self._cancelar(gestor, suprimento, justificativa="Erro")
        assert _status_suprimento(suprimento) == "ENCERRADO"
        assert resposta.status_code < 500

    @pytest.mark.known_bug("BUG-020")
    def test_suprimento_encerrado_com_devolucao_cancela_atomicamente(self, novo_suprimento, gestor):
        suprimento = novo_suprimento()
        self._encerrar(suprimento)
        self._cancelar(gestor, suprimento, justificativa="Erro", valor_devolvido="500,00",
                       data_devolucao="2026-03-01", comprovante_devolucao=pdf_upload("gru.pdf"))
        assert _status_suprimento(suprimento) == ProcessoStatus.CANCELADO_ANULADO
        assert DevolucaoProcessual.objects.filter(processo=suprimento.processo).exists()
