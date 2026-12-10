"""Fluxo de Diárias — docs/fluxos/diarias.md e docs/arquitetura/controle_acesso_contextual.md §1.

Fluxo feliz: RASCUNHO → SOLICITADA → APROVADA (pelo proponente) → vinculada a processo.
Exceções: autorização por terceiro, autorização fora de SOLICITADA, vínculo após autorização,
devolução acima do valor, cancelamento (justificativa, entidade paga, rascunho).
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import CancelamentoProcessual, EstadoProcesso
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import (
    Diaria,
    Jeton,
    MeiosDeTransporte,
)
from commons.workflow.carga import posicionar
from tests.conftest import status_de, submeter_formulario

pytestmark = pytest.mark.django_db

STATUS_VERBA_RASCUNHO = EstadoVerba.RASCUNHO
STATUS_VERBA_SOLICITADA = EstadoVerba.SOLICITADA
STATUS_VERBA_APROVADA = EstadoVerba.APROVADA
STATUS_VERBA_REVISADA = EstadoVerba.REVISADA
STATUS_DIARIA_ENVIADA = EstadoVerba.ENVIADA_PAGAMENTO
STATUS_VERBA_PAGA = EstadoVerba.PAGA
STATUS_VERBA_CANCELADA = EstadoVerba.CANCELADO
STATUS_VERBA_REJEITADA = EstadoVerba.REJEITADA

PERMS_GESTOR_DIARIAS = [
    "verbas_indenizatorias.pode_criar_diarias",
    "verbas_indenizatorias.pode_gerenciar_diarias",
    "pagamentos.operador_contas_a_pagar",
]


@pytest.fixture
def gestor(persona_factory):
    return persona_factory("gestor_diarias", perms=PERMS_GESTOR_DIARIAS)


@pytest.fixture
def proponente(persona_factory):
    return persona_factory("proponente", perms=["verbas_indenizatorias.pode_gerenciar_diarias", "verbas_indenizatorias.pode_autorizar_diarias"])


@pytest.fixture
def nova_diaria(builder, proponente):
    seq = {"n": 0}

    def criar(status=STATUS_VERBA_RASCUNHO, processo=None, valor_total=Decimal("450.00"), autorizada=False):
        seq["n"] += 1
        meio, _ = MeiosDeTransporte.objects.get_or_create(meio_de_transporte="VEICULO PROPRIO")
        saida = date(2026, 4, 1) + timedelta(days=seq["n"] * 30)
        diaria = Diaria(
            processo=processo, beneficiario=builder.credor(tipo="PF"), proponente=proponente.user,
            criado_por=proponente.user, tipo_solicitacao="INICIAL", data_saida=saida,
            data_retorno=saida + timedelta(days=1), cidade_origem="FLORIANOPOLIS", cidade_destino="BRASILIA",
            objetivo=f"Reunião {uuid.uuid4().hex[:4]}", quantidade_diarias=Decimal("1.5"),
            meio_de_transporte=meio, valor_total=valor_total, autorizada=autorizada,
        )
        diaria._bypass_domain_seal = True
        posicionar(diaria, status)
        diaria._bypass_domain_seal = False
        return diaria
    return criar


def _status(diaria):
    diaria.refresh_from_db()
    return diaria.estado


@pytest.mark.fluxo_feliz
class TestFluxoFelizDiaria:
    def test_solicitar_autorizacao(self, nova_diaria, gestor):
        diaria = nova_diaria()
        gestor.post(reverse("verbas_indenizatorias:solicitar_autorizacao_diaria_action", args=[diaria.pk]))
        assert _status(diaria) == STATUS_VERBA_SOLICITADA

    def test_proponente_autoriza(self, nova_diaria, proponente):
        diaria = nova_diaria(STATUS_VERBA_SOLICITADA)
        resposta = proponente.post(reverse("verbas_indenizatorias:autorizar_diaria_action", args=[diaria.pk]))
        assert _status(diaria) == STATUS_VERBA_APROVADA
        diaria.refresh_from_db()
        assert diaria.autorizada is True
        assert resposta.status_code == 302

    def test_proponente_autoriza_pelo_painel(self, nova_diaria, proponente):
        """BUG-056: o painel de autorização tem o botão (a assinatura na Autentique não muda o status)."""
        diaria = nova_diaria(STATUS_VERBA_SOLICITADA)
        submeter_formulario(
            proponente,
            reverse("verbas_indenizatorias:painel_autorizacao_diarias"),
            reverse("verbas_indenizatorias:autorizar_diaria_action", args=[diaria.pk]),
        )
        assert _status(diaria) == STATUS_VERBA_APROVADA

    def test_vinculo_a_processo_pre_autorizacao_sincroniza_processo(self, nova_diaria, gestor, builder):
        """diarias.md §4: recalcula totais, força tipo VERBAS INDENIZATÓRIAS e zera extraorçamentário."""
        processo = builder.criar(
            EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS", extraorcamentario=True
        )
        diaria = nova_diaria(STATUS_VERBA_REVISADA)
        resposta = gestor.post(
            reverse("verbas_indenizatorias:vincular_diaria_processo_action", args=[diaria.pk]), {"processo_id": processo.pk}
        )
        assert resposta.status_code == 302
        diaria.refresh_from_db()
        processo.refresh_from_db()
        assert diaria.processo_id == processo.pk
        assert _status(diaria) == STATUS_DIARIA_ENVIADA
        assert processo.tipo_pagamento.tipo_pagamento.upper() == "VERBAS INDENIZATÓRIAS"
        assert processo.extraorcamentario is False
        assert processo.valor_bruto == diaria.valor_total

    def test_hub_e_spokes_da_diaria_abrem(self, nova_diaria, gestor):
        diaria = nova_diaria(STATUS_VERBA_APROVADA)
        for nome in ("diaria_detail", "vinculo_diaria_spoke", "cancelar_diaria_spoke"):
            resposta = gestor.get(reverse(f"verbas_indenizatorias:{nome}", args=[diaria.pk]))
            assert resposta.status_code == 200, f"{nome} -> {resposta.status_code}"

    def test_devolucao_da_diaria_abre_valor_a_receber(self, nova_diaria, gestor, builder):
        """Devolução de diária não utilizada = valor a receber (acerto regular), na lista única."""
        diaria = nova_diaria(STATUS_VERBA_APROVADA)
        sem_processo = gestor.get(reverse("verbas_indenizatorias:devolucao_diaria_spoke", args=[diaria.pk]))
        assert sem_processo.url == reverse("verbas_indenizatorias:diaria_detail", args=[diaria.pk])
        diaria.processo = builder.criar(EstadoProcesso.PAGO_EM_CONFERENCIA)
        diaria._bypass_domain_seal = True
        diaria.save(update_fields=["processo"])
        resposta = gestor.get(reverse("verbas_indenizatorias:devolucao_diaria_spoke", args=[diaria.pk]))
        assert resposta.url == f"{reverse('valores_receber:novo')}?processo={diaria.processo_id}&diaria={diaria.pk}"


@pytest.mark.excecao
class TestExcecoesDiaria:
    def test_somente_o_proponente_autoriza(self, nova_diaria, persona_factory):
        """Outro autorizador que não é o proponente: mensagem de erro + redirect, sem 403/500 (controle_acesso_contextual.md §1.2)."""
        outro = persona_factory("outro", perms=["verbas_indenizatorias.pode_autorizar_diarias"])
        diaria = nova_diaria(STATUS_VERBA_SOLICITADA)
        resposta = outro.post(reverse("verbas_indenizatorias:autorizar_diaria_action", args=[diaria.pk]))
        assert _status(diaria) == STATUS_VERBA_SOLICITADA
        assert resposta.status_code == 302

    def test_autorizacao_exige_status_solicitada(self, nova_diaria, proponente):
        diaria = nova_diaria(STATUS_VERBA_RASCUNHO)
        resposta = proponente.post(reverse("verbas_indenizatorias:autorizar_diaria_action", args=[diaria.pk]))
        assert _status(diaria) == STATUS_VERBA_RASCUNHO
        assert resposta.status_code == 302

    @pytest.mark.parametrize("origem", [STATUS_VERBA_APROVADA, STATUS_VERBA_CANCELADA, STATUS_VERBA_PAGA])
    def test_solicitar_autorizacao_so_a_partir_de_rascunho(self, nova_diaria, gestor, origem):
        """diarias.md (diagrama): solicitar_autorizacao_diaria_action é RASCUNHO → SOLICITADA."""
        diaria = nova_diaria(origem)
        gestor.post(reverse("verbas_indenizatorias:solicitar_autorizacao_diaria_action", args=[diaria.pk]))
        assert _status(diaria) == origem

    @pytest.mark.parametrize("status_processo", [EstadoProcesso.A_PAGAR_AUTORIZADO, EstadoProcesso.PAGO_EM_CONFERENCIA])
    def test_vinculo_bloqueado_apos_autorizacao_do_processo(self, nova_diaria, gestor, builder, status_processo):
        processo = builder.criar(status_processo)
        diaria = nova_diaria(STATUS_VERBA_APROVADA)
        resposta = gestor.post(
            reverse("verbas_indenizatorias:vincular_diaria_processo_action", args=[diaria.pk]), {"processo_id": processo.pk}
        )
        diaria.refresh_from_db()
        assert diaria.processo_id is None
        assert resposta.status_code < 500

    def test_beneficiario_sem_permissao_de_backoffice_nao_vincula(self, nova_diaria, proponente, builder):
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
        diaria = nova_diaria(STATUS_VERBA_APROVADA)
        resposta = proponente.post(
            reverse("verbas_indenizatorias:vincular_diaria_processo_action", args=[diaria.pk]), {"processo_id": processo.pk}
        )
        assert resposta.status_code == 403


def _vincular(gestor, diaria, processo):
    return gestor.post(
        reverse("verbas_indenizatorias:vincular_diaria_processo_action", args=[diaria.pk]), {"processo_id": processo.pk}
    )


def _novo_jeton(builder, processo):
    return Jeton.objects.create(
        processo=processo, beneficiario=builder.credor(tipo="PF"), numero_sequencial=f"J-{uuid.uuid4().hex[:4]}",
        reuniao="2026/1", data_evento=date(2026, 4, 1), valor_total=Decimal("500.00"),
    )


@pytest.mark.excecao
class TestNaturezaDoProcessoNoVinculo:
    """Verbas nunca dividem processo com pagamentos de outra natureza; misturar tipos de verba é configurável."""

    def test_processo_de_contas_fixas_recusa_diaria_e_fica_intacto(self, nova_diaria, gestor, builder):
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="CONTAS FIXAS", valor=Decimal("8000.00"))
        diaria = nova_diaria(STATUS_VERBA_REVISADA)
        resposta = _vincular(gestor, diaria, processo)
        assert resposta.status_code == 302
        diaria.refresh_from_db()
        processo.refresh_from_db()
        assert diaria.processo_id is None
        assert _status(diaria) == STATUS_VERBA_REVISADA
        assert processo.valor_bruto == Decimal("8000.00")
        assert processo.tipo_pagamento.tipo_pagamento.upper() == "CONTAS FIXAS"

    def test_processo_de_contas_fixas_nao_aparece_para_vinculo(self, nova_diaria, gestor, builder):
        contas = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="CONTAS FIXAS")
        verbas = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
        diaria = nova_diaria(STATUS_VERBA_REVISADA)
        resposta = gestor.get(reverse("verbas_indenizatorias:vinculo_diaria_spoke", args=[diaria.pk]))
        ids = {p.pk for p in resposta.context["processos_vinculaveis"]}
        assert verbas.pk in ids
        assert contas.pk not in ids

    @pytest.mark.parametrize("permitir_mistos", [False, True])
    def test_processo_de_verbas_com_nota_fiscal_recusa_diaria(self, nova_diaria, gestor, builder, settings, permitir_mistos):
        settings.VERBAS_PERMITIR_TIPOS_MISTOS_NO_PROCESSO = permitir_mistos
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
        builder.nota_fiscal(processo)
        diaria = nova_diaria(STATUS_VERBA_REVISADA)
        _vincular(gestor, diaria, processo)
        diaria.refresh_from_db()
        assert diaria.processo_id is None

    def test_tipos_mistos_bloqueados_por_padrao(self, nova_diaria, gestor, builder, settings):
        settings.VERBAS_PERMITIR_TIPOS_MISTOS_NO_PROCESSO = False
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
        _novo_jeton(builder, processo)
        diaria = nova_diaria(STATUS_VERBA_REVISADA)
        listados = gestor.get(reverse("verbas_indenizatorias:vinculo_diaria_spoke", args=[diaria.pk]))
        assert processo.pk not in {p.pk for p in listados.context["processos_vinculaveis"]}
        _vincular(gestor, diaria, processo)
        diaria.refresh_from_db()
        assert diaria.processo_id is None

    def test_tipos_mistos_permitidos_por_configuracao(self, nova_diaria, gestor, builder, settings):
        settings.VERBAS_PERMITIR_TIPOS_MISTOS_NO_PROCESSO = True
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
        jeton = _novo_jeton(builder, processo)
        diaria = nova_diaria(STATUS_VERBA_REVISADA)
        listados = gestor.get(reverse("verbas_indenizatorias:vinculo_diaria_spoke", args=[diaria.pk]))
        assert processo.pk in {p.pk for p in listados.context["processos_vinculaveis"]}
        _vincular(gestor, diaria, processo)
        diaria.refresh_from_db()
        processo.refresh_from_db()
        assert diaria.processo_id == processo.pk
        assert processo.valor_bruto == diaria.valor_total + jeton.valor_total

    def test_hub_mostra_todos_os_tipos_de_um_processo_misto(self, nova_diaria, builder, persona_factory):
        operador = persona_factory(
            "operador_verbas",
            perms=["verbas_indenizatorias.pode_gerenciar_processos_verbas", "pagamentos.operador_contas_a_pagar"],
        )
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
        diaria = nova_diaria(STATUS_DIARIA_ENVIADA, processo=processo)
        jeton = _novo_jeton(builder, processo)
        for rota in ("processo_verbas_detail", "editar_processo_verbas_itens_detail"):
            resposta = operador.get(reverse(f"verbas_indenizatorias:{rota}", args=[processo.pk]))
            assert resposta.status_code == 200
            html = resposta.content.decode()
            assert diaria.beneficiario.nome in html, rota
            assert jeton.beneficiario.nome in html, rota
            assert "Jetons" in html and "Diárias" in html, rota


@pytest.mark.excecao
class TestCancelamentoDiaria:
    def _cancelar(self, gestor, diaria, **dados):
        return gestor.post(reverse("verbas_indenizatorias:cancelar_diaria_action", args=[diaria.pk]), dados)

    def test_cancelamento_da_unica_diaria_nao_paga_cancela_o_processo_vazio(self, nova_diaria, gestor, builder):
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
        diaria = nova_diaria(STATUS_DIARIA_ENVIADA, processo=processo)
        self._cancelar(gestor, diaria, justificativa="Viagem cancelada")
        assert _status(diaria) == STATUS_VERBA_CANCELADA
        diaria.refresh_from_db()
        assert diaria.autorizada is False
        assert diaria.processo_id is None
        assert status_de(processo) == EstadoProcesso.CANCELADO_ANULADO
        registro = CancelamentoProcessual.objects.get(diaria=diaria)
        assert registro.tipo == CancelamentoProcessual.TIPO_DIARIA
        assert registro.processo_id == processo.pk

    def test_cancelamento_exige_justificativa(self, nova_diaria, gestor, builder):
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
        diaria = nova_diaria(STATUS_VERBA_APROVADA, processo=processo)
        resposta = self._cancelar(gestor, diaria, justificativa="")
        assert _status(diaria) == STATUS_VERBA_APROVADA
        assert resposta.status_code < 500

    def test_diaria_paga_sem_devolucao_e_recusada(self, nova_diaria, gestor, builder):
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
        diaria = nova_diaria(STATUS_VERBA_PAGA, processo=processo)
        resposta = self._cancelar(gestor, diaria, justificativa="Erro")
        assert _status(diaria) == STATUS_VERBA_PAGA
        assert resposta.status_code < 500

    def test_rascunho_sem_processo_pode_ser_cancelado(self, nova_diaria, gestor):
        """diarias.md (diagrama): RASCUNHO → CANCELADA_ANULADA via cancelar_diaria_action."""
        diaria = nova_diaria(STATUS_VERBA_RASCUNHO)
        resposta = self._cancelar(gestor, diaria, justificativa="Solicitação criada por engano")
        assert _status(diaria) == STATUS_VERBA_CANCELADA
        assert resposta.status_code == 302


    @pytest.mark.parametrize("origem", [STATUS_VERBA_SOLICITADA, STATUS_VERBA_APROVADA])
    def test_diaria_nao_vinculada_pode_ser_cancelada(self, nova_diaria, gestor, origem):
        """diarias.md (diagrama): SOLICITADA/APROVADA → CANCELADA_ANULADA antes do vínculo."""
        diaria = nova_diaria(origem)
        self._cancelar(gestor, diaria, justificativa="Viagem cancelada")
        assert _status(diaria) == STATUS_VERBA_CANCELADA
        registro = CancelamentoProcessual.objects.get(diaria=diaria)
        assert registro.processo_id is None
        assert registro.tipo == CancelamentoProcessual.TIPO_DIARIA

    def test_diaria_cancelada_nao_gera_segundo_cancelamento(self, nova_diaria, gestor):
        diaria = nova_diaria(STATUS_VERBA_RASCUNHO)
        self._cancelar(gestor, diaria, justificativa="primeiro")
        resposta = self._cancelar(gestor, diaria, justificativa="segundo")
        assert CancelamentoProcessual.objects.filter(diaria=diaria).count() == 1
        assert resposta.status_code == 302

    def test_solicitar_autorizacao_a_partir_de_rascunho(self, nova_diaria, gestor):
        diaria = nova_diaria(STATUS_VERBA_RASCUNHO)
        gestor.post(reverse("verbas_indenizatorias:solicitar_autorizacao_diaria_action", args=[diaria.pk]))
        assert _status(diaria) == STATUS_VERBA_SOLICITADA

def test_agrupamento_de_diarias_cria_processo_por_remessa_bancaria(nova_diaria, persona_factory, builder):
    """BUG-055: agrupar verbas revisadas cria o processo de pagamento (forma padrão: remessa bancária)."""
    from apps.verbas_indenizatorias.services.processo_integration import (
        FORMA_PAGAMENTO_VERBAS,
    )

    forma = builder.forma_pagamento(FORMA_PAGAMENTO_VERBAS)  # catálogo do setup_headstart é reaproveitado
    diarias = [nova_diaria(status=STATUS_VERBA_REVISADA, valor_total=Decimal(v)) for v in ("450.00", "300.00")]
    operador = persona_factory("agrupador", perms=[
        "verbas_indenizatorias.pode_agrupar_verbas", "verbas_indenizatorias.pode_gerenciar_processos_verbas",
        "pagamentos.operador_contas_a_pagar",
    ])

    resposta = operador.post(
        reverse("verbas_indenizatorias:agrupar_verbas_detail", args=["diaria"]),
        {"verbas_selecionadas": [d.pk for d in diarias]},
    )

    assert resposta.status_code == 302
    for diaria in diarias:
        diaria.refresh_from_db()
    processo = diarias[0].processo
    assert processo is not None and diarias[1].processo == processo
    assert processo.forma_pagamento == forma
    assert processo.tipo_pagamento.tipo_pagamento == "VERBAS INDENIZATÓRIAS"
    assert processo.valor_bruto == Decimal("750.00")
    assert status_de(processo) == EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO
    hub = reverse("verbas_indenizatorias:processo_verbas_detail", args=[processo.pk])
    assert resposta.url == hub  # antes apontava para uma rota inexistente
    assert operador.get(hub).status_code == 200
    documentos = operador.get(
        reverse("verbas_indenizatorias:processo_verbas_edit_documentos", args=[processo.pk])
    )
    assert documentos.status_code == 200
    assert reverse("verbas_indenizatorias:diaria_detail", args=[diarias[0].pk]) in documentos.content.decode()


def test_servico_de_agrupamento_informa_forma_de_pagamento(builder):
    """``Processo.forma_pagamento`` é obrigatória; o serviço a informa mesmo sem catálogo prévio."""
    from apps.verbas_indenizatorias.services.processo_integration import (
        criar_processo_e_vincular_verbas,
    )

    processo, falhas = criar_processo_e_vincular_verbas([], "diaria", builder.credor())

    assert processo.pk
    assert processo.forma_pagamento.forma_pagamento == "REMESSA BANCÁRIA"
    assert falhas == []


def test_agrupamento_sem_selecao_volta_para_a_lista(persona_factory):
    """Caminho de erro do agrupamento: redireciona à lista do tipo de verba (antes: nome sem namespace → 500)."""
    operador = persona_factory("agrupador", perms=["verbas_indenizatorias.pode_agrupar_verbas"])

    resposta = operador.post(reverse("verbas_indenizatorias:agrupar_verbas_detail", args=["diaria"]), {})

    assert resposta.status_code == 302
    assert resposta["Location"] == reverse("verbas_indenizatorias:diarias_list")


def test_revisao_de_prestacao_aponta_para_a_prestacao_da_diaria(nova_diaria, persona_factory):
    """O botão "Adicionar/Editar" leva à prestação pela diária (a rota recebe o id da diária, não da prestação)."""
    from apps.verbas_indenizatorias.models import PrestacaoContasDiaria

    nova_diaria()  # desalinha os ids de diária e prestação
    diaria = nova_diaria()
    prestacao = PrestacaoContasDiaria.objects.create(diaria=diaria)
    revisor = persona_factory("revisor", perms=["verbas_indenizatorias.visualizar_prestacao_contas"])

    resposta = revisor.get(reverse("verbas_indenizatorias:revisar_prestacao_detail", args=[prestacao.pk]))

    assert resposta.status_code == 200
    pagina = resposta.content.decode()
    assert reverse("verbas_indenizatorias:prestacao_diaria_detail", args=[diaria.pk]) in pagina
    assert reverse("verbas_indenizatorias:revisar_prestacoes_list") in pagina


# --------------------------------------------------------------------------------------------
# Correções do fluxo de diárias (turnpike completo, sobreposição, devoluções, assinatura do PCD)
# --------------------------------------------------------------------------------------------


@pytest.mark.excecao
class TestTurnpikeDiaria:
    """diarias.md §1: toda transição da diária passa pelo motor (``workflows/verba_indenizatoria.yaml``)."""

    def test_motor_recusa_pular_revisao(self, nova_diaria, gestor):
        from django.core.exceptions import ValidationError

        diaria = nova_diaria(STATUS_VERBA_APROVADA)
        with pytest.raises(ValidationError, match="não permitida"):
            diaria.transicionar("enviar_para_pagamento", gestor.user)
        assert _status(diaria) == STATUS_VERBA_APROVADA

    def test_carga_recusa_estado_inexistente(self, nova_diaria):
        from django.core.exceptions import ValidationError

        with pytest.raises(ValidationError, match="não existe"):
            nova_diaria("STATUS LEGADO")

    def test_transicao_grava_autoria_no_historico(self, nova_diaria, proponente):
        """O motor repassa o usuário ao django-simple-history (trilha de auditoria)."""
        diaria = nova_diaria(STATUS_VERBA_SOLICITADA)
        diaria.transicionar("autorizar", proponente.user)
        ultimo = diaria.history.order_by("-history_id").first()
        assert ultimo.history_user == proponente.user

    def test_autorizar_sincroniza_autorizada(self, nova_diaria, proponente):
        diaria = nova_diaria(STATUS_VERBA_SOLICITADA)
        diaria.transicionar("autorizar", proponente.user)
        diaria.refresh_from_db()
        assert diaria.autorizada is True

    def test_revisao_operacional_leva_diaria_a_revisada(self, nova_diaria, gestor, monkeypatch):
        """APROVADA → REVISADA; o PCD (recibo) é enviado para assinatura do beneficiário."""
        from apps.verbas_indenizatorias.views.solicitacoes import (
            actions as revisao_actions,
        )

        enviados = []

        def _fake_enviar(pdf_bytes, nome, signatarios):
            enviados.append(signatarios)
            return {"id": "doc-123", "url": "https://autentique.test/doc-123"}

        monkeypatch.setattr(revisao_actions, "enviar_documento_para_assinatura", _fake_enviar)
        diaria = nova_diaria(STATUS_VERBA_APROVADA)
        diaria.beneficiario.email = "beneficiario@ex.com"
        diaria.beneficiario.save(update_fields=["email"])

        resposta = gestor.post(
            reverse("verbas_indenizatorias:aprovar_revisao_solicitacao_action", args=["diaria", diaria.pk])
        )

        assert resposta.status_code == 302
        assert _status(diaria) == STATUS_VERBA_REVISADA
        assert enviados == [[{"email": "beneficiario@ex.com", "action": "SIGN"}]]

    def test_revisao_sem_email_do_beneficiario_emite_pcd_sem_enviar(self, nova_diaria, gestor, monkeypatch):
        from apps.verbas_indenizatorias.views.solicitacoes import (
            actions as revisao_actions,
        )

        def _nao_deveria_enviar(*args, **kwargs):
            raise AssertionError("Sem e-mail do beneficiário o PCD não deve ir para a Autentique.")

        monkeypatch.setattr(revisao_actions, "enviar_documento_para_assinatura", _nao_deveria_enviar)
        diaria = nova_diaria(STATUS_VERBA_APROVADA)
        diaria.beneficiario.email = ""
        diaria.beneficiario.usuario = None
        diaria.beneficiario.save(update_fields=["email", "usuario"])

        gestor.post(reverse("verbas_indenizatorias:aprovar_revisao_solicitacao_action", args=["diaria", diaria.pk]))

        assert _status(diaria) == STATUS_VERBA_REVISADA
        assert diaria.assinaturas_autentique.filter(tipo_documento="PCD").exists()


@pytest.mark.excecao
class TestSobreposicaoDePeriodo:
    def _nova_no_mesmo_periodo(self, base):
        return Diaria(
            beneficiario=base.beneficiario, proponente=base.proponente, tipo_solicitacao="INICIAL",
            data_saida=base.data_saida, data_retorno=base.data_retorno, cidade_origem="FLORIANOPOLIS",
            cidade_destino="BRASILIA", objetivo="Nova viagem", quantidade_diarias=Decimal("1.5"),
        )

    def test_diaria_ativa_bloqueia_o_periodo(self, nova_diaria):
        from django.core.exceptions import ValidationError

        base = nova_diaria(STATUS_VERBA_APROVADA)
        with pytest.raises(ValidationError, match="Conflito de datas"):
            self._nova_no_mesmo_periodo(base).full_clean()

    @pytest.mark.parametrize("status_liberador", [STATUS_VERBA_CANCELADA, STATUS_VERBA_REJEITADA])
    def test_diaria_cancelada_ou_rejeitada_libera_o_periodo(self, nova_diaria, status_liberador):
        base = nova_diaria(status_liberador)
        nova = self._nova_no_mesmo_periodo(base)
        nova.save()
        assert nova.pk


# --------------------------------------------------------------------------------------------
# Vínculo só de diárias REVISADAS, PAGA pelo turnpike e cancelamento sem anular o processo
# --------------------------------------------------------------------------------------------


def _processo_com_diarias(nova_diaria, builder, valores, status_diaria=STATUS_DIARIA_ENVIADA, status_processo=None):
    from apps.verbas_indenizatorias.services.vinculos_diaria import (
        recalcular_totais_processo_verbas,
    )
    from commons.workflow.carga import posicionar

    processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
    # Diária em processo já passou pela autorização do proponente.
    diarias = [
        nova_diaria(status_diaria, processo=processo, valor_total=Decimal(v), autorizada=True) for v in valores
    ]
    recalcular_totais_processo_verbas(processo)
    if status_processo:
        # Como no fixture de jeton pago: o processo é baixado depois do vínculo.
        posicionar(processo, status_processo)
    processo.refresh_from_db()
    return processo, diarias


@pytest.mark.excecao
class TestVinculoSoDeDiariaRevisada:
    @pytest.mark.parametrize("origem", [STATUS_VERBA_RASCUNHO, STATUS_VERBA_SOLICITADA, STATUS_VERBA_APROVADA])
    def test_diaria_nao_revisada_nao_e_vinculada(self, nova_diaria, gestor, builder, origem):
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
        diaria = nova_diaria(origem)
        resposta = gestor.post(
            reverse("verbas_indenizatorias:vincular_diaria_processo_action", args=[diaria.pk]), {"processo_id": processo.pk}
        )
        assert resposta.status_code == 302
        diaria.refresh_from_db()
        assert diaria.processo_id is None
        assert _status(diaria) == origem

    def test_desvincular_devolve_a_diaria_para_revisada(self, nova_diaria, gestor, builder):
        _, (diaria,) = _processo_com_diarias(nova_diaria, builder, ["450.00"])
        gestor.post(reverse("verbas_indenizatorias:desvincular_diaria_processo_action", args=[diaria.pk]))
        diaria.refresh_from_db()
        assert diaria.processo_id is None
        assert _status(diaria) == STATUS_VERBA_REVISADA


class TestPagamentoDoProcessoMarcaDiariaPaga:
    def test_registrar_comprovante_paga_as_verbas_pelo_efeito(self, nova_diaria, builder, personas, settings):
        """A baixa do processo (transição do motor) dispara ``pagar_verbas_vinculadas``."""
        settings.ORGAO_NOME_COMPLETO = "Conselho de Teste"  # exigido pelo recibo do jeton anexado na baixa
        from apps.verbas_indenizatorias.models import Jeton
        from commons.workflow.models import TransicaoRegistro
        from tests.conftest import avancar

        processo = builder.em_status(EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE, tipo="VERBAS INDENIZATÓRIAS")
        diaria = nova_diaria(STATUS_DIARIA_ENVIADA, processo=processo, autorizada=True)
        jeton = Jeton.objects.create(
            processo=processo, beneficiario=builder.credor(tipo="PF"), numero_sequencial="J-EF",
            reuniao="2026/1", data_evento=date(2026, 4, 1), valor_total=Decimal("100.00"),
        )

        avancar(processo, EstadoProcesso.PAGO_EM_CONFERENCIA, personas["operador"].user)

        jeton.refresh_from_db()
        assert _status(diaria) == STATUS_VERBA_PAGA
        assert jeton.estado == STATUS_VERBA_PAGA
        registros = TransicaoRegistro.objects.filter(estado_destino=STATUS_VERBA_PAGA).values_list("transicao", "papel")
        assert set(registros) == {("pagar", "__automatica__"), ("pagar_vinculo_direto", "__automatica__")}

    def test_diaria_enviada_vira_paga(self, nova_diaria, builder):
        from apps.verbas_indenizatorias.services.processo_integration import (
            sincronizar_relacoes_apos_transicao,
        )

        processo, (diaria,) = _processo_com_diarias(nova_diaria, builder, ["450.00"])
        sincronizar_relacoes_apos_transicao(processo, "LANÇADO", EstadoProcesso.PAGO_EM_CONFERENCIA.label)
        assert _status(diaria) == STATUS_VERBA_PAGA

    def test_diaria_cancelada_apos_pagamento_nao_volta_a_paga(self, nova_diaria, builder):
        from apps.verbas_indenizatorias.services.processo_integration import (
            sincronizar_relacoes_apos_transicao,
        )

        processo, (diaria,) = _processo_com_diarias(nova_diaria, builder, ["450.00"], status_diaria=STATUS_VERBA_CANCELADA)
        sincronizar_relacoes_apos_transicao(processo, "PAGO - EM CONFERÊNCIA", "PAGO - CONFERIDO")
        assert _status(diaria) == STATUS_VERBA_CANCELADA

    def test_diaria_fora_do_fluxo_bloqueia_a_baixa_com_mensagem_clara(self, nova_diaria, builder):
        """Diária legada (APROVADA dentro de processo) é recusada; a baixa atômica é desfeita."""
        from django.core.exceptions import ValidationError

        from apps.verbas_indenizatorias.services.processo_integration import (
            sincronizar_relacoes_apos_transicao,
        )

        processo, (diaria,) = _processo_com_diarias(nova_diaria, builder, ["450.00"], status_diaria=STATUS_VERBA_APROVADA)
        with pytest.raises(ValidationError, match=rf"Diária #{diaria.numero_siscac or diaria.id}"):
            sincronizar_relacoes_apos_transicao(processo, "LANÇADO", EstadoProcesso.PAGO_EM_CONFERENCIA.label)


@pytest.mark.excecao
class TestCancelamentoSemAnularProcesso:
    def _cancelar(self, gestor, diaria, **dados):
        return gestor.post(
            reverse("verbas_indenizatorias:cancelar_diaria_action", args=[diaria.pk]),
            {"justificativa": "Viagem cancelada", **dados},
        )

    def test_diaria_rejeitada_nao_pode_ser_cancelada(self, nova_diaria, gestor):
        diaria = nova_diaria(STATUS_VERBA_REJEITADA)
        resposta = self._cancelar(gestor, diaria)
        assert resposta.status_code == 302
        assert _status(diaria) == STATUS_VERBA_REJEITADA
        assert not CancelamentoProcessual.objects.filter(diaria=diaria).exists()

    def test_nao_paga_e_desvinculada_e_o_processo_segue(self, nova_diaria, gestor, builder):
        processo, (cancelada, mantida) = _processo_com_diarias(nova_diaria, builder, ["450.00", "300.00"])
        assert processo.valor_bruto == Decimal("750.00")

        self._cancelar(gestor, cancelada)

        cancelada.refresh_from_db()
        processo.refresh_from_db()
        assert _status(cancelada) == STATUS_VERBA_CANCELADA
        assert cancelada.processo_id is None
        assert cancelada.autorizada is False
        assert status_de(processo) == EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO
        assert processo.valor_bruto == processo.valor_liquido == Decimal("300.00")
        assert _status(mantida) == STATUS_DIARIA_ENVIADA
        assert CancelamentoProcessual.objects.get(diaria=cancelada).processo_id == processo.pk

    @pytest.mark.parametrize(
        "status_processo", [EstadoProcesso.A_PAGAR_AUTORIZADO, EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE]
    )
    def test_processo_autorizado_e_nao_pago_bloqueia_o_cancelamento(self, nova_diaria, gestor, builder, status_processo):
        processo, (diaria,) = _processo_com_diarias(nova_diaria, builder, ["450.00"], status_processo=status_processo)
        resposta = self._cancelar(gestor, diaria)
        assert resposta.status_code == 302
        diaria.refresh_from_db()
        assert diaria.processo_id == processo.pk
        assert _status(diaria) == STATUS_DIARIA_ENVIADA
        assert status_de(processo) == status_processo
        assert not CancelamentoProcessual.objects.filter(diaria=diaria).exists()

    def test_paga_exige_devolucao(self, nova_diaria, gestor, builder):
        _, (diaria, _outra) = _processo_com_diarias(
            nova_diaria, builder, ["450.00", "300.00"], status_diaria=STATUS_VERBA_PAGA,
            status_processo=EstadoProcesso.PAGO_EM_CONFERENCIA,
        )
        self._cancelar(gestor, diaria)
        assert _status(diaria) == STATUS_VERBA_PAGA
        assert not CancelamentoProcessual.objects.filter(diaria=diaria).exists()

    def test_paga_fica_no_processo_com_devolucao_e_total_preservado(self, nova_diaria, gestor, builder):
        from apps.pagamentos.domain_models import DevolucaoProcessual
        from tests.conftest import pdf_upload

        processo, (diaria, outra) = _processo_com_diarias(
            nova_diaria, builder, ["450.00", "300.00"], status_diaria=STATUS_VERBA_PAGA,
            status_processo=EstadoProcesso.PAGO_EM_CONFERENCIA,
        )

        resposta = self._cancelar(
            gestor, diaria, valor_devolvido="450,00", data_devolucao="2026-05-10",
            motivo_devolucao="Viagem não realizada", comprovante_devolucao=pdf_upload("gru.pdf"),
        )

        assert resposta.status_code == 302
        diaria.refresh_from_db()
        processo.refresh_from_db()
        assert _status(diaria) == STATUS_VERBA_CANCELADA
        assert diaria.processo_id == processo.pk, "Diária paga permanece no processo."
        assert diaria.autorizada is True, "O pagamento autorizado continua registrado."
        assert status_de(processo) == EstadoProcesso.PAGO_EM_CONFERENCIA, "O processo não é anulado."
        assert processo.valor_bruto == processo.valor_liquido == Decimal("750.00"), "Total = valor debitado."
        assert _status(outra) == STATUS_VERBA_PAGA
        devolucao = DevolucaoProcessual.objects.get(processo=processo)
        assert devolucao.valor_devolvido == Decimal("450.00")
        assert CancelamentoProcessual.objects.get(diaria=diaria).processo_id == processo.pk

    def test_hub_do_processo_mostra_cancelamentos_e_devolucoes(self, nova_diaria, gestor, builder, persona_factory):
        from tests.conftest import pdf_upload

        processo, (paga, _) = _processo_com_diarias(
            nova_diaria, builder, ["450.00", "300.00"], status_diaria=STATUS_VERBA_PAGA,
            status_processo=EstadoProcesso.PAGO_EM_CONFERENCIA,
        )
        self._cancelar(
            gestor, paga, valor_devolvido="450,00", data_devolucao="2026-05-10",
            motivo_devolucao="Viagem não realizada", comprovante_devolucao=pdf_upload("gru.pdf"),
        )
        operador = persona_factory("operador_verbas", perms=[
            "verbas_indenizatorias.pode_gerenciar_processos_verbas", "pagamentos.operador_contas_a_pagar",
        ])

        pagina = operador.get(reverse("verbas_indenizatorias:processo_verbas_detail", args=[processo.pk]))

        assert pagina.status_code == 200
        html = pagina.content.decode()
        assert "Cancelamentos e Devoluções" in html
        assert "Cancelada após pagamento - mantida no total, com devolução" in html
        assert "Viagem não realizada" in html
        assert "Devolvido ao caixa" in html


class TestTotaisDoProcessoDeVerbas:
    """Bordas apontadas pelo teste de mutação (docs/qualidade/avaliacao_estrutura_testes.md §5.1)."""

    def test_total_soma_todas_as_naturezas_de_verba(self, nova_diaria, builder):
        from apps.verbas_indenizatorias.services.vinculos_diaria import (
            recalcular_totais_processo_verbas,
        )

        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
        nova_diaria(STATUS_DIARIA_ENVIADA, processo=processo, valor_total=Decimal("450.00"))
        _novo_jeton(builder, processo)  # 500,00
        recalcular_totais_processo_verbas(processo)
        processo.refresh_from_db()
        assert processo.valor_bruto == processo.valor_liquido == Decimal("950.00")

    def test_recalculo_corrige_tipo_de_pagamento(self, nova_diaria, builder):
        from apps.verbas_indenizatorias.services.vinculos_diaria import (
            recalcular_totais_processo_verbas,
        )

        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, extraorcamentario=True)
        nova_diaria(STATUS_DIARIA_ENVIADA, processo=processo, valor_total=Decimal("450.00"))
        recalcular_totais_processo_verbas(processo)
        processo.refresh_from_db()
        assert processo.tipo_pagamento.tipo_pagamento.upper() == "VERBAS INDENIZATÓRIAS"
        assert processo.extraorcamentario is False

    def test_mover_diaria_recalcula_o_processo_de_origem(self, nova_diaria, gestor, builder):
        from apps.verbas_indenizatorias.services.vinculos_diaria import (
            recalcular_totais_processo_verbas,
            vincular_diaria_em_processo_existente,
        )

        origem = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
        destino = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
        movida = nova_diaria(STATUS_DIARIA_ENVIADA, processo=origem, valor_total=Decimal("450.00"))
        nova_diaria(STATUS_DIARIA_ENVIADA, processo=origem, valor_total=Decimal("300.00"))
        recalcular_totais_processo_verbas(origem)

        vincular_diaria_em_processo_existente(movida, destino, gestor.user)
        origem.refresh_from_db()
        destino.refresh_from_db()
        assert origem.valor_bruto == Decimal("300.00")
        assert destino.valor_bruto == Decimal("450.00")

    def test_desvincular_volta_a_diaria_para_revisada_e_zera_o_total(self, nova_diaria, gestor, builder):
        from apps.verbas_indenizatorias.services.vinculos_diaria import (
            desvincular_diaria_do_processo,
            recalcular_totais_processo_verbas,
        )

        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
        diaria = nova_diaria(STATUS_DIARIA_ENVIADA, processo=processo, valor_total=Decimal("450.00"))
        recalcular_totais_processo_verbas(processo)
        desvincular_diaria_do_processo(diaria, gestor.user)
        processo.refresh_from_db()
        assert _status(diaria) == STATUS_VERBA_REVISADA
        assert processo.valor_bruto == Decimal("0.00")

    def test_desvincular_apos_autorizacao_e_recusado(self, nova_diaria, gestor, builder):
        from django.core.exceptions import ValidationError

        from apps.verbas_indenizatorias.services.vinculos_diaria import (
            desvincular_diaria_do_processo,
        )

        processo = builder.criar(EstadoProcesso.A_PAGAR_AUTORIZADO, tipo="VERBAS INDENIZATÓRIAS")
        diaria = nova_diaria(STATUS_DIARIA_ENVIADA, processo=processo)
        with pytest.raises(ValidationError, match="apenas até a autorização"):
            desvincular_diaria_do_processo(diaria, gestor.user)
        diaria.refresh_from_db()
        assert diaria.processo_id == processo.pk
