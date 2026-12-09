"""Fluxo de Suprimento de Fundos — docs/fluxos/suprimento_fundos.md.

Rito do adiantamento (Lei 4.320, art. 68): concessão → empenho → liquidação pela concessão (sem nota
fiscal) → autorização do ordenador → lançamento → crédito no cartão (processo "Pago - Em
Conferência") → o suprido lança as despesas → envia a prestação → o backoffice aprova (suprimento
ENCERRADO, devolução do saldo) → a conferência do processo é liberada → contabilização.

Cada etapa roda com o usuário do grupo canônico (``setup_headstart``) que a executa no órgão; as
classes ``TestQuemNaoPode*`` conferem que os demais grupos são barrados. O suprido não tem grupo nem
permissão: entra pelo vínculo do credor com o usuário (como o beneficiário da diária).
"""

import json
from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import DatabaseError
from django.urls import reverse

from apps.pagamentos.domain_models import (
    CancelamentoProcessual,
    DevolucaoProcessual,
    EstadoProcesso,
    FormasDePagamento,
    Processo,
    TiposDePagamento,
)
from apps.suprimentos.models import (
    DespesaSuprimento,
    PrestacaoContasSuprimento,
    SuprimentoDeFundos,
)
from apps.suprimentos.services.processo_integration import FORMA_PAGAMENTO_SUPRIMENTO
from apps.suprimentos.validators import avisos_da_concessao
from commons.workflow.carga import posicionar
from commons.workflow.excecoes import TransicaoBloqueada
from tests.conftest import (
    mensagens,
    pdf_bytes,
    pdf_upload,
    status_de,
    submeter_formulario,
)
from tests.integridade.rotas import rota_por_view

pytestmark = pytest.mark.django_db

PERMS_SUPRIDO: list[str] = []  # o suprido entra pelo vínculo credor.usuario, sem permissão
# Grupos canônicos sem papel algum no suprimento de fundos.
SEM_PAPEL_NO_SUPRIMENTO = ("ordenador", "contador", "conselheiro", "operador_retencoes", "sem_permissao")


@pytest.fixture
def suprido(persona_factory, builder):
    persona = persona_factory("suprido")
    persona.credor = builder.credor(usuario=persona.user, tipo="PF")
    return persona


@pytest.fixture
def operador(personas):
    """FUNCIONARIO(A) CONTAS A PAGAR: concede, paga, revisa a prestação e confere o processo."""
    return personas["operador"]


@pytest.fixture
def novo_suprimento(suprido, builder):
    """Suprimento ABERTO com processo já pago (crédito no cartão), semeado direto no banco.

    A concessão e o pagamento via HTTP são verificados em ``test_esteira_completa_via_http``;
    semear aqui evita que um defeito numa etapa esconda os das seguintes.
    """
    def criar(valor="500.00", taxa="10.00", estado=EstadoProcesso.PAGO_EM_CONFERENCIA, credor=None):
        credor = credor or suprido.credor
        # Nasce A EMPENHAR, como na concessão, e só depois é posto na etapa pedida.
        processo = builder.criar(EstadoProcesso.A_EMPENHAR, tipo="SUPRIMENTO DE FUNDOS",
                                 forma=FORMA_PAGAMENTO_SUPRIMENTO, credor=credor, valor=Decimal(valor))
        processo.valor_bruto = Decimal(valor) + Decimal(taxa)
        processo.save(update_fields=["valor_bruto"])
        suprimento = SuprimentoDeFundos.objects.create(
            suprido=credor, lotacao="Fiscalização", valor_liquido=Decimal(valor), taxa_saque=Decimal(taxa),
            inicio_periodo=date(2026, 1, 1), fim_periodo=date(2026, 1, 31), data_recibo=date(2026, 1, 2),
            processo=processo,
        )
        posicionar(processo, estado)
        return suprimento
    return criar


def _dados_concessao(suprido, **extra):
    dados = {
        "suprido": suprido.credor.pk, "lotacao": "Fiscalização", "valor_liquido": "500.00", "taxa_saque": "10.00",
        "inicio_periodo": "2026-01-01", "fim_periodo": "2026-01-31", "data_recibo": "2026-01-02",
    }
    dados.update(extra)
    return dados


def _despesa(persona, suprimento, valor="200.00"):
    return persona.post(reverse("suprimentos:adicionar_despesa_action", args=[suprimento.pk]), {
        "data": "2026-01-10", "estabelecimento": "Papelaria Central", "nota_fiscal": "123",
        "detalhamento": "Material de expediente", "valor": valor, "arquivo": pdf_upload("nf.pdf"),
    })


def _enviar(persona, suprimento, **extra):
    dados = {"confirma_fidedignidade": "on"}
    dados.update(extra)
    return persona.post(reverse("suprimentos:enviar_prestacao_suprimento_action", args=[suprimento.pk]), dados)


def _aprovar(persona, prestacao):
    return persona.post(reverse("suprimentos:aprovar_prestacao_suprimento_action", args=[prestacao.pk]))


def _prestacao(suprimento):
    return PrestacaoContasSuprimento.objects.get(suprimento=suprimento)


def _status_suprimento(suprimento):
    suprimento.refresh_from_db()
    return suprimento.rotulo_estado


def _hub(persona, suprimento):
    return persona.get(reverse("suprimentos:suprimento_detail", args=[suprimento.pk]))


