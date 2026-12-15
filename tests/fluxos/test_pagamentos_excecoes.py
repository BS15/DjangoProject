"""Desvios previstos na documentação do processo de pagamento.

Fontes: docs/fluxos/pagamentos.md §2–§5, §16–§19; docs/fluxos/cancelamento.md;
docs/arquitetura/domain_knowledge.md (máquina de estados, turnpikes, selo de domínio).

Regra geral verificada em todos os casos: uma operação recusada pela regra de
negócio NÃO altera o status, informa o usuário e NUNCA responde HTTP 500.
"""

import json
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import RequestFactory
from django.urls import reverse

from apps.pagamentos.domain_models import (
    CancelamentoProcessual,
    Contingencia,
    DevolucaoProcessual,
    EstadoProcesso,
    Pendencia,
    ReuniaoConselhoStatus,
    TiposDePendencias,
)
from tests.conftest import (
    avancar,
    mensagens,
    pdf_bytes,
    pdf_upload,
    status_de,
    submeter_formulario,
)

pytestmark = [pytest.mark.excecao, pytest.mark.django_db]

S = EstadoProcesso


@pytest.fixture
def dados_pendencia(db):
    tipo, _ = TiposDePendencias.objects.get_or_create(tipo_pendencia="DOCUMENTAÇÃO INCOMPLETA")
    return {"tipo": tipo.pk, "descricao": "Falta assinatura no documento."}


def _sem_erro_servidor(resposta):
    assert resposta.status_code < 500, f"HTTP {resposta.status_code} (erro de servidor numa recusa prevista)"


# ---------------------------------------------------------------------------
# §2 Devoluções de etapa (recusas)
# ---------------------------------------------------------------------------
class TestRecusas:
    def test_recusa_de_autorizacao_volta_para_pendente_com_pendencia(self, builder, personas, dados_pendencia):
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        resposta = personas["ordenador"].post(
            reverse("pagamentos:recusar_autorizacao_action", args=[processo.pk]), dados_pendencia
        )
        assert status_de(processo) == S.A_PAGAR_PENDENTE_AUTORIZACAO
        assert Pendencia.objects.filter(processo=processo, estado="a_resolver").exists()
        _sem_erro_servidor(resposta)

    def test_desfazer_lancamento_volta_para_autorizado(self, builder, personas):
        processo = builder.em_status(S.LANCADO_AGUARDANDO_COMPROVANTE)
        resposta = personas["operador"].post(reverse("pagamentos:desmarcar_lancamento_action"), {"processo_id": processo.pk})
        assert status_de(processo) == S.A_PAGAR_AUTORIZADO
        _sem_erro_servidor(resposta)

    def test_recusa_de_contabilizacao_na_fila_volta_para_conferencia(self, builder, personas, dados_pendencia):
        processo = builder.em_status(S.PAGO_A_CONTABILIZAR)
        contador = personas["contador"]
        contador.post(reverse("pagamentos:iniciar_contabilizacao_action"), {"processo_ids": [processo.pk]})
        resposta = submeter_formulario(
            contador,
            reverse("pagamentos:contabilizacao_processo_detail", args=[processo.pk]),
            reverse("pagamentos:recusar_contabilizacao_action", args=[processo.pk]),
            dados_pendencia,
        )
        assert status_de(processo) == S.PAGO_EM_CONFERENCIA
        assert processo.pendencias.exists()
        assert resposta["Location"] == reverse("pagamentos:contabilizacao_list")
        _sem_erro_servidor(resposta)

    def test_recusa_de_contabilizacao_rota_direta(self, builder, personas, dados_pendencia):
        processo = builder.em_status(S.PAGO_A_CONTABILIZAR)
        resposta = personas["contador"].post(
            reverse("pagamentos:recusar_contabilizacao_action", args=[processo.pk]), dados_pendencia
        )
        assert status_de(processo) == S.PAGO_EM_CONFERENCIA
        _sem_erro_servidor(resposta)

    def test_recusa_do_conselho_volta_para_contabilizar(self, builder, personas, dados_pendencia):
        processo = builder.em_status(S.CONTABILIZADO_CONSELHO)
        conselheiro = personas["conselheiro"]
        conselheiro.post(
            reverse("pagamentos:iniciar_conselho_reuniao_action", args=[processo.reuniao_conselho_id]),
            {"processo_ids": [processo.pk]},
        )
        resposta = submeter_formulario(
            conselheiro,
            reverse("pagamentos:conselho_processo_detail", args=[processo.pk]),
            reverse("pagamentos:recusar_conselho_action", args=[processo.pk]),
            dados_pendencia,
        )
        assert status_de(processo) == S.PAGO_A_CONTABILIZAR
        _sem_erro_servidor(resposta)

    def test_aprovacao_pela_tela_de_revisao_respeita_a_etapa(self, builder, personas):
        """A tela de revisão não tem mais caminho próprio de aprovação: o antigo POST é ignorado."""
        processo = builder.em_status(S.PAGO_EM_CONFERENCIA)
        contador = personas["contador"]
        contador.post(reverse("pagamentos:contabilizacao_processo_detail", args=[processo.pk]), {"action": "aprovar"})
        assert status_de(processo) == S.PAGO_EM_CONFERENCIA

    def test_recusa_de_autorizacao_pelo_painel(self, builder, personas, dados_pendencia):
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        submeter_formulario(
            personas["ordenador"],
            reverse("pagamentos:painel_autorizacao"),
            reverse("pagamentos:recusar_autorizacao_action", args=[processo.pk]),
            dados_pendencia,
        )
        assert status_de(processo) == S.A_PAGAR_PENDENTE_AUTORIZACAO
        assert processo.pendencias.exists()

    def test_recusa_sem_dados_de_pendencia_nao_altera_status(self, builder, personas):
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        resposta = personas["ordenador"].post(reverse("pagamentos:recusar_autorizacao_action", args=[processo.pk]), {})
        assert status_de(processo) == S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO
        _sem_erro_servidor(resposta)