# ---------------------------------------------------------------------------
# Jornada ponta a ponta, cada etapa com o grupo que a executa
# ---------------------------------------------------------------------------
@pytest.mark.fluxo_feliz
def test_esteira_completa_via_http(personas, operador, suprido):
    ordenador, contador = personas["ordenador"], personas["contador"]

    def ok(resposta, etapa):
        assert resposta.status_code < 400, f"Etapa '{etapa}' respondeu HTTP {resposta.status_code}"
        return resposta

    # 1. Concessão (operador de contas a pagar), pelo formulário da tela.
    ok(submeter_formulario(operador, reverse("suprimentos:suprimento_create"),
                           reverse("suprimentos:add_suprimento_action"), _dados_concessao(suprido)), "concessão")
    suprimento = SuprimentoDeFundos.objects.get()
    processo = suprimento.processo
    assert status_de(processo) == EstadoProcesso.A_EMPENHAR

    # 2. Empenho, liquidação pela concessão (sem nota fiscal), envio e autorização do ordenador.
    ok(operador.post(reverse("pagamentos:registrar_empenho_action"), {
        "processo_id": processo.pk, "n_nota_empenho": "2026NE77", "data_empenho": "2026-01-02",
        "siscac_file": pdf_upload("siscac.pdf"),
    }), "empenho")
    assert status_de(processo) == EstadoProcesso.AGUARDANDO_LIQUIDACAO
    ok(submeter_formulario(operador, reverse("pagamentos:process_detail", args=[processo.pk]),
                           reverse("pagamentos:avancar_para_pagamento_action", args=[processo.pk])), "liquidação")
    assert status_de(processo) == EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO
    ok(operador.post(reverse("pagamentos:enviar_para_autorizacao_action"),
                     {"processos_selecionados": [processo.pk]}), "envio para autorização")
    ok(submeter_formulario(ordenador, reverse("pagamentos:painel_autorizacao"),
                           reverse("pagamentos:autorizar_pagamento_action"),
                           {"processos_selecionados": [processo.pk]}), "autorização")
    assert status_de(processo) == EstadoProcesso.A_PAGAR_AUTORIZADO

    # 3. Lançamento e comprovante do crédito no cartão: o processo fica pago, aguardando a prestação.
    ok(operador.post(reverse("pagamentos:marcar_como_lancado_action"), {"processo_id": processo.pk}), "lançamento")
    temp = default_storage.save("temp/temp_comprovante_e2e_supr1.pdf", ContentFile(pdf_bytes()))
    resposta = ok(operador.post(rota_por_view("vincular_comprovantes_action").url_exemplo(), data=json.dumps({
        "processo_id": processo.pk,
        "comprovantes": [{"temp_path": temp, "valor_pago": "510.00", "data_pagamento": "2026-01-03"}],
    }), content_type="application/json"), "comprovante")
    assert json.loads(resposta.content)["sucesso"] is True, resposta.content
    assert status_de(processo) == EstadoProcesso.PAGO_EM_CONFERENCIA

    # 4. Conferência fica travada enquanto a prestação não for aprovada.
    with pytest.raises(TransicaoBloqueada, match="prestação de contas"):
        processo.transicionar("conferir", operador.user)

    # 5. O suprido acha o suprimento no painel, lança as despesas (processo já pago) e envia a prestação.
    painel = ok(suprido.get(reverse("suprimentos:suprimentos_list")), "painel do suprido")
    assert reverse("suprimentos:suprimento_detail", args=[suprimento.pk]) in painel.content.decode()
    ok(_hub(suprido, suprimento), "hub do suprido")
    ok(suprido.get(reverse("suprimentos:adicionar_despesa_create", args=[suprimento.pk])), "tela de despesa")
    ok(_despesa(suprido, suprimento, valor="150.00"), "despesa 1")
    ok(_despesa(suprido, suprimento, valor="250.00"), "despesa 2")
    assert suprimento.despesas.count() == 2
    ok(suprido.get(reverse("suprimentos:relatorio_prestacao_contas_pdf", args=[suprimento.pk])), "relatório")
    ok(submeter_formulario(suprido, reverse("suprimentos:suprimento_detail", args=[suprimento.pk]),
                           reverse("suprimentos:enviar_prestacao_suprimento_action", args=[suprimento.pk]),
                           {"confirma_fidedignidade": "on", "comprovante_devolucao": pdf_upload("gru.pdf"),
                            "data_devolucao": "2026-02-01"}), "envio da prestação")
    prestacao = _prestacao(suprimento)
    assert prestacao.estado == "enviada"

    # 6. O operador acha a prestação na fila, revisa e aprova.
    fila = ok(operador.get(reverse("suprimentos:revisar_prestacoes_list")), "fila de revisão")
    assert reverse("suprimentos:revisar_prestacao_detail", args=[prestacao.pk]) in fila.content.decode()
    ok(submeter_formulario(operador, reverse("suprimentos:revisar_prestacao_detail", args=[prestacao.pk]),
                           reverse("suprimentos:aprovar_prestacao_suprimento_action", args=[prestacao.pk])),
       "aprovação")
    prestacao.refresh_from_db()
    assert prestacao.estado == "encerrada"
    assert prestacao.encerrado_por == operador.user
    assert _status_suprimento(suprimento) == "ENCERRADO"
    assert DevolucaoProcessual.objects.get(processo=processo).valor_devolvido == Decimal("100.00")
    # O saldo devolvido entra na lista única de valores a receber, já quitado (acerto regular).
    valor = suprimento.valores_a_receber.get()
    assert (valor.motivo, valor.natureza, valor.estado) == ("saldo_suprimento", "acerto_regular", "recebido")
    assert valor.devedor == suprimento.suprido

    # 7. Conferência e contabilização do processo seguem a esteira normal.
    fila = operador.post(reverse("pagamentos:iniciar_conferencia_action"), {"processo_ids": [processo.pk]})
    ok(submeter_formulario(operador, fila["Location"],
                           reverse("pagamentos:aprovar_conferencia_action", args=[processo.pk])), "conferência")
    assert status_de(processo) == EstadoProcesso.PAGO_A_CONTABILIZAR
    fila = contador.post(reverse("pagamentos:iniciar_contabilizacao_action"), {"processo_ids": [processo.pk]})
    ok(submeter_formulario(contador, fila["Location"],
                           reverse("pagamentos:aprovar_contabilizacao_action", args=[processo.pk])), "contabilização")
    assert status_de(processo) == EstadoProcesso.CONTABILIZADO_CONSELHO


# ---------------------------------------------------------------------------
# Etapas isoladas
# ---------------------------------------------------------------------------
@pytest.mark.fluxo_feliz
class TestFluxoFelizSuprimento:
    def test_concessao_cria_processo_a_empenhar(self, operador, suprido):
        assert operador.get(reverse("suprimentos:suprimento_create")).status_code == 200
        resposta = operador.post(reverse("suprimentos:add_suprimento_action"), _dados_concessao(suprido))
        assert resposta.status_code == 302
        suprimento = SuprimentoDeFundos.objects.latest("id")
        assert _status_suprimento(suprimento) == "ABERTO"
        processo = suprimento.processo
        assert processo is not None
        assert processo.tipo_pagamento.tipo_pagamento.upper() == "SUPRIMENTO DE FUNDOS"
        assert processo.forma_pagamento.forma_pagamento == FORMA_PAGAMENTO_SUPRIMENTO
        assert processo.credor == suprido.credor
        assert status_de(processo) == EstadoProcesso.A_EMPENHAR
        assert processo.valor_bruto == Decimal("510.00")  # valor_liquido + taxa_saque
        assert processo.valor_liquido == Decimal("500.00")
        assert processo.detalhamento == "Referente a suprimento de fundos da Fiscalização - mês 1/2026"

    def test_supervisor_tambem_concede(self, personas, suprido):
        resposta = personas["supervisor"].post(reverse("suprimentos:add_suprimento_action"), _dados_concessao(suprido))
        assert resposta.status_code == 302
        assert SuprimentoDeFundos.objects.count() == 1

    def test_concessao_reutiliza_catalogos_existentes(self, operador, suprido, builder):
        """Tipo e forma de pagamento já cadastrados (setup_headstart) são reaproveitados, sem duplicatas."""
        tipo = builder.tipo_pagamento("SUPRIMENTO DE FUNDOS")
        forma = builder.forma_pagamento(FORMA_PAGAMENTO_SUPRIMENTO)

        operador.post(reverse("suprimentos:add_suprimento_action"), _dados_concessao(suprido))
        operador.post(reverse("suprimentos:add_suprimento_action"), _dados_concessao(suprido))

        processos = [s.processo for s in SuprimentoDeFundos.objects.all()]
        assert len(processos) == 2
        assert {p.tipo_pagamento_id for p in processos} == {tipo.pk}
        assert {p.forma_pagamento_id for p in processos} == {forma.pk}
        assert TiposDePagamento.objects.filter(tipo_pagamento__iexact="SUPRIMENTO DE FUNDOS").count() == 1
        assert FormasDePagamento.objects.filter(forma_pagamento__iexact=FORMA_PAGAMENTO_SUPRIMENTO).count() == 1

    def test_falha_ao_criar_processo_nao_deixa_suprimento_orfao(self, operador, suprido, monkeypatch):
        from apps.suprimentos.views.cadastro import actions

        def falha(*args, **kwargs):
            raise DatabaseError("falha simulada")

        monkeypatch.setattr(actions, "criar_processo_para_suprimento", falha)
        resposta = operador.post(reverse("suprimentos:add_suprimento_action"), _dados_concessao(suprido))

        assert resposta.status_code == 302
        assert not SuprimentoDeFundos.objects.exists()
        assert not Processo.objects.exists()

    def test_liquidacao_do_suprimento_dispensa_nota_fiscal(self, novo_suprimento, operador):
        """Adiantamento: liquida-se pela concessão; as notas vêm na prestação de contas."""
        suprimento = novo_suprimento(estado=EstadoProcesso.AGUARDANDO_LIQUIDACAO)
        suprimento.processo.transicionar("avancar_para_pagamento", operador.user)
        assert status_de(suprimento.processo) == EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO

    def test_liquidacao_de_outros_tipos_continua_exigindo_nota(self, builder, operador):
        processo = builder.criar(EstadoProcesso.AGUARDANDO_LIQUIDACAO)
        with pytest.raises(TransicaoBloqueada, match="documento fiscal"):
            processo.transicionar("avancar_para_pagamento", operador.user)

    def test_suprido_lanca_despesa_com_processo_ja_pago(self, novo_suprimento, suprido):
        suprimento = novo_suprimento()
        assert _despesa(suprido, suprimento).status_code == 302
        assert DespesaSuprimento.objects.filter(suprimento=suprimento).count() == 1

    def test_envio_sem_saldo_remanescente(self, novo_suprimento, suprido):
        suprimento = novo_suprimento(valor="200.00", taxa="0")
        _despesa(suprido, suprimento, valor="200.00")
        _enviar(suprido, suprimento)
        assert _prestacao(suprimento).estado == "enviada"

    def test_aprovacao_encerra_suprimento_e_libera_conferencia(self, novo_suprimento, suprido, operador):
        suprimento = novo_suprimento(valor="500.00", taxa="0")
        _despesa(suprido, suprimento, valor="200.00")
        _enviar(suprido, suprimento, comprovante_devolucao=pdf_upload("gru.pdf"), data_devolucao="2026-02-01")
        prestacao = _prestacao(suprimento)
        assert prestacao.estado == "enviada"

        assert operador.get(reverse("suprimentos:revisar_prestacoes_list")).status_code == 200
        assert operador.get(reverse("suprimentos:revisar_prestacao_detail", args=[prestacao.pk])).status_code == 200
        resposta = _aprovar(operador, prestacao)

        prestacao.refresh_from_db()
        assert prestacao.estado == "encerrada"
        assert _status_suprimento(suprimento) == "ENCERRADO"
        assert status_de(suprimento.processo) == EstadoProcesso.PAGO_EM_CONFERENCIA
        devolucao = DevolucaoProcessual.objects.get(processo=suprimento.processo)
        assert devolucao.valor_devolvido == Decimal("300.00")  # saldo remanescente
        assert resposta.status_code == 302
        # Contabilidade e Conselho conferem pelo processo: relatório da prestação e cada comprovante.
        tipos = set(suprimento.processo.documentos.values_list("tipo__tipo_documento", flat=True))
        assert {"RELATÓRIO DE PRESTAÇÃO DE CONTAS DO SUPRIMENTO", "COMPROVANTE DE DESPESA DO SUPRIMENTO"} <= tipos
        suprimento.processo.transicionar("conferir", operador.user)
        assert status_de(suprimento.processo) == EstadoProcesso.PAGO_A_CONTABILIZAR

    def test_hub_abre_para_suprido_e_backoffice(self, novo_suprimento, personas, suprido):
        suprimento = novo_suprimento()
        for persona in (suprido, personas["operador"], personas["supervisor"]):
            assert _hub(persona, suprimento).status_code == 200

    def test_hub_nao_aponta_get_para_rota_so_post(self, novo_suprimento, operador):
        """Cancelar e devolução eram links <a> para actions POST (HTTP 405 ao clicar)."""
        suprimento = novo_suprimento()
        pagina = _hub(operador, suprimento).content.decode()
        assert reverse("suprimentos:cancelar_suprimento_spoke", args=[suprimento.pk]) in pagina
        assert f'href="{reverse("suprimentos:cancelar_suprimento_action", args=[suprimento.pk])}"' not in pagina
        assert f'{reverse("valores_receber:novo")}?processo={suprimento.processo.pk}&suprimento={suprimento.pk}' in pagina

    def test_hub_mostra_a_cada_papel_so_os_seus_comandos(self, novo_suprimento, operador, suprido):
        suprimento = novo_suprimento()
        do_suprido = _hub(suprido, suprimento).content.decode()
        assert reverse("suprimentos:adicionar_despesa_create", args=[suprimento.pk]) in do_suprido
        assert reverse("suprimentos:enviar_prestacao_suprimento_action", args=[suprimento.pk]) in do_suprido
        assert reverse("suprimentos:cancelar_suprimento_spoke", args=[suprimento.pk]) not in do_suprido
        do_operador = _hub(operador, suprimento).content.decode()
        assert reverse("suprimentos:enviar_prestacao_suprimento_action", args=[suprimento.pk]) not in do_operador
        assert reverse("suprimentos:adicionar_despesa_create", args=[suprimento.pk]) not in do_operador

    def test_fila_de_revisao_tem_link_no_menu(self, operador):
        pagina = operador.get(reverse("suprimentos:suprimentos_list")).content.decode()
        assert reverse("suprimentos:revisar_prestacoes_list") in pagina

    def test_painel_do_suprido_lista_so_os_seus(self, novo_suprimento, suprido, builder, operador):
        meu = novo_suprimento()
        alheio = novo_suprimento(credor=builder.credor(tipo="PF"))
        pagina = suprido.get(reverse("suprimentos:suprimentos_list")).content.decode()
        assert reverse("suprimentos:suprimento_detail", args=[meu.pk]) in pagina
        assert reverse("suprimentos:suprimento_detail", args=[alheio.pk]) not in pagina
        assert reverse("suprimentos:suprimento_create") not in pagina
        todos = operador.get(reverse("suprimentos:suprimentos_list")).content.decode()
        assert reverse("suprimentos:suprimento_detail", args=[alheio.pk]) in todos