# ---------------------------------------------------------------------------
# Máquina de estados rígida: uma ação só vale a partir do status de origem
# ---------------------------------------------------------------------------
class TestMaquinaDeEstados:
    @pytest.mark.parametrize("origem", [S.A_EMPENHAR, S.A_PAGAR_AUTORIZADO, S.PAGO_EM_CONFERENCIA])
    def test_envio_para_autorizacao_ignora_processo_fora_da_etapa(self, builder, personas, origem):
        processo = builder.em_status(origem)
        personas["operador"].post(reverse("pagamentos:enviar_para_autorizacao_action"), {"processos_selecionados": [processo.pk]})
        assert status_de(processo) == origem

    def test_autorizacao_ignora_processo_nao_enviado(self, builder, personas):
        processo = builder.em_status(S.A_PAGAR_PENDENTE_AUTORIZACAO)
        personas["ordenador"].post(reverse("pagamentos:autorizar_pagamento_action"), {"processos_selecionados": [processo.pk]})
        assert status_de(processo) == S.A_PAGAR_PENDENTE_AUTORIZACAO

    @pytest.mark.parametrize("origem", [S.ARQUIVADO, S.PAGO_EM_CONFERENCIA, S.A_EMPENHAR])
    def test_recusa_de_autorizacao_so_vale_para_processo_enviado(self, builder, personas, dados_pendencia, origem):
        """Recusa do ordenador não pode 'ressuscitar' um processo pago/arquivado para a fila de autorização."""
        processo = builder.em_status(origem)
        personas["ordenador"].post(reverse("pagamentos:recusar_autorizacao_action", args=[processo.pk]), dados_pendencia)
        assert status_de(processo) == origem

    @pytest.mark.parametrize("origem", [S.A_EMPENHAR, S.A_PAGAR_AUTORIZADO])
    def test_aprovacao_direta_de_contabilizacao_exige_status_a_contabilizar(self, builder, personas, origem):
        processo = builder.em_status(origem)
        personas["contador"].post(reverse("pagamentos:aprovar_contabilizacao_action", args=[processo.pk]))
        assert status_de(processo) == origem

    def test_aprovacao_direta_do_conselho_exige_reuniao_ativa(self, builder, personas):
        """pagamentos.md §16.6: processo somente aceito se vinculado a reunião ativa."""
        processo = builder.em_status(S.CONTABILIZADO_CONSELHO)
        processo.reuniao_conselho = None
        processo.save(update_fields=["reuniao_conselho"])
        personas["conselheiro"].post(reverse("pagamentos:aprovar_conselho_action", args=[processo.pk]))
        assert status_de(processo) == S.CONTABILIZADO_CONSELHO

    def test_aprovacao_direta_do_conselho_exige_status_contabilizado(self, builder, personas):
        processo = builder.em_status(S.A_PAGAR_PENDENTE_AUTORIZACAO)
        personas["conselheiro"].post(reverse("pagamentos:aprovar_conselho_action", args=[processo.pk]))
        assert status_de(processo) == S.A_PAGAR_PENDENTE_AUTORIZACAO

    def test_aprovacao_direta_do_conselho_exige_reuniao_nao_concluida(self, builder, personas):
        """pagamentos.md §16.6: reunião CONCLUÍDA não delibera mais."""
        reuniao = builder.reuniao(numero=42, status=ReuniaoConselhoStatus.CONCLUIDA)
        processo = builder.em_status(S.CONTABILIZADO_CONSELHO, reuniao=reuniao)
        resposta = personas["conselheiro"].post(reverse("pagamentos:aprovar_conselho_action", args=[processo.pk]))
        assert status_de(processo) == S.CONTABILIZADO_CONSELHO
        assert resposta.status_code == 302

    def test_aprovacao_direta_do_conselho_em_reuniao_ativa(self, builder, personas):
        processo = builder.em_status(S.CONTABILIZADO_CONSELHO)
        personas["conselheiro"].post(reverse("pagamentos:aprovar_conselho_action", args=[processo.pk]))
        assert status_de(processo) == S.APROVADO_PENDENTE_ARQUIVAMENTO

    def test_recusa_do_conselho_exige_reuniao_ativa(self, builder, personas, dados_pendencia):
        processo = builder.em_status(S.CONTABILIZADO_CONSELHO)
        processo.reuniao_conselho = None
        processo.save(update_fields=["reuniao_conselho"])
        personas["conselheiro"].post(reverse("pagamentos:recusar_conselho_action", args=[processo.pk]), dados_pendencia)
        assert status_de(processo) == S.CONTABILIZADO_CONSELHO
        assert not processo.pendencias.exists()

    @pytest.mark.parametrize("origem", [S.A_PAGAR_AUTORIZADO, S.ARQUIVADO])
    def test_recusa_de_contabilizacao_exige_status_a_contabilizar(self, builder, personas, dados_pendencia, origem):
        processo = builder.em_status(origem)
        personas["contador"].post(reverse("pagamentos:recusar_contabilizacao_action", args=[processo.pk]), dados_pendencia)
        assert status_de(processo) == origem
        assert not processo.pendencias.exists()

    def test_recusa_de_autorizacao_fora_da_etapa_nao_grava_pendencia(self, builder, personas, dados_pendencia):
        processo = builder.em_status(S.ARQUIVADO)
        resposta = personas["ordenador"].post(
            reverse("pagamentos:recusar_autorizacao_action", args=[processo.pk]), dados_pendencia
        )
        assert not processo.pendencias.exists()
        assert resposta.status_code == 302

    def test_pauta_de_reuniao_concluida_nao_aceita_processos(self, builder, personas):
        reuniao = builder.reuniao(numero=43, status=ReuniaoConselhoStatus.CONCLUIDA)
        processo = builder.em_status(S.CONTABILIZADO_CONSELHO, reuniao=builder.reuniao(numero=44))
        personas["conselheiro"].post(
            reverse("pagamentos:montar_pauta_reuniao_action", args=[reuniao.pk]), {"processos_selecionados": [processo.pk]}
        )
        processo.refresh_from_db()
        assert processo.reuniao_conselho_id != reuniao.pk

    def test_pauta_aceita_contabilizados_e_ignora_ids_invalidos(self, builder, personas):
        reuniao = builder.reuniao(numero=45)
        processo = builder.em_status(S.CONTABILIZADO_CONSELHO, reuniao=builder.reuniao(numero=46))
        resposta = personas["conselheiro"].post(
            reverse("pagamentos:montar_pauta_reuniao_action", args=[reuniao.pk]),
            {"processos_selecionados": [processo.pk, "abc"]},
        )
        processo.refresh_from_db()
        assert processo.reuniao_conselho_id == reuniao.pk
        _sem_erro_servidor(resposta)

    @pytest.mark.parametrize("origem", [S.A_PAGAR_AUTORIZADO, S.PAGO_A_CONTABILIZAR, S.ARQUIVADO])
    def test_registro_de_empenho_ignora_processo_fora_da_etapa(self, builder, personas, origem):
        processo = builder.em_status(origem)
        empenhos_antes = processo.documentos_orcamentarios.count()
        resposta = personas["operador"].post(
            reverse("pagamentos:registrar_empenho_action"),
            {"processo_id": processo.pk, "n_nota_empenho": "2026NE000999",
             "data_empenho": "2026-01-10", "ano_exercicio": "2026"},
            follow=True,
        )
        assert status_de(processo) == origem
        assert processo.documentos_orcamentarios.count() == empenhos_antes
        assert any("não permitida" in m for m in mensagens(resposta))

    def test_conferencia_ignora_processo_fora_da_etapa(self, builder, personas):
        processo = builder.em_status(S.A_PAGAR_AUTORIZADO)
        resposta = personas["operador"].post(reverse("pagamentos:iniciar_conferencia_action"), {"processo_ids": [processo.pk]})
        assert resposta.status_code == 302
        assert "conferencia" in resposta["Location"] and str(processo.pk) not in resposta["Location"].split("/")[-3:]

    def test_pauta_do_conselho_aceita_somente_processos_contabilizados(self, builder, personas):
        """pagamentos.md §16.2: pauta associa processos CONTABILIZADO..."""
        reuniao = builder.reuniao(numero=40)
        processo = builder.em_status(S.A_EMPENHAR)
        personas["conselheiro"].post(
            reverse("pagamentos:montar_pauta_reuniao_action", args=[reuniao.pk]), {"processos_selecionados": [processo.pk]}
        )
        processo.refresh_from_db()
        assert processo.reuniao_conselho_id is None

    def test_reuniao_concluida_nao_inicia_analise(self, builder, personas):
        reuniao = builder.reuniao(numero=41, status=ReuniaoConselhoStatus.CONCLUIDA)
        processo = builder.em_status(S.CONTABILIZADO_CONSELHO, reuniao=reuniao)
        resposta = personas["conselheiro"].post(
            reverse("pagamentos:iniciar_conselho_reuniao_action", args=[reuniao.pk]), {"processo_ids": [processo.pk]}
        )
        assert "conselho_queue" not in personas["conselheiro"].client.session
        _sem_erro_servidor(resposta)

    def test_ids_invalidos_na_separacao_de_lancamento_nao_quebram(self, personas):
        resposta = personas["operador"].post(
            reverse("pagamentos:separar_para_lancamento_bancario_action"), {"processos_selecionados": ["abc"]}
        )
        _sem_erro_servidor(resposta)

    def test_selecao_vazia_em_lote_emite_aviso(self, personas):
        resposta = personas["ordenador"].post(reverse("pagamentos:autorizar_pagamento_action"), {})
        _sem_erro_servidor(resposta)