# ---------------------------------------------------------------------------
# Exceções do fluxo
# ---------------------------------------------------------------------------
@pytest.mark.excecao
class TestExcecoesSuprimento:
    def test_saldo_remanescente_exige_comprovante_de_devolucao(self, novo_suprimento, suprido):
        suprimento = novo_suprimento(valor="500.00", taxa="0")
        _despesa(suprido, suprimento, valor="100.00")
        resposta = _enviar(suprido, suprimento)
        prestacao = PrestacaoContasSuprimento.objects.filter(suprimento=suprimento).first()
        assert prestacao is None or prestacao.estado == "aberta"
        assert resposta.status_code < 500

    def test_envio_exige_termo_de_fidedignidade(self, novo_suprimento, suprido):
        suprimento = novo_suprimento(valor="100.00", taxa="0")
        _despesa(suprido, suprimento, valor="100.00")
        suprido.post(reverse("suprimentos:enviar_prestacao_suprimento_action", args=[suprimento.pk]), {})
        prestacao = PrestacaoContasSuprimento.objects.filter(suprimento=suprimento).first()
        assert prestacao is None or prestacao.estado == "aberta"

    def test_despesa_bloqueada_apos_envio_da_prestacao(self, novo_suprimento, suprido):
        """suprimento_fundos.md §3: despesas só enquanto a prestação estiver ABERTA."""
        suprimento = novo_suprimento(valor="100.00", taxa="0")
        _despesa(suprido, suprimento, valor="100.00")
        _enviar(suprido, suprimento)
        resposta = _despesa(suprido, suprimento, valor="50.00")
        assert DespesaSuprimento.objects.filter(suprimento=suprimento).count() == 1
        assert resposta.status_code == 302
        tela = suprido.get(reverse("suprimentos:adicionar_despesa_create", args=[suprimento.pk]))
        assert reverse("suprimentos:adicionar_despesa_action", args=[suprimento.pk]) not in tela.content.decode()

    def test_despesa_bloqueada_apos_encerramento(self, novo_suprimento, suprido, operador):
        suprimento = novo_suprimento(valor="100.00", taxa="0")
        _despesa(suprido, suprimento, valor="100.00")
        _enviar(suprido, suprimento)
        _aprovar(operador, _prestacao(suprimento))
        assert _status_suprimento(suprimento) == "ENCERRADO"
        _despesa(suprido, suprimento, valor="10.00")
        assert DespesaSuprimento.objects.filter(suprimento=suprimento).count() == 1
        with pytest.raises(ValidationError):  # selo do processo pago vale depois do encerramento
            DespesaSuprimento.objects.create(
                suprimento=suprimento, data=date(2026, 1, 10), estabelecimento="X", detalhamento="Y",
                nota_fiscal="1", valor=Decimal("10.00"), arquivo=pdf_upload(),
            )

    def test_aprovacao_de_prestacao_nao_enviada_e_recusada(self, novo_suprimento, operador):
        from apps.suprimentos.services.prestacao import (
            obter_ou_criar_prestacao_suprimento,
        )

        suprimento = novo_suprimento()
        prestacao = obter_ou_criar_prestacao_suprimento(suprimento)
        resposta = _aprovar(operador, prestacao)
        prestacao.refresh_from_db()
        assert prestacao.estado == "aberta"
        assert resposta.status_code < 500

    def test_aprovacao_antes_do_pagamento_e_recusada(self, novo_suprimento, suprido, operador):
        """Sem o crédito no cartão não há o que prestar contas; o processo não pula a autorização."""
        suprimento = novo_suprimento(valor="100.00", taxa="0", estado=EstadoProcesso.A_PAGAR_AUTORIZADO)
        _despesa(suprido, suprimento, valor="100.00")
        _enviar(suprido, suprimento)
        resposta = _aprovar(operador, _prestacao(suprimento))
        assert _prestacao(suprimento).estado == "enviada"
        assert _status_suprimento(suprimento) == "ABERTO"
        assert status_de(suprimento.processo) == EstadoProcesso.A_PAGAR_AUTORIZADO
        assert any("ainda não foi pago" in m for m in mensagens(operador.get(resposta["Location"])))

    def test_conferencia_espera_a_prestacao(self, novo_suprimento, operador):
        suprimento = novo_suprimento()
        with pytest.raises(TransicaoBloqueada, match="prestação de contas"):
            suprimento.processo.transicionar("conferir", operador.user)
        assert status_de(suprimento.processo) == EstadoProcesso.PAGO_EM_CONFERENCIA

    def test_periodo_invertido_e_recusado(self, operador, suprido):
        resposta = operador.post(reverse("suprimentos:add_suprimento_action"), _dados_concessao(
            suprido, inicio_periodo="2026-02-01", fim_periodo="2026-01-01"))
        assert resposta.status_code < 500
        assert not SuprimentoDeFundos.objects.exists()

    def test_selo_de_dominio_bloqueia_suprimento_em_processo_pago(self, novo_suprimento):
        suprimento = novo_suprimento()
        suprimento.valor_liquido = Decimal("999.00")
        with pytest.raises(ValidationError):
            suprimento.save()


# ---------------------------------------------------------------------------
# Quem não pode
# ---------------------------------------------------------------------------
@pytest.mark.excecao
class TestQuemNaoPodeAgir:
    @pytest.mark.parametrize("papel", SEM_PAPEL_NO_SUPRIMENTO)
    def test_grupos_sem_papel_nao_abrem_nenhuma_tela(self, novo_suprimento, suprido, personas, papel):
        suprimento = novo_suprimento()
        _despesa(suprido, suprimento, valor="500.00")
        _enviar(suprido, suprimento)
        prestacao = _prestacao(suprimento)
        persona = personas[papel]
        telas = [
            reverse("suprimentos:suprimentos_list"),
            reverse("suprimentos:suprimento_create"),
            reverse("suprimentos:suprimento_detail", args=[suprimento.pk]),
            reverse("suprimentos:cancelar_suprimento_spoke", args=[suprimento.pk]),
            reverse("suprimentos:adicionar_despesa_create", args=[suprimento.pk]),
            reverse("suprimentos:revisar_prestacoes_list"),
            reverse("suprimentos:revisar_prestacao_detail", args=[prestacao.pk]),
            reverse("suprimentos:relatorio_prestacao_contas_pdf", args=[suprimento.pk]),
        ]
        assert {url: persona.get(url).status_code for url in telas} == {url: 403 for url in telas}

    @pytest.mark.parametrize("papel", SEM_PAPEL_NO_SUPRIMENTO)
    def test_grupos_sem_papel_nao_executam_acoes(self, novo_suprimento, suprido, personas, papel):
        suprimento = novo_suprimento()
        _despesa(suprido, suprimento, valor="500.00")
        _enviar(suprido, suprimento)
        prestacao = _prestacao(suprimento)
        persona = personas[papel]
        assert persona.post(reverse("suprimentos:add_suprimento_action"), _dados_concessao(suprido)).status_code == 403
        assert _despesa(persona, suprimento).status_code == 403
        assert _enviar(persona, suprimento).status_code == 403
        assert _aprovar(persona, prestacao).status_code == 403
        assert persona.post(reverse("suprimentos:cancelar_suprimento_action", args=[suprimento.pk]),
                            {"justificativa": "x"}).status_code == 403
        assert SuprimentoDeFundos.objects.count() == 1
        assert _prestacao(suprimento).estado == "enviada"
        assert _status_suprimento(suprimento) == "ABERTO"

    def test_suprido_nao_concede_nao_aprova_nem_cancela(self, novo_suprimento, suprido):
        suprimento = novo_suprimento()
        _despesa(suprido, suprimento, valor="500.00")
        _enviar(suprido, suprimento)
        prestacao = _prestacao(suprimento)
        assert suprido.get(reverse("suprimentos:suprimento_create")).status_code == 403
        assert suprido.post(reverse("suprimentos:add_suprimento_action"), _dados_concessao(suprido)).status_code == 403
        assert suprido.get(reverse("suprimentos:revisar_prestacoes_list")).status_code == 403
        assert _aprovar(suprido, prestacao).status_code == 403
        assert suprido.post(reverse("suprimentos:cancelar_suprimento_action", args=[suprimento.pk]),
                            {"justificativa": "x"}).status_code == 403
        assert _prestacao(suprimento).estado == "enviada"

    def test_suprido_cai_no_proprio_painel_depois_do_login(self, novo_suprimento, suprido, personas):
        """BUG-070: LOGIN_REDIRECT_URL levava o suprido à home de processos (403)."""
        from django.conf import settings

        suprimento = novo_suprimento()
        resposta = suprido.get(settings.LOGIN_REDIRECT_URL, follow=True)
        assert resposta.status_code == 200
        assert resposta.redirect_chain[-1][0] == reverse("suprimentos:suprimentos_list")
        assert reverse("suprimentos:suprimento_detail", args=[suprimento.pk]) in resposta.content.decode()
        # Quem não tem outro papel cai em "Minhas diárias": qualquer funcionário solicita diária.
        sem_papel = personas["sem_permissao"].get(settings.LOGIN_REDIRECT_URL)
        assert sem_papel.status_code == 302
        assert sem_papel.url == reverse("verbas_indenizatorias:minhas_diarias_list")
        assert personas["operador"].get(settings.LOGIN_REDIRECT_URL).status_code == 200

    def test_outro_suprido_nao_ve_nem_lanca_no_suprimento_alheio(self, novo_suprimento, persona_factory, builder):
        intruso = persona_factory("intruso", perms=PERMS_SUPRIDO)
        builder.credor(usuario=intruso.user, tipo="PF")
        suprimento = novo_suprimento()
        assert _hub(intruso, suprimento).status_code == 403
        assert intruso.get(reverse("suprimentos:adicionar_despesa_create", args=[suprimento.pk])).status_code == 403
        assert intruso.get(reverse("suprimentos:relatorio_prestacao_contas_pdf", args=[suprimento.pk])).status_code == 403
        assert _despesa(intruso, suprimento).status_code == 403
        assert _enviar(intruso, suprimento).status_code == 403
        assert not DespesaSuprimento.objects.exists()

    def test_operador_que_e_o_suprido_nao_aprova_a_propria_prestacao(self, novo_suprimento, persona_factory, builder):
        """Segregação de funções: quem presta contas não as aprova, mesmo sendo do backoffice."""
        operador_suprido = persona_factory("op_supr", grupos=["FUNCIONARIO(A) CONTAS A PAGAR"], perms=PERMS_SUPRIDO)
        credor = builder.credor(usuario=operador_suprido.user, tipo="PF")
        suprimento = novo_suprimento(valor="100.00", taxa="0", credor=credor)
        _despesa(operador_suprido, suprimento, valor="100.00")
        _enviar(operador_suprido, suprimento)
        prestacao = _prestacao(suprimento)
        tela = operador_suprido.get(reverse("suprimentos:revisar_prestacao_detail", args=[prestacao.pk]))
        assert reverse("suprimentos:aprovar_prestacao_suprimento_action", args=[prestacao.pk]) not in tela.content.decode()
        assert _aprovar(operador_suprido, prestacao).status_code == 403
        assert _prestacao(suprimento).estado == "enviada"