# ---------------------------------------------------------------------------
# Turnpikes
# ---------------------------------------------------------------------------
class TestTurnpikes:
    def test_empenho_sem_documento_orcamentario_e_bloqueado(self, builder, personas):
        processo = builder.em_status(S.A_EMPENHAR, com_lastro=False)
        resposta = personas["operador"].post(
            reverse("pagamentos:registrar_empenho_action"),
            {"processo_id": processo.pk, "n_nota_empenho": "NE1", "data_empenho": "2026-01-15"},
        )
        assert status_de(processo) == S.A_EMPENHAR
        _sem_erro_servidor(resposta)
        assert not processo.documentos_orcamentarios.exists()

    def test_empenho_sem_campos_obrigatorios_e_recusado(self, builder, personas):
        processo = builder.em_status(S.A_EMPENHAR)
        resposta = personas["operador"].post(reverse("pagamentos:registrar_empenho_action"), {"processo_id": processo.pk})
        assert status_de(processo) == S.A_EMPENHAR
        _sem_erro_servidor(resposta)

    def test_processo_sem_valor_apurado_nao_vai_para_autorizacao(self, builder, personas):
        """Sem documento fiscal com valor (capa não informa valores) o processo não segue à autorização."""
        processo = builder.em_status(S.A_PAGAR_PENDENTE_AUTORIZACAO, valor=Decimal(0))
        with pytest.raises(ValidationError, match="valor apurado"):
            avancar(processo, S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO, personas["admin"].user)

        resposta = personas["operador"].post(
            reverse("pagamentos:enviar_para_autorizacao_action"), {"processos_selecionados": [processo.pk]}
        )
        _sem_erro_servidor(resposta)
        assert status_de(processo) == S.A_PAGAR_PENDENTE_AUTORIZACAO

    def test_documento_orcamentario_vazio_nao_e_lastro_valido(self, builder, personas):
        processo = builder.em_status(S.A_EMPENHAR, com_lastro=False)
        builder.anexar(processo, "DOCUMENTOS ORÇAMENTÁRIOS", conteudo=b"")
        with pytest.raises(ValidationError):
            avancar(processo, S.AGUARDANDO_LIQUIDACAO, personas["admin"].user)

    @pytest.mark.parametrize(
        "cenario",
        ["sem_nota", "nota_nao_atestada", "nota_valor_zero"],
    )
    def test_liquidacao_bloqueada(self, builder, personas, cenario):
        processo = builder.em_status(S.AGUARDANDO_LIQUIDACAO, com_lastro=False)
        if cenario == "nota_nao_atestada":
            builder.nota_fiscal(processo, atestada=False)
        elif cenario == "nota_valor_zero":
            nota = builder.nota_fiscal(processo)
            type(nota).objects.filter(pk=nota.pk).update(valor_liquido=Decimal(0))
        with pytest.raises(ValidationError):
            avancar(processo, S.A_PAGAR_PENDENTE_AUTORIZACAO, personas["admin"].user)
        assert status_de(processo) == S.AGUARDANDO_LIQUIDACAO

    def test_liquidacao_bloqueada_via_http_informa_sem_erro(self, builder, personas):
        processo = builder.em_status(S.AGUARDANDO_LIQUIDACAO, com_lastro=False)
        builder.nota_fiscal(processo, atestada=False)
        resposta = personas["operador"].post(reverse("pagamentos:avancar_para_pagamento_action", args=[processo.pk]))
        assert status_de(processo) == S.AGUARDANDO_LIQUIDACAO
        _sem_erro_servidor(resposta)

    def test_comprovante_com_valor_divergente_e_bloqueado(self, builder, personas):
        from apps.pagamentos.views.payment.comprovantes.actions import (
            vincular_comprovantes_action,
        )

        processo = builder.em_status(S.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False)
        temp = default_storage.save("temp/temp_comprovante_div_pag1.pdf", ContentFile(pdf_bytes()))
        corpo = {"processo_id": processo.pk, "comprovantes": [{"temp_path": temp, "valor_pago": "1.00"}]}
        request = RequestFactory().post("/x", data=json.dumps(corpo), content_type="application/json")
        request.user = personas["operador"].user
        resposta = vincular_comprovantes_action(request)
        assert resposta.status_code < 500
        assert json.loads(resposta.content)["sucesso"] is False
        assert status_de(processo) == S.LANCADO_AGUARDANDO_COMPROVANTE

    def test_arquivamento_fora_da_etapa_e_recusado(self, builder, personas):
        processo = builder.em_status(S.CONTABILIZADO_CONSELHO)
        resposta = personas["operador"].post(reverse("pagamentos:arquivar_processo_action", args=[processo.pk]))
        assert status_de(processo) == S.CONTABILIZADO_CONSELHO
        _sem_erro_servidor(resposta)

    def test_arquivamento_sem_documentos_e_recusado(self, builder, personas):
        """pagamentos.md §17: processo sem documentos gera ArquivamentoSemDocumentosError."""
        processo = builder.em_status(S.APROVADO_PENDENTE_ARQUIVAMENTO, com_lastro=False)
        resposta = personas["operador"].post(reverse("pagamentos:arquivar_processo_action", args=[processo.pk]))
        assert status_de(processo) == S.APROVADO_PENDENTE_ARQUIVAMENTO
        _sem_erro_servidor(resposta)