# ---------------------------------------------------------------------------
# Cancelamento
# ---------------------------------------------------------------------------
@pytest.mark.excecao
class TestCancelamentoSuprimento:
    def _cancelar(self, persona, suprimento, **dados):
        return persona.post(reverse("suprimentos:cancelar_suprimento_action", args=[suprimento.pk]), dados)

    def test_spoke_de_cancelamento_abre(self, novo_suprimento, operador):
        suprimento = novo_suprimento()
        assert operador.get(reverse("suprimentos:cancelar_suprimento_spoke", args=[suprimento.pk])).status_code == 200

    def test_cancelamento_de_suprimento_antes_do_pagamento(self, novo_suprimento, operador):
        suprimento = novo_suprimento(estado=EstadoProcesso.A_EMPENHAR)
        self._cancelar(operador, suprimento, justificativa="Concessão em duplicidade")
        assert _status_suprimento(suprimento) == EstadoProcesso.CANCELADO_ANULADO.label
        assert status_de(suprimento.processo) == EstadoProcesso.CANCELADO_ANULADO
        assert CancelamentoProcessual.objects.get(suprimento=suprimento).tipo == CancelamentoProcessual.TIPO_SUPRIMENTO

    def test_cancelamento_exige_justificativa(self, novo_suprimento, operador):
        suprimento = novo_suprimento(estado=EstadoProcesso.A_EMPENHAR)
        resposta = self._cancelar(operador, suprimento, justificativa="")
        assert _status_suprimento(suprimento) == "ABERTO"
        assert resposta.status_code < 500

    def test_suprimento_ja_creditado_sem_devolucao_e_recusado(self, novo_suprimento, operador):
        """O numerário já saiu (processo pago): cancelar exige a devolução, mesmo com a prestação aberta."""
        suprimento = novo_suprimento()
        resposta = self._cancelar(operador, suprimento, justificativa="Erro")
        assert _status_suprimento(suprimento) == "ABERTO"
        assert status_de(suprimento.processo) == EstadoProcesso.PAGO_EM_CONFERENCIA
        assert resposta.status_code < 500
        spoke = operador.get(reverse("suprimentos:cancelar_suprimento_spoke", args=[suprimento.pk]))
        assert spoke.context["entidade_paga"] is True

    def test_suprimento_creditado_com_devolucao_cancela_atomicamente(self, novo_suprimento, operador):
        suprimento = novo_suprimento()
        self._cancelar(operador, suprimento, justificativa="Erro", valor_devolvido="500,00",
                       data_devolucao="2026-03-01", comprovante_devolucao=pdf_upload("gru.pdf"))
        assert _status_suprimento(suprimento) == EstadoProcesso.CANCELADO_ANULADO.label
        assert status_de(suprimento.processo) == EstadoProcesso.CANCELADO_ANULADO
        assert DevolucaoProcessual.objects.filter(processo=suprimento.processo).exists()

    def test_cancelar_de_novo_nao_quebra(self, novo_suprimento, operador):
        suprimento = novo_suprimento(estado=EstadoProcesso.A_EMPENHAR)
        self._cancelar(operador, suprimento, justificativa="Duplicidade")
        resposta = self._cancelar(operador, suprimento, justificativa="De novo")
        assert resposta.status_code < 500
        assert CancelamentoProcessual.objects.filter(suprimento=suprimento).count() == 1
        hub = _hub(operador, suprimento).content.decode()
        assert reverse("suprimentos:cancelar_suprimento_spoke", args=[suprimento.pk]) not in hub

    def test_suprimento_cancelado_nao_aceita_despesa(self, novo_suprimento, operador, suprido):
        suprimento = novo_suprimento(estado=EstadoProcesso.A_EMPENHAR)
        self._cancelar(operador, suprimento, justificativa="Duplicidade")
        _despesa(suprido, suprimento)
        assert not DespesaSuprimento.objects.exists()


# ---------------------------------------------------------------------------
# Avisos na concessão (Manual de Procedimentos do CRECI-SC; decisão de 08/12/2026: só avisar). Cada aviso só
# vale ligado na configuração da instalação; a tela mostra e pede confirmação para seguir.
# ---------------------------------------------------------------------------
CRECI_SC = {
    "SUPRIMENTOS_LIMITE_POR_CONCESSAO": "12500.00",
    "SUPRIMENTOS_MAXIMO_ABERTOS_POR_SUPRIDO": "2",
    "SUPRIMENTOS_PRAZO_MAXIMO_APLICACAO_DIAS": "30",
    "SUPRIMENTOS_AVISA_SUPRIDO_PENDENTE": True,
}


def _conceder(operador, suprido, **extra):
    return operador.post(reverse("suprimentos:add_suprimento_action"), _dados_concessao(suprido, **extra))


@pytest.fixture
def creci_sc(settings):
    for chave, valor in CRECI_SC.items():
        setattr(settings, chave, valor)


def test_desligado_por_padrao_concede_sem_perguntar(operador, suprido):
    resposta = _conceder(operador, suprido, valor_liquido="50000.00", fim_periodo="2026-03-31")
    assert resposta.status_code == 302
    assert SuprimentoDeFundos.objects.count() == 1