# ---------------------------------------------------------------------------
# Selo de domínio / imutabilidade pós-pagamento
# ---------------------------------------------------------------------------
class TestSeloDeDominio:
    @pytest.mark.parametrize("status", [S.PAGO_EM_CONFERENCIA, S.PAGO_A_CONTABILIZAR, S.ARQUIVADO])
    def test_valor_de_processo_pago_nao_pode_ser_alterado_diretamente(self, builder, status):
        processo = builder.em_status(status)
        processo.valor_liquido = Decimal("1.00")
        with pytest.raises(ValidationError):
            processo.save()

    @pytest.mark.parametrize("status", [S.CANCELADO_ANULADO, S.ARQUIVADO, S.CONTABILIZADO_CONSELHO])
    def test_capa_de_processo_bloqueado_nao_e_editavel(self, builder, persona_factory, status):
        editor = persona_factory("editor", perms=["pagamentos.pode_editar_processos_pagamento"])
        processo = builder.em_status(status, com_lastro=False)
        resposta = editor.post(
            reverse("pagamentos:editar_processo_capa_action", args=[processo.pk]),
            {"processo-valor_liquido": "1.00", "processo-valor_bruto": "1.00"},
        )
        processo.refresh_from_db()
        assert processo.valor_liquido == Decimal("1000.00")
        _sem_erro_servidor(resposta)


# ---------------------------------------------------------------------------
# Natureza do processo: contas e verbas nunca se misturam
# ---------------------------------------------------------------------------
def _dados_da_capa(processo, **alteracoes):
    """POST da capa com os valores atuais do processo, como o navegador enviaria."""
    from apps.pagamentos.forms import ProcessoCapaEdicaoForm

    form = ProcessoCapaEdicaoForm(instance=processo, prefix="processo")
    dados = {}
    for nome in form.fields:
        valor = form[nome].value()
        if valor in (None, False, ""):
            continue
        dados[f"processo-{nome}"] = valor.isoformat() if hasattr(valor, "isoformat") else valor
    dados.update({f"processo-{campo}": valor for campo, valor in alteracoes.items()})
    return dados


class TestNaturezaDoProcesso:
    """Processos de verbas só nascem do agrupamento; o editor de verbas só abre processos de verbas."""

    def test_capa_nao_oferece_verbas_para_processo_de_outra_natureza(self, builder):
        from apps.pagamentos.forms import ProcessoCapaEdicaoForm, ProcessoForm

        builder.tipo_pagamento("VERBAS INDENIZATÓRIAS")
        processo = builder.criar(S.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="CONTAS FIXAS")
        for form in (ProcessoForm(prefix="processo"), ProcessoCapaEdicaoForm(instance=processo, prefix="processo")):
            tipos = {t.tipo_pagamento.upper() for t in form.fields["tipo_pagamento"].queryset}
            assert "VERBAS INDENIZATÓRIAS" not in tipos
            assert "CONTAS FIXAS" in tipos

    def test_capa_de_processo_de_verbas_mantem_o_proprio_tipo(self, builder):
        from apps.pagamentos.forms import ProcessoForm

        processo = builder.criar(S.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
        tipos = {t.tipo_pagamento.upper() for t in ProcessoForm(instance=processo).fields["tipo_pagamento"].queryset}
        assert "VERBAS INDENIZATÓRIAS" in tipos

    def test_capa_recusa_converter_contas_fixas_em_verbas(self, builder, persona_factory):
        editor = persona_factory("editor", perms=["pagamentos.pode_editar_processos_pagamento"])
        processo = builder.criar(S.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="CONTAS FIXAS", valor=Decimal("8000.00"))
        verbas = builder.tipo_pagamento("VERBAS INDENIZATÓRIAS")
        resposta = editor.post(
            reverse("pagamentos:editar_processo_capa_action", args=[processo.pk]),
            _dados_da_capa(processo, tipo_pagamento=verbas.pk),
        )
        processo.refresh_from_db()
        assert processo.tipo_pagamento.tipo_pagamento.upper() == "CONTAS FIXAS"
        _sem_erro_servidor(resposta)

    def test_capa_ainda_salva_processo_de_contas_fixas(self, builder, persona_factory):
        """Controle: o POST montado por ``_dados_da_capa`` é válido quando o tipo não muda."""
        editor = persona_factory("editor", perms=["pagamentos.pode_editar_processos_pagamento"])
        processo = builder.criar(S.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="CONTAS FIXAS")
        editor.post(
            reverse("pagamentos:editar_processo_capa_action", args=[processo.pk]),
            _dados_da_capa(processo, detalhamento="Energia elétrica de março"),
        )
        processo.refresh_from_db()
        assert processo.detalhamento == "Energia elétrica de março"

    @pytest.mark.parametrize("rota", [
        "processo_verbas_detail", "processo_verbas_edit_capa", "processo_verbas_edit_pendencias",
        "editar_processo_verbas_itens_detail", "processo_verbas_edit_documentos",
    ])
    def test_editor_de_verbas_nao_abre_processo_de_outra_natureza(self, builder, persona_factory, rota):
        operador = persona_factory("operador", perms=[
            "verbas_indenizatorias.pode_gerenciar_processos_verbas", "pagamentos.operador_contas_a_pagar",
        ])
        processo = builder.criar(S.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="CONTAS FIXAS")
        assert operador.get(reverse(f"verbas_indenizatorias:{rota}", args=[processo.pk])).status_code == 404

    @pytest.mark.parametrize("rota", [
        "editar_processo_verbas_capa_action", "editar_processo_verbas_pendencias_action",
        "editar_processo_verbas_documentos_action",
    ])
    def test_editor_de_verbas_nao_altera_processo_de_outra_natureza(self, builder, persona_factory, rota):
        operador = persona_factory("operador", perms=[
            "verbas_indenizatorias.pode_gerenciar_processos_verbas", "pagamentos.operador_contas_a_pagar",
        ])
        processo = builder.criar(S.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="CONTAS FIXAS", valor=Decimal("8000.00"))
        builder.nota_fiscal(processo)
        resposta = operador.post(
            reverse(f"verbas_indenizatorias:{rota}", args=[processo.pk]),
            {
                "pendencia-TOTAL_FORMS": "0", "pendencia-INITIAL_FORMS": "0",
                "documento-TOTAL_FORMS": "0", "documento-INITIAL_FORMS": "0",
            },
        )
        processo.refresh_from_db()
        assert resposta.status_code == 404
        assert processo.valor_bruto == Decimal("8000.00")
        assert processo.tipo_pagamento.tipo_pagamento.upper() == "CONTAS FIXAS"


# ---------------------------------------------------------------------------
# §3/§4/§18 Cancelamento e devolução processual
# ---------------------------------------------------------------------------
def _post_cancelar(persona, processo, **dados):
    return persona.post(reverse("pagamentos:cancelar_processo_action", args=[processo.pk]), dados)


class TestCancelamento:
    def test_spoke_sinaliza_devolucao_obrigatoria_para_processo_pago(self, builder, personas):
        processo = builder.em_status(S.PAGO_EM_CONFERENCIA)
        resposta = personas["operador"].get(reverse("pagamentos:cancelar_processo_spoke_detail", args=[processo.pk]))
        assert resposta.status_code == 200
        assert resposta.context["processo_pago"] is True

    def test_justificativa_obrigatoria(self, builder, personas):
        processo = builder.em_status(S.A_EMPENHAR)
        resposta = _post_cancelar(personas["operador"], processo, justificativa="   ")
        assert status_de(processo) == S.A_EMPENHAR
        assert not CancelamentoProcessual.objects.exists()
        _sem_erro_servidor(resposta)

    @pytest.mark.parametrize("status", [S.A_EMPENHAR, S.AGUARDANDO_LIQUIDACAO, S.A_PAGAR_PENDENTE_AUTORIZACAO])
    def test_cancelamento_de_processo_nao_pago(self, builder, personas, status):
        processo = builder.em_status(status)
        resposta = _post_cancelar(personas["operador"], processo, justificativa="Duplicidade de cobrança")
        assert status_de(processo) == S.CANCELADO_ANULADO
        cancelamento = CancelamentoProcessual.objects.get(processo=processo)
        assert cancelamento.tipo == CancelamentoProcessual.TIPO_PROCESSO
        assert cancelamento.registrado_por == personas["operador"].user
        assert not DevolucaoProcessual.objects.filter(processo=processo).exists()
        assert resposta.status_code == 302

    @pytest.mark.parametrize("status", [S.PAGO_EM_CONFERENCIA, S.PAGO_A_CONTABILIZAR])
    def test_processo_pago_sem_devolucao_e_recusado(self, builder, personas, status):
        processo = builder.em_status(status)
        resposta = _post_cancelar(personas["operador"], processo, justificativa="Pagamento indevido")
        assert status_de(processo) == status
        assert not CancelamentoProcessual.objects.exists()
        _sem_erro_servidor(resposta)

    @pytest.mark.parametrize("faltando", ["data_devolucao", "comprovante_devolucao"])
    def test_processo_pago_com_devolucao_incompleta_e_recusado(self, builder, personas, faltando):
        processo = builder.em_status(S.PAGO_EM_CONFERENCIA)
        dados = {"justificativa": "Pagamento indevido", "valor_devolvido": "1000,00",
                 "data_devolucao": "2026-03-01", "comprovante_devolucao": pdf_upload("gru.pdf")}
        dados.pop(faltando)
        resposta = _post_cancelar(personas["operador"], processo, **dados)
        assert status_de(processo) == S.PAGO_EM_CONFERENCIA
        _sem_erro_servidor(resposta)

    def test_processo_pago_com_devolucao_completa_cancela_atomicamente(self, builder, personas):
        processo = builder.em_status(S.PAGO_A_CONTABILIZAR)
        _post_cancelar(personas["operador"], processo, justificativa="Pagamento indevido", valor_devolvido="1.000,00",
                       data_devolucao="2026-03-01", comprovante_devolucao=pdf_upload("gru.pdf"))
        assert status_de(processo) == S.CANCELADO_ANULADO
        devolucao = DevolucaoProcessual.objects.get(processo=processo)
        assert devolucao.valor_devolvido == Decimal("1000.00")
        assert "cancelamento" in devolucao.motivo.lower(), "Motivo deve ser gerado automaticamente quando vazio."
        assert CancelamentoProcessual.objects.filter(processo=processo).count() == 1

    def test_valor_de_devolucao_invalido_nao_quebra(self, builder, personas):
        processo = builder.em_status(S.PAGO_EM_CONFERENCIA)
        resposta = _post_cancelar(personas["operador"], processo, justificativa="x", valor_devolvido="abc",
                                  data_devolucao="2026-03-01", comprovante_devolucao=pdf_upload("gru.pdf"))
        assert status_de(processo) == S.PAGO_EM_CONFERENCIA
        _sem_erro_servidor(resposta)

    def test_processo_arquivado_nao_pode_ser_cancelado(self, builder, personas):
        """pagamentos.md §3: cancelamento disponível enquanto o processo não estiver arquivado."""
        processo = builder.em_status(S.ARQUIVADO)
        _post_cancelar(personas["operador"], processo, justificativa="x", valor_devolvido="10,00",
                       data_devolucao="2026-03-01", comprovante_devolucao=pdf_upload("gru.pdf"))
        assert status_de(processo) == S.ARQUIVADO

    def test_processo_ja_cancelado_nao_gera_segundo_cancelamento(self, builder, personas):
        """pagamentos.md §18: cancelamento é oferecido apenas a processos ainda não cancelados."""
        processo = builder.em_status(S.A_EMPENHAR)
        _post_cancelar(personas["operador"], processo, justificativa="primeiro")
        _post_cancelar(personas["operador"], processo, justificativa="segundo")
        assert CancelamentoProcessual.objects.filter(processo=processo).count() == 1


# ---------------------------------------------------------------------------
# §5/§19 Contingência
# ---------------------------------------------------------------------------
def _abrir_contingencia(persona, processo, dados=None):
    return persona.post(
        reverse("pagamentos:add_contingencia_action"),
        {"processo_id": processo.pk, "justificativa": "Erro de digitação",
         "dados_propostos": json.dumps(dados or {"observacao": "Observação corrigida"})},
    )


def _analisar(persona, contingencia, acao="aprovar", parecer="De acordo"):
    return persona.post(reverse("pagamentos:analisar_contingencia_action", args=[contingencia.pk]),
                        {"action": acao, "parecer": parecer})


class TestContingencia:
    def test_abertura_marca_processo_em_contingencia_sem_mudar_status(self, builder, personas):
        processo = builder.em_status(S.A_PAGAR_PENDENTE_AUTORIZACAO)
        _abrir_contingencia(personas["operador"], processo)
        contingencia = Contingencia.objects.get(processo=processo)
        assert contingencia.status == "PENDENTE_SUPERVISOR"
        processo.refresh_from_db()
        assert processo.em_contingencia is True
        assert status_de(processo) == S.A_PAGAR_PENDENTE_AUTORIZACAO

    def test_supervisor_aprova_e_segue_para_contadora(self, builder, personas):
        """pagamentos.md §5: sem ordenador nem conselho, Supervisor → PENDENTE_CONTADOR (contadora sempre revisa)."""
        processo = builder.em_status(S.A_PAGAR_PENDENTE_AUTORIZACAO)
        _abrir_contingencia(personas["operador"], processo)
        contingencia = Contingencia.objects.get(processo=processo)
        _analisar(personas["supervisor"], contingencia)
        contingencia.refresh_from_db()
        assert contingencia.status == "PENDENTE_CONTADOR"

    def test_cadeia_completa_pos_pagamento_aplica_dados_propostos(self, builder, personas):
        processo = builder.em_status(S.PAGO_A_CONTABILIZAR)
        _abrir_contingencia(personas["operador"], processo)
        contingencia = Contingencia.objects.get(processo=processo)
        assert contingencia.exige_aprovacao_ordenador is True

        _analisar(personas["supervisor"], contingencia)
        contingencia.refresh_from_db()
        assert contingencia.status == "PENDENTE_ORDENADOR"

        _analisar(personas["ordenador"], contingencia)  # perfil canônico ORDENADOR(A) DE DESPESA
        contingencia.refresh_from_db()
        assert contingencia.status == "PENDENTE_CONTADOR"

        _analisar(personas["contador"], contingencia, acao="revisar_contadora")  # perfil canônico CONTADOR(A)
        contingencia.refresh_from_db()
        processo.refresh_from_db()
        assert contingencia.status == "APROVADA"
        assert processo.observacao == "Observação corrigida"
        assert processo.em_contingencia is False
        assert status_de(processo) == S.PAGO_A_CONTABILIZAR

    def test_etapa_exige_permissao_do_aprovador_correto(self, builder, personas):
        processo = builder.em_status(S.A_PAGAR_PENDENTE_AUTORIZACAO)
        _abrir_contingencia(personas["operador"], processo)
        contingencia = Contingencia.objects.get(processo=processo)
        _analisar(personas["operador"], contingencia)  # operador não é supervisor
        contingencia.refresh_from_db()
        assert contingencia.status == "PENDENTE_SUPERVISOR"

    def test_rejeicao_encerra_sem_alterar_processo(self, builder, personas):
        processo = builder.em_status(S.A_PAGAR_PENDENTE_AUTORIZACAO)
        _abrir_contingencia(personas["operador"], processo)
        contingencia = Contingencia.objects.get(processo=processo)
        _analisar(personas["supervisor"], contingencia, acao="rejeitar")
        contingencia.refresh_from_db()
        processo.refresh_from_db()
        assert contingencia.status == "REJEITADA"
        assert processo.observacao is None
        assert processo.em_contingencia is False

    def test_contingencia_finalizada_nao_pode_ser_reaberta(self, builder, personas):
        processo = builder.em_status(S.A_PAGAR_PENDENTE_AUTORIZACAO)
        _abrir_contingencia(personas["operador"], processo)
        contingencia = Contingencia.objects.get(processo=processo)
        _analisar(personas["supervisor"], contingencia, acao="rejeitar")
        _analisar(personas["supervisor"], contingencia, acao="aprovar")
        contingencia.refresh_from_db()
        assert contingencia.status == "REJEITADA"

    def test_abertura_propondo_novo_valor_liquido(self, builder, personas):
        """Retificação de valor é o caso de uso central da contingência (pagamentos.md §19)."""
        processo = builder.em_status(S.PAGO_A_CONTABILIZAR)
        resposta = _abrir_contingencia(personas["operador"], processo, {"valor_liquido": "900,00"})
        _sem_erro_servidor(resposta)
        assert Contingencia.objects.filter(processo=processo).exists()

    def test_aprovacao_que_falha_na_aplicacao_nao_deixa_contingencia_aprovada(self, builder, personas):
        """Aplicação recusada (valor líquido ≠ comprovantes) não pode marcar a contingência como APROVADA."""
        processo = builder.em_status(S.PAGO_A_CONTABILIZAR)
        contingencia = Contingencia.objects.create(
            processo=processo, solicitante=personas["operador"].user, justificativa="x",
            dados_propostos={"valor_liquido": "900.00"}, status="PENDENTE_ORDENADOR",
            exige_aprovacao_ordenador=True, exige_revisao_contadora=False,
        )
        from apps.pagamentos.views.helpers import processar_aprovacao_contingencia

        sucesso, _ = processar_aprovacao_contingencia(contingencia, personas["ordenador"].user, "ok")
        contingencia.refresh_from_db()
        processo.refresh_from_db()
        assert sucesso is False
        assert processo.valor_liquido == Decimal("1000.00")
        assert contingencia.status != "APROVADA", "Contingência ficou APROVADA sem que os dados fossem aplicados."

    def test_cadeia_pre_autorizacao_supervisor_e_contadora_aplica_dados(self, builder, personas):
        processo = builder.em_status(S.A_PAGAR_PENDENTE_AUTORIZACAO)
        _abrir_contingencia(personas["operador"], processo)
        contingencia = Contingencia.objects.get(processo=processo)
        assert (contingencia.exige_aprovacao_ordenador, contingencia.exige_revisao_contadora) == (False, True)

        _analisar(personas["supervisor"], contingencia)
        _analisar(personas["contador"], contingencia, acao="revisar_contadora")
        contingencia.refresh_from_db()
        processo.refresh_from_db()
        assert contingencia.status == "APROVADA"
        assert processo.observacao == "Observação corrigida"
        assert processo.em_contingencia is False

    def test_proposta_com_data_e_gravada_e_aplicada(self, builder, personas):
        processo = builder.em_status(S.A_PAGAR_PENDENTE_AUTORIZACAO)
        resposta = _abrir_contingencia(personas["operador"], processo, {"data_vencimento": "15/04/2026"})
        _sem_erro_servidor(resposta)
        contingencia = Contingencia.objects.get(processo=processo)
        assert contingencia.dados_propostos == {"data_vencimento": "2026-04-15"}

        _analisar(personas["supervisor"], contingencia)
        _analisar(personas["contador"], contingencia, acao="revisar_contadora")
        processo.refresh_from_db()
        assert str(processo.data_vencimento) == "2026-04-15"

    def test_revisao_contadora_que_falha_nao_grava_parecer_nem_aprova(self, builder, personas):
        processo = builder.em_status(S.PAGO_A_CONTABILIZAR)
        contingencia = Contingencia.objects.create(
            processo=processo, solicitante=personas["operador"].user, justificativa="x",
            dados_propostos={"valor_liquido": "900.00"}, status="PENDENTE_CONTADOR",
            exige_aprovacao_ordenador=True, exige_revisao_contadora=True,
        )
        _analisar(personas["contador"], contingencia, acao="revisar_contadora", parecer="Conferido")
        contingencia.refresh_from_db()
        processo.refresh_from_db()
        assert contingencia.status == "PENDENTE_CONTADOR"
        assert not contingencia.parecer_contadora
        assert processo.valor_liquido == Decimal("1000.00")

    def test_aprovacao_que_falha_mantem_etapa_e_descarta_parecer(self, builder, personas):
        processo = builder.em_status(S.PAGO_A_CONTABILIZAR)
        contingencia = Contingencia.objects.create(
            processo=processo, solicitante=personas["operador"].user, justificativa="x",
            dados_propostos={"valor_liquido": "900.00"}, status="PENDENTE_ORDENADOR",
            exige_aprovacao_ordenador=True, exige_revisao_contadora=False,
        )
        _analisar(personas["ordenador"], contingencia, parecer="ok")
        contingencia.refresh_from_db()
        assert contingencia.status == "PENDENTE_ORDENADOR"
        assert contingencia.aprovado_por_ordenador is None

    def test_painel_lista_e_analisa_pela_tela(self, builder, personas):
        """O painel com contingências abre (antes: NoReverseMatch → 500) e a decisão sai do modal (BUG-056)."""
        processo = builder.em_status(S.A_PAGAR_PENDENTE_AUTORIZACAO)
        _abrir_contingencia(personas["operador"], processo)
        contingencia = Contingencia.objects.get(processo=processo)
        submeter_formulario(
            personas["supervisor"],
            reverse("pagamentos:contingencias_list"),
            reverse("pagamentos:analisar_contingencia_action", args=[contingencia.pk]),
            {"parecer": "De acordo"},
            botao="aprovar",
        )
        contingencia.refresh_from_db()
        assert contingencia.status == "PENDENTE_CONTADOR"
        assert contingencia.parecer_supervisor == "De acordo"

    def test_painel_so_oferece_decisao_da_etapa_do_usuario(self, builder, personas):
        processo = builder.em_status(S.A_PAGAR_PENDENTE_AUTORIZACAO)
        _abrir_contingencia(personas["operador"], processo)
        contingencia = Contingencia.objects.get(processo=processo)
        url_acao = reverse("pagamentos:analisar_contingencia_action", args=[contingencia.pk])
        assert url_acao in personas["supervisor"].get(reverse("pagamentos:contingencias_list")).content.decode()
        assert url_acao not in personas["contador"].get(reverse("pagamentos:contingencias_list")).content.decode()

    def test_aprovador_canonico_abre_painel_de_contingencias(self, personas):
        for perfil in ("supervisor", "ordenador", "contador", "conselheiro"):
            assert personas[perfil].get(reverse("pagamentos:contingencias_list")).status_code == 200, perfil

    def test_dados_propostos_invalidos_sao_recusados(self, builder, personas):
        processo = builder.em_status(S.A_PAGAR_PENDENTE_AUTORIZACAO)
        resposta = _abrir_contingencia(personas["operador"], processo, {"valor_liquido": "abc"})
        assert not Contingencia.objects.exists()
        _sem_erro_servidor(resposta)


# ---------------------------------------------------------------------------
# Acesso contextual (docs/arquitetura/controle_acesso_contextual.md §4)
# ---------------------------------------------------------------------------
class TestAtesteContextual:
    def _chamar(self, user, nota, estado="true"):
        from django.contrib.messages.storage.fallback import FallbackStorage

        from apps.pagamentos.views.pre_payment.liquidacoes.actions import (
            alternar_ateste_nota_action,
        )

        request = RequestFactory().post("/x", {"estado_alvo": estado})
        request.user = user
        request.session = {}
        request._messages = FallbackStorage(request)
        return alternar_ateste_nota_action(request, nota.pk)

    def test_fiscal_do_contrato_atesta_sua_nota(self, builder, persona_factory):
        fiscal = persona_factory("fiscal")
        processo = builder.em_status(S.AGUARDANDO_LIQUIDACAO, com_lastro=False)
        nota = builder.nota_fiscal(processo, atestada=False, fiscal=fiscal.user)
        self._chamar(fiscal.user, nota)
        nota.refresh_from_db()
        assert nota.atestada

    def test_terceiro_nao_atesta_nota_alheia(self, builder, persona_factory):
        from django.core.exceptions import PermissionDenied

        fiscal, intruso = persona_factory("fiscal"), persona_factory("intruso")
        processo = builder.em_status(S.AGUARDANDO_LIQUIDACAO, com_lastro=False)
        nota = builder.nota_fiscal(processo, atestada=False, fiscal=fiscal.user)
        with pytest.raises(PermissionDenied):
            self._chamar(intruso.user, nota)
        nota.refresh_from_db()
        assert not nota.atestada


@pytest.mark.parametrize("acao,destino", [("resolver", "resolvida"), ("dispensar", "dispensada")])
def test_acao_de_pendencias_em_lote(builder, personas, dados_pendencia, acao, destino):
    processo = builder.em_status(S.A_EMPENHAR, com_lastro=False)
    pendencia = Pendencia.objects.create(
        processo=processo, tipo=TiposDePendencias.objects.get(pk=dados_pendencia["tipo"]), descricao="x"
    )
    resposta = personas["operador"].post(
        reverse("pagamentos:atualizar_pendencias_lote_action"),
        {"acao_lote": acao, "pendencias_selecionadas": [pendencia.pk], "justificativa": "Não se aplica."},
    )
    _sem_erro_servidor(resposta)
    pendencia.refresh_from_db()
    assert pendencia.estado == destino


def test_dispensar_pendencia_exige_justificativa(builder, personas, dados_pendencia):
    processo = builder.em_status(S.A_EMPENHAR, com_lastro=False)
    pendencia = Pendencia.objects.create(
        processo=processo, tipo=TiposDePendencias.objects.get(pk=dados_pendencia["tipo"]), descricao="x"
    )
    personas["operador"].post(
        reverse("pagamentos:atualizar_pendencias_lote_action"),
        {"acao_lote": "dispensar", "pendencias_selecionadas": [pendencia.pk]},
    )
    pendencia.refresh_from_db()
    assert pendencia.estado == "a_resolver"


def test_painel_de_pendencias_resolve_pela_propria_tela(builder, personas, dados_pendencia):
    """O botão "Resolver Pendência" do painel posta na action de lote (antes: rota inexistente → 500)."""
    processo = builder.em_status(S.A_EMPENHAR, com_lastro=False)
    pendencia = Pendencia.objects.create(
        processo=processo, tipo=TiposDePendencias.objects.get(pk=dados_pendencia["tipo"]), descricao="x"
    )
    operador = personas["operador"]
    pagina = operador.get(reverse("pagamentos:pendencias_list"))
    assert pagina.status_code == 200
    assert reverse("pagamentos:atualizar_pendencias_lote_action") in pagina.content.decode()

    operador.post(reverse("pagamentos:atualizar_pendencias_lote_action"),
                  {"pendencia_id": pendencia.pk, "acao_lote": "resolver"})

    pendencia.refresh_from_db()
    assert pendencia.estado == "resolvida"