def test_teto_e_prazo_avisam_e_so_concede_com_confirmacao(creci_sc, operador, suprido):
    resposta = _conceder(operador, suprido, valor_liquido="13000.00", fim_periodo="2026-02-15")
    assert resposta.status_code == 200
    tela = resposta.content.decode()
    assert "Valor acima do teto por concessão (R$ 12.500,00)." in tela
    assert "Período de aplicação de 45 dias, acima do máximo de 30 dias." in tela
    assert 'name="confirmar_avisos"' in tela
    assert not SuprimentoDeFundos.objects.exists()

    resposta = _conceder(operador, suprido, valor_liquido="13000.00", fim_periodo="2026-02-15", confirmar_avisos="1")
    assert resposta.status_code == 302
    assert SuprimentoDeFundos.objects.count() == 1
    # "Estou ciente" fica gravado no suprimento e no processo (painel de risco do Conselho Fiscal).
    from commons.workflow.models import AvisoReconhecido

    suprimento = SuprimentoDeFundos.objects.get()
    assert AvisoReconhecido.do_objeto(suprimento).count() == 2
    assert AvisoReconhecido.do_objeto(suprimento.processo).filter(codigo="suprimento_concessao").count() == 2


def test_dentro_das_regras_nao_pergunta(creci_sc, operador, suprido):
    assert _conceder(operador, suprido).status_code == 302  # 500,00 de 01 a 31/01


def test_suprido_com_dois_abertos_e_prestacao_pendente(creci_sc, operador, suprido, novo_suprimento):
    novo_suprimento()
    pendente = novo_suprimento()  # período 01 a 31/01/2026, já terminado e sem prestação enviada
    tela = _conceder(operador, suprido, inicio_periodo="2026-03-01", fim_periodo="2026-03-30").content.decode()
    assert "já é responsável por 2 suprimento(s) em aberto (máximo de 2)" in tela
    assert f"prestação do suprimento #{pendente.pk} pendente" in tela


def test_suprido_em_diligencia(creci_sc, operador, suprido, novo_suprimento):
    s = novo_suprimento()
    prestacao = PrestacaoContasSuprimento.objects.create(suprimento=s, motivo_devolucao="Nota ilegível")
    avisos = avisos_da_concessao({"suprido": suprido.credor}, hoje=date(2026, 1, 10))
    assert avisos == [f"O suprido tem a prestação do suprimento #{s.pk} em diligência (devolvida para correção)."]
    assert prestacao.estado == "aberta"


# ---------------------------------------------------------------------------
# Devolução da prestação para correção
# ---------------------------------------------------------------------------
@pytest.mark.excecao
class TestDevolucaoParaCorrecao:
    def _devolver(self, persona, prestacao, motivo="Nota fiscal ilegível"):
        return persona.post(reverse("suprimentos:devolver_prestacao_suprimento_action", args=[prestacao.pk]),
                            {"motivo": motivo})

    def _enviada(self, novo_suprimento, suprido, **kw):
        suprimento = novo_suprimento(valor="500.00", taxa="0", **kw)
        _despesa(suprido, suprimento, valor="200.00")
        _enviar(suprido, suprimento, comprovante_devolucao=pdf_upload("gru.pdf"), data_devolucao="2026-02-01")
        return suprimento, _prestacao(suprimento)

    def test_operador_devolve_e_suprido_corrige_e_reenvia(self, novo_suprimento, suprido, operador):
        suprimento, prestacao = self._enviada(novo_suprimento, suprido)
        tela = operador.get(reverse("suprimentos:revisar_prestacao_detail", args=[prestacao.pk])).content.decode()
        assert reverse("suprimentos:devolver_prestacao_suprimento_action", args=[prestacao.pk]) in tela

        assert self._devolver(operador, prestacao).status_code == 302
        prestacao.refresh_from_db()
        assert prestacao.estado == "aberta"
        assert prestacao.motivo_devolucao == "Nota fiscal ilegível"
        assert prestacao.devolvido_por == operador.user
        assert prestacao.termo_fidedignidade_assinado is False

        hub = _hub(suprido, suprimento).content.decode()
        assert "Nota fiscal ilegível" in hub
        assert reverse("suprimentos:enviar_prestacao_suprimento_action", args=[suprimento.pk]) in hub

        # Depois do envio o suprido não lança nem altera despesas (regra de 08/12/2026): só acrescenta.
        assert reverse("suprimentos:adicionar_despesa_create", args=[suprimento.pk]) not in hub
        _despesa(suprido, suprimento, valor="100.00")
        assert suprimento.despesas.count() == 1
        _enviar(suprido, suprimento, documento_correcao=pdf_upload("nf_legivel.pdf"))
        prestacao.refresh_from_db()
        assert prestacao.estado == "enviada"
        (anexo,) = prestacao.anexos_correcao.all()
        assert anexo.tipo == "documento_correcao"

        _aprovar(operador, prestacao)
        assert _status_suprimento(suprimento) == "ENCERRADO"
        assert DevolucaoProcessual.objects.get(processo=suprimento.processo).valor_devolvido == Decimal("300.00")

    def test_glosa_aumenta_o_valor_a_recolher_e_pede_comprovante_complementar(
            self, novo_suprimento, suprido, operador):
        """Correção com devolução de valores: o analista glosa, a aprovação trava até o suprido anexar o
        comprovante complementar no reenvio, e cada comprovante vira uma devolução no processo."""
        suprimento, prestacao = self._enviada(novo_suprimento, suprido)
        despesa = suprimento.despesas.get()
        url_glosa = reverse("suprimentos:glosar_despesa_action", args=[prestacao.pk, despesa.pk])
        tela = operador.get(reverse("suprimentos:revisar_prestacao_detail", args=[prestacao.pk])).content.decode()
        assert url_glosa in tela
        assert suprido.post(url_glosa, {"motivo_glosa": "x"}).status_code == 403  # o suprido não glosa

        operador.post(url_glosa, {"motivo_glosa": "Bem permanente: vedado no suprimento"})
        despesa.refresh_from_db()
        assert despesa.glosada and suprimento.valor_gasto == 0 and suprimento.saldo_remanescente == Decimal("500.00")
        prestacao.refresh_from_db()
        assert prestacao.valor_a_comprovar == Decimal("200.00")
        _aprovar(operador, prestacao)
        prestacao.refresh_from_db()
        assert prestacao.estado == "enviada"  # falta comprovar a devolução da glosa

        self._devolver(operador, prestacao, motivo="NF 123 glosada: recolher R$ 200,00 e anexar o comprovante")
        assert "R$ 200,00" in _hub(suprido, suprimento).content.decode() or "200.00" in _hub(
            suprido, suprimento).content.decode()
        _enviar(suprido, suprimento)  # sem o complementar: a guarda recusa
        prestacao.refresh_from_db()
        assert prestacao.estado == "aberta"
        _enviar(suprido, suprimento, comprovante_devolucao=pdf_upload("gru_complementar.pdf"),
                data_devolucao="2026-02-10")
        prestacao.refresh_from_db()
        assert prestacao.estado == "enviada" and prestacao.valor_a_comprovar == 0

        _aprovar(operador, prestacao)
        assert _status_suprimento(suprimento) == "ENCERRADO"
        valores = sorted(d.valor_devolvido for d in DevolucaoProcessual.objects.filter(processo=suprimento.processo))
        assert valores == [Decimal("200.00"), Decimal("300.00")]

    def test_glosa_desfeita_e_so_durante_a_revisao(self, novo_suprimento, suprido, operador):
        suprimento, prestacao = self._enviada(novo_suprimento, suprido)
        despesa = suprimento.despesas.get()
        url_glosa = reverse("suprimentos:glosar_despesa_action", args=[prestacao.pk, despesa.pk])
        operador.post(url_glosa, {"motivo_glosa": "  "})  # sem motivo
        despesa.refresh_from_db()
        assert not despesa.glosada
        operador.post(url_glosa, {"motivo_glosa": "Fora do período"})
        operador.post(url_glosa, {"desfazer": "1"})
        despesa.refresh_from_db()
        assert not despesa.glosada and despesa.motivo_glosa == ""
        self._devolver(operador, prestacao)
        operador.post(url_glosa, {"motivo_glosa": "Fora do período"})  # devolvida: está com o suprido
        despesa.refresh_from_db()
        assert not despesa.glosada

    def test_devolucao_exige_motivo(self, novo_suprimento, suprido, operador):
        _, prestacao = self._enviada(novo_suprimento, suprido)
        resposta = self._devolver(operador, prestacao, motivo="  ")
        assert resposta.status_code < 500
        prestacao.refresh_from_db()
        assert prestacao.estado == "enviada"

    def test_so_prestacao_enviada_e_devolvida(self, novo_suprimento, operador):
        from apps.suprimentos.services.prestacao import (
            obter_ou_criar_prestacao_suprimento,
        )

        prestacao = obter_ou_criar_prestacao_suprimento(novo_suprimento())
        self._devolver(operador, prestacao)
        prestacao.refresh_from_db()
        assert prestacao.motivo_devolucao == ""

    @pytest.mark.parametrize("papel", SEM_PAPEL_NO_SUPRIMENTO)
    def test_grupos_sem_papel_nao_devolvem(self, novo_suprimento, suprido, personas, papel):
        _, prestacao = self._enviada(novo_suprimento, suprido)
        assert self._devolver(personas[papel], prestacao).status_code == 403
        assert self._devolver(suprido, prestacao).status_code == 403
        prestacao.refresh_from_db()
        assert prestacao.estado == "enviada"

    def test_operador_que_e_o_suprido_nao_devolve_a_propria(self, novo_suprimento, persona_factory, builder):
        operador_suprido = persona_factory("op_supr", grupos=["FUNCIONARIO(A) CONTAS A PAGAR"], perms=PERMS_SUPRIDO)
        credor = builder.credor(usuario=operador_suprido.user, tipo="PF")
        _, prestacao = self._enviada(novo_suprimento, operador_suprido, credor=credor)
        assert self._devolver(operador_suprido, prestacao).status_code == 403


def test_revisao_avisa_cpf_e_valor_acima_do_limite_sem_bloquear(novo_suprimento, suprido, operador, settings):
    """Decisão de 08/12/2026 ("analista decide, sistema avisa"): limite por despesa vem da instalação."""
    settings.SUPRIMENTOS_LIMITE_POR_DESPESA = "150.00"
    suprimento = novo_suprimento(valor="500.00", taxa="0")
    _despesa(suprido, suprimento, valor="200.00")
    despesa = suprimento.despesas.get()
    despesa.cnpj_cpf = "787.789.328-07"
    despesa.save()
    _enviar(suprido, suprimento, comprovante_devolucao=pdf_upload("gru.pdf"), data_devolucao="2026-02-01")
    prestacao = _prestacao(suprimento)

    tela = operador.get(reverse("suprimentos:revisar_prestacao_detail", args=[prestacao.pk])).content.decode()
    assert "Estabelecimento identificado por CPF" in tela
    assert "Valor acima do limite por despesa (R$ 150,00)." in tela
    _aprovar(operador, prestacao)
    assert _status_suprimento(suprimento) == "ENCERRADO"


def test_sem_limite_configurado_nao_ha_aviso_de_valor(novo_suprimento, suprido, settings):
    settings.SUPRIMENTOS_LIMITE_POR_DESPESA = ""
    suprimento = novo_suprimento(valor="5000.00", taxa="0")
    _despesa(suprido, suprimento, valor="4000.00")
    assert suprimento.despesas.get().alertas_revisao == []


@pytest.mark.parametrize(("data", "aviso"), [
    ("2026-01-01", "Data anterior ao recebimento do numerário/início da aplicação (02/01/2026)."),
    ("2026-02-03", "Data posterior ao fim do período de aplicação (31/01/2026)."),
])
def test_revisao_avisa_nota_fora_do_periodo_de_aplicacao(novo_suprimento, suprido, operador, data, aviso):
    """Manual do suprimento (CRECI-SC, regra geral): a nota não pode ser anterior ao recebimento do numerário
    nem posterior ao fim da aplicação. O sistema avisa; o analista decide."""
    suprimento = novo_suprimento(valor="500.00", taxa="0")
    suprido.post(reverse("suprimentos:adicionar_despesa_action", args=[suprimento.pk]), {
        "data": data, "estabelecimento": "Papelaria Central", "nota_fiscal": "123",
        "detalhamento": "Material de expediente", "valor": "200.00", "arquivo": pdf_upload("nf.pdf"),
    })
    assert suprimento.despesas.get().alertas_revisao == [aviso]
    _enviar(suprido, suprimento, comprovante_devolucao=pdf_upload("gru.pdf"), data_devolucao="2026-02-01")
    tela = operador.get(reverse("suprimentos:revisar_prestacao_detail", args=[_prestacao(suprimento).pk]))
    assert aviso in tela.content.decode()
