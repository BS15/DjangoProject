"""Fluxo feliz do processo de pagamento — docs/fluxos/pagamentos.md §1 e §6–§17,
docs/fluxos/pagamentos_operador_contas_pagar.md §3.

Estrutura em três camadas:

1. ``TestEsteiraDominio``: percorre a máquina de estados inteira pelo domínio
   (motor de workflow via ``Processo.transicionar`` + serviços). Prova que as regras de negócio
   permitem o caminho documentado, independentemente da camada web.
2. ``TestEtapasHTTP``: cada etapa executada como o usuário faria (rota + perfil
   documentado), partindo de um processo já preparado na etapa anterior. Uma
   etapa quebrada não esconde as demais.
3. ``test_esteira_completa_via_http``: a jornada ponta a ponta numa única
   sequência — o equivalente automatizado a "clicar em tudo".
"""

import json
from datetime import date
from decimal import Decimal

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import RequestFactory
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso, Processo
from apps.pagamentos.services.arquivamento import executar_arquivamento_definitivo
from apps.retencoes.models import DocumentoFiscal
from commons.workflow.excecoes import TransicaoBloqueada
from commons.workflow.models import TransicaoRegistro
from tests.conftest import (
    ESTEIRA_FELIZ,
    avancar,
    pdf_bytes,
    pdf_upload,
    status_de,
    submeter_formulario,
)
from tests.integridade.rotas import rota_por_view

pytestmark = [pytest.mark.fluxo_feliz, pytest.mark.django_db]


# ---------------------------------------------------------------------------
# 1. Domínio
# ---------------------------------------------------------------------------
class TestEsteiraDominio:
    def test_status_inicial_com_trigger_a_empenhar(self, builder, personas):
        processo = Processo.objects.create(
            credor=builder.credor(), tipo_pagamento=builder.tipo_pagamento(), forma_pagamento=builder.forma_pagamento(), usuario=personas["operador"].user,
        )
        assert status_de(processo) == EstadoProcesso.A_EMPENHAR

    def test_status_inicial_sem_trigger(self, builder, personas):
        processo = Processo.objects.create(
            credor=builder.credor(), tipo_pagamento=builder.tipo_pagamento(), forma_pagamento=builder.forma_pagamento(),
            estado=EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, usuario=personas["operador"].user,
        )
        assert status_de(processo) == EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO
        registro = TransicaoRegistro.objects.get(object_id=processo.pk, workflow="processo_pagamento")
        assert registro.estado_destino == EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO
        assert registro.usuario == personas["operador"].user

    def test_criacao_em_estado_que_nao_e_de_entrada_e_recusada(self, builder):
        with pytest.raises(TransicaoBloqueada, match="não é estado de entrada"):
            Processo.objects.create(
                credor=builder.credor(), tipo_pagamento=builder.tipo_pagamento(), forma_pagamento=builder.forma_pagamento(),
                estado=EstadoProcesso.A_PAGAR_AUTORIZADO,
            )

    def test_esteira_completa_ate_arquivado(self, builder, personas):
        usuario = personas["admin"].user  # superusuário: tem todos os papéis do workflow
        processo = builder.em_status(EstadoProcesso.A_EMPENHAR)
        builder.nota_fiscal(processo)
        builder.comprovante(processo)
        processo.reuniao_conselho = builder.reuniao()
        processo.save(update_fields=["reuniao_conselho"])

        for proximo in ESTEIRA_FELIZ[1:-1]:
            avancar(processo, proximo, usuario)
            assert status_de(processo) == proximo

        executar_arquivamento_definitivo(processo, usuario)
        assert status_de(processo) == EstadoProcesso.ARQUIVADO
        assert processo.arquivo_final.name, "Arquivamento deve gerar o PDF consolidado (arquivo_final)."

    def test_cada_transicao_fica_na_trilha_de_auditoria(self, builder, personas):
        """docs/governanca/trilha_auditoria.md: toda transição gera histórico com o usuário."""
        usuario = personas["operador"].user
        processo = builder.em_status(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
        avancar(processo, EstadoProcesso.A_PAGAR_ENVIADO_PARA_AUTORIZACAO, usuario)
        ultimo = processo.history.first()
        assert ultimo.estado == EstadoProcesso.A_PAGAR_ENVIADO_PARA_AUTORIZACAO
        assert ultimo.history_user == usuario


# ---------------------------------------------------------------------------
# 2. Etapas via HTTP (perfil documentado em cada etapa)
# ---------------------------------------------------------------------------
def _dados_capa(builder, **extra):
    dados = {
        "processo-credor": builder.credor().pk,
        "processo-data_vencimento": "2099-12-31",
        "processo-tipo_pagamento": builder.tipo_pagamento("CONTAS FIXAS").pk,
        "processo-forma_pagamento": builder.forma_pagamento("PIX").pk,
    }
    dados.update(extra)
    return dados


class TestEtapasHTTP:
    """Cada teste = uma linha da tabela de etapas do guia do operador."""

    # §6 / guia 3.1 ------------------------------------------------------------
    def test_criacao_com_trigger_inicia_a_empenhar(self, builder, persona_factory):
        editor = persona_factory("editor", perms=["pagamentos.pode_editar_processos_pagamento"])
        assert editor.get(reverse("pagamentos:processo_create")).status_code == 200

        resposta = editor.post(reverse("pagamentos:add_process_action"), _dados_capa(builder, trigger_a_empenhar="on"))
        assert resposta.status_code == 302
        processo = Processo.objects.latest("id")
        assert status_de(processo) == EstadoProcesso.A_EMPENHAR

    def test_criacao_nao_aceita_valores_nem_data_de_pagamento(self, builder, persona_factory):
        """Valores derivam da gestão fiscal e a data de pagamento do comprovante: a capa os ignora."""
        editor = persona_factory("editor", perms=["pagamentos.pode_editar_processos_pagamento"])
        assert editor.get(reverse("pagamentos:processo_create")).status_code == 200
        dados = _dados_capa(builder, **{
            "processo-valor_bruto": "1500.00",
            "processo-valor_liquido": "1500.00",
            "processo-data_pagamento": "2026-03-05",
        })
        assert editor.post(reverse("pagamentos:add_process_action"), dados).status_code == 302

        processo = Processo.objects.latest("id")
        assert processo.valor_bruto == processo.valor_liquido == Decimal(0)
        assert processo.data_pagamento is None
        detalhe = editor.get(reverse("pagamentos:process_detail", args=[processo.pk])).content.decode()
        assert "R$ 0,00" not in detalhe

    def test_criacao_sem_trigger_inicia_pendente_autorizacao(self, builder, persona_factory):
        editor = persona_factory("editor", perms=["pagamentos.pode_editar_processos_pagamento"])
        editor.post(reverse("pagamentos:add_process_action"), _dados_capa(builder))
        assert status_de(Processo.objects.latest("id")) == EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO

    def test_operador_contas_a_pagar_consegue_criar_processo(self, builder, personas):
        """Guia do operador §3.1 e pagamentos.md §6: o perfil FUNCIONARIO(A) CONTAS A PAGAR cria processos."""
        operador = personas["operador"]
        resposta = operador.post(reverse("pagamentos:add_process_action"), _dados_capa(builder, trigger_a_empenhar="on"))
        assert resposta.status_code == 302
        assert Processo.objects.exists()

    # §7 -------------------------------------------------------------------------
    def test_hub_de_edicao_abre_para_operador(self, builder, personas):
        processo = builder.em_status(EstadoProcesso.A_EMPENHAR)
        resposta = personas["operador"].get(
            reverse("pagamentos:processo_edit_detail", args=[processo.pk]), follow=True
        )
        assert resposta.status_code == 200
        # Hub único: a rota legada do hub de edição leva ao detalhe do processo.
        assert resposta.redirect_chain[-1][0] == reverse("pagamentos:process_detail", args=[processo.pk])

    @pytest.mark.parametrize("perfil", ["operador", "supervisor"])
    @pytest.mark.parametrize("spoke", ["processo_edit_detail", "processo_capa_detail", "processo_documentos_detail",
                                       "processo_pendencias_detail", "processo_fiscais_detail"])
    def test_backoffice_abre_hub_e_spokes_de_edicao(self, builder, personas, perfil, spoke):
        """BUG-011: os grupos canônicos de contas a pagar recebem pagamentos.pode_editar_processos_pagamento."""
        processo = builder.em_status(EstadoProcesso.A_EMPENHAR)
        resposta = personas[perfil].get(reverse(f"pagamentos:{spoke}", args=[processo.pk]), follow=True)
        assert resposta.status_code == 200

    def test_operador_edita_a_capa_do_processo(self, builder, personas):
        processo = builder.em_status(EstadoProcesso.A_EMPENHAR)
        dados = _dados_capa(builder, **{"processo-detalhamento": "Capa alterada pelo operador"})
        resposta = personas["operador"].post(
            reverse("pagamentos:editar_processo_capa_action", args=[processo.pk]), dados
        )
        assert resposta.status_code == 302
        processo.refresh_from_db()
        assert processo.detalhamento == "Capa alterada pelo operador"

    # §8 / guia 3.3 ------------------------------------------------------------
    def test_empenho_com_pdf_siscac_avanca_para_aguardando_liquidacao(self, builder, personas):
        """Processo recém-criado (sem lastro) recebe empenho + PDF SISCAC, como na operação real."""
        processo = builder.em_status(EstadoProcesso.A_EMPENHAR, com_lastro=False)
        resposta = personas["operador"].post(
            reverse("pagamentos:registrar_empenho_action"),
            {
                "processo_id": processo.pk,
                "n_nota_empenho": "2026NE000999",
                "data_empenho": "2026-01-15",
                "ano_exercicio": "2026",
                "siscac_file": pdf_upload("siscac.pdf"),
            },
        )
        assert resposta.status_code == 302
        assert status_de(processo) == EstadoProcesso.AGUARDANDO_LIQUIDACAO
        assert processo.n_nota_empenho == "2026NE000999"
        doc = processo.documento_orcamentario_principal
        assert doc.arquivo.name and doc.tipo.tipo_documento == "DOCUMENTOS ORÇAMENTÁRIOS"
        assert doc.ano_exercicio == 2026
        assert processo.documentos.get(ordem=1).tipo.tipo_documento == "DOCUMENTOS ORÇAMENTÁRIOS"

    def test_empenho_usa_pdf_orcamentario_ja_anexado_como_documento(self, builder, personas):
        """PDF SISCAC anexado antes pelo spoke de documentos serve de lastro para o empenho."""
        processo = builder.em_status(EstadoProcesso.A_EMPENHAR, com_lastro=False)
        builder.anexar(processo, "DOCUMENTOS ORÇAMENTÁRIOS")
        resposta = personas["operador"].post(
            reverse("pagamentos:registrar_empenho_action"),
            {"processo_id": processo.pk, "n_nota_empenho": "2026NE000888", "data_empenho": "2026-01-15"},
        )
        assert resposta.status_code == 302
        assert status_de(processo) == EstadoProcesso.AGUARDANDO_LIQUIDACAO
        assert processo.n_nota_empenho == "2026NE000888"

    def test_empenho_de_processo_com_documento_orcamentario_ja_anexado(self, builder, personas):
        processo = builder.em_status(EstadoProcesso.A_EMPENHAR)
        resposta = personas["operador"].post(
            reverse("pagamentos:registrar_empenho_action"),
            {"processo_id": processo.pk, "n_nota_empenho": "2026NE000777", "data_empenho": "2026-01-15"},
        )
        assert resposta.status_code == 302
        assert status_de(processo) == EstadoProcesso.AGUARDANDO_LIQUIDACAO

    # §9 / guia 3.4 ------------------------------------------------------------
    def test_painel_de_liquidacoes_abre(self, builder, personas):
        builder.em_status(EstadoProcesso.AGUARDANDO_LIQUIDACAO)
        assert personas["operador"].get(reverse("pagamentos:liquidacoes_list")).status_code == 200

    def test_spoke_documentos_fiscais_abre(self, builder, personas):
        processo = builder.em_status(EstadoProcesso.AGUARDANDO_LIQUIDACAO)
        resposta = personas["operador"].get(reverse("pagamentos:processo_fiscais_detail", args=[processo.pk]))
        assert resposta.status_code == 200

    def test_ateste_de_nota_fiscal_pelo_painel(self, builder, personas):
        """pagamentos.md §9: o painel de liquidações oferece o botão e o backoffice atesta e revoga."""
        processo = builder.em_status(EstadoProcesso.AGUARDANDO_LIQUIDACAO)
        nota = processo.notas_fiscais.first()
        nota.atestada = False
        nota.save(update_fields=["atestada"])
        operador = personas["operador"]
        url = reverse("pagamentos:alternar_ateste_nota_action", args=[nota.pk])

        assert url in operador.get(reverse("pagamentos:liquidacoes_list")).content.decode()
        resposta = operador.post(url, {"estado_alvo": "true"})
        assert resposta["Location"] == reverse("pagamentos:liquidacoes_list")
        nota.refresh_from_db()
        assert nota.atestada

        ateste = processo.pendencias.filter(tipo__tipo_pendencia="ATESTE DE LIQUIDAÇÃO")
        # Com todas as notas atestadas, a pendência recebe baixa automática (fica na trilha).
        assert not ateste.filter(estado="a_resolver").exists()

        operador.post(url, {"estado_alvo": "false"})
        nota.refresh_from_db()
        assert not nota.atestada
        assert ateste.filter(estado="a_resolver").exists()

    def test_fiscal_do_contrato_atesta_somente_as_proprias_notas(self, builder, persona_factory):
        """controle_acesso_contextual.md: o fiscal designado atesta; outro fiscal recebe 403."""
        designado = persona_factory("fiscal_designado")
        outro = persona_factory("fiscal_outro")
        processo = builder.em_status(EstadoProcesso.AGUARDANDO_LIQUIDACAO, com_lastro=False)
        nota = builder.nota_fiscal(processo, atestada=False, fiscal=designado.user)
        url = reverse("pagamentos:alternar_ateste_nota_action", args=[nota.pk])

        assert url in designado.get(reverse("pagamentos:liquidacoes_list")).content.decode()
        assert outro.post(url, {"estado_alvo": "true"}).status_code == 403
        nota.refresh_from_db()
        assert not nota.atestada

        designado.post(url, {"estado_alvo": "true"})
        nota.refresh_from_db()
        assert nota.atestada

    def test_nota_sem_fiscal_so_e_atestada_pelo_backoffice(self, builder, persona_factory):
        processo = builder.em_status(EstadoProcesso.AGUARDANDO_LIQUIDACAO, com_lastro=False)
        nota = builder.nota_fiscal(processo, atestada=False)
        qualquer = persona_factory("sem_vinculo")

        resposta = qualquer.post(reverse("pagamentos:alternar_ateste_nota_action", args=[nota.pk]), {"estado_alvo": "true"})

        assert resposta.status_code == 403
        nota.refresh_from_db()
        assert not nota.atestada

    def test_ateste_bloqueado_apos_pagamento(self, builder, personas):
        processo = builder.em_status(EstadoProcesso.PAGO_EM_CONFERENCIA)
        nota = processo.notas_fiscais.first()

        personas["operador"].post(reverse("pagamentos:alternar_ateste_nota_action", args=[nota.pk]), {"estado_alvo": "false"})

        nota.refresh_from_db()
        assert nota.atestada

    def test_avancar_para_pagamento_com_notas_atestadas(self, builder, personas):
        processo = builder.em_status(EstadoProcesso.AGUARDANDO_LIQUIDACAO)
        resposta = personas["operador"].post(reverse("pagamentos:avancar_para_pagamento_action", args=[processo.pk]))
        assert resposta.status_code == 302
        assert status_de(processo) == EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO

    # §10 / guia 3.5 -----------------------------------------------------------
    def test_fila_contas_a_pagar_abre(self, builder, personas):
        builder.em_status(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
        assert personas["operador"].get(reverse("pagamentos:contas_a_pagar_list")).status_code == 200

    def test_envio_em_lote_para_autorizacao(self, builder, personas):
        p1 = builder.em_status(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
        p2 = builder.em_status(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
        resposta = personas["operador"].post(
            reverse("pagamentos:enviar_para_autorizacao_action"), {"processos_selecionados": [p1.pk, p2.pk]}
        )
        assert status_de(p1) == status_de(p2) == EstadoProcesso.A_PAGAR_ENVIADO_PARA_AUTORIZACAO
        assert resposta.status_code == 302

    # §11 / guia 3.6 -----------------------------------------------------------
    def test_painel_de_autorizacao_abre_para_ordenador(self, builder, personas):
        builder.em_status(EstadoProcesso.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        assert personas["ordenador"].get(reverse("pagamentos:painel_autorizacao")).status_code == 200

    def test_ordenador_autoriza_em_lote(self, builder, personas):
        processo = builder.em_status(EstadoProcesso.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        resposta = personas["ordenador"].post(
            reverse("pagamentos:autorizar_pagamento_action"), {"processos_selecionados": [processo.pk]}
        )
        assert status_de(processo) == EstadoProcesso.A_PAGAR_AUTORIZADO
        assert resposta.status_code == 302

    # §12 / guia 3.7 -----------------------------------------------------------
    def test_separar_para_lancamento_e_abrir_painel(self, builder, personas):
        processo = builder.em_status(EstadoProcesso.A_PAGAR_AUTORIZADO)
        operador = personas["operador"]
        resposta = operador.post(
            reverse("pagamentos:separar_para_lancamento_bancario_action"), {"processos_selecionados": [processo.pk]}
        )
        assert resposta.status_code == 302
        assert operador.client.session["processos_lancamento"] == [processo.pk]
        assert operador.get(reverse("pagamentos:lancamento_bancario_list")).status_code == 200

    def test_painel_de_lancamento_mostra_instrucoes_e_permite_lancar_e_desfazer(self, builder, personas):
        """pagamentos.md §12: instruções por forma de pagamento, marcar como lançado e desfazer pelo painel."""
        processo = builder.em_status(EstadoProcesso.A_PAGAR_AUTORIZADO)  # forma PIX
        processo.credor.chave_pix = "pix@credor.test"
        processo.credor.save(update_fields=["chave_pix"])
        operador = personas["operador"]
        operador.post(reverse("pagamentos:separar_para_lancamento_bancario_action"),
                      {"processos_selecionados": [processo.pk]})
        painel = reverse("pagamentos:lancamento_bancario_list")

        pagina = operador.get(painel).content.decode()
        assert "pix@credor.test" in pagina
        assert reverse("pagamentos:marcar_como_lancado_action") in pagina

        resposta = operador.post(reverse("pagamentos:marcar_como_lancado_action"), {"processo_id": processo.pk})
        assert resposta["Location"] == painel
        assert status_de(processo) == EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE
        pagina = operador.get(painel).content.decode()
        assert reverse("pagamentos:desmarcar_lancamento_action") in pagina

        operador.post(reverse("pagamentos:desmarcar_lancamento_action"), {"processo_id": processo.pk})
        assert status_de(processo) == EstadoProcesso.A_PAGAR_AUTORIZADO

    def test_marcar_como_lancado(self, builder, personas):
        processo = builder.em_status(EstadoProcesso.A_PAGAR_AUTORIZADO)
        resposta = personas["operador"].post(reverse("pagamentos:marcar_como_lancado_action"), {"processo_id": processo.pk})
        assert status_de(processo) == EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE
        assert resposta.status_code == 302

    # §13 / guia 3.8 -----------------------------------------------------------
    def test_painel_de_comprovantes_esta_roteado(self):
        assert rota_por_view("painel_comprovantes_view") is not None, "painel_comprovantes_view sem rota."
        assert rota_por_view("vincular_comprovantes_action") is not None, "vincular_comprovantes_action sem rota."

    def test_painel_de_comprovantes_abre_com_processo_aguardando(self, builder, personas):
        processo = builder.em_status(EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE)
        operador = personas["operador"]
        assert operador.get(reverse("pagamentos:contas_a_pagar_list")).status_code == 200  # botão "Baixa em lote"

        resposta = operador.get(reverse("pagamentos:painel_comprovantes"))

        assert resposta.status_code == 200
        pagina = resposta.content.decode()
        assert reverse("pagamentos:api_fatiar_comprovantes") in pagina
        assert reverse("pagamentos:api_vincular_comprovantes") in pagina
        assert str(processo.pk) in pagina

    def test_vincular_comprovante_avanca_para_pago_em_conferencia(self, builder, personas):
        """Lógica da action isolada do roteamento (RequestFactory)."""
        from apps.pagamentos.views.payment.comprovantes.actions import (
            vincular_comprovantes_action,
        )

        processo = builder.em_status(EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False)
        builder.documento_orcamentario(processo)
        temp = default_storage.save("temp/temp_comprovante_c1_pag1.pdf", ContentFile(pdf_bytes()))
        corpo = {
            "processo_id": processo.pk,
            "comprovantes": [
                {"temp_path": temp, "valor_pago": str(processo.valor_liquido), "data_pagamento": "2026-02-20",
                 "credor_nome": processo.credor.nome, "numero_comprovante": "123"}
            ],
        }
        request = RequestFactory().post("/x", data=json.dumps(corpo), content_type="application/json")
        request.user = personas["operador"].user
        resposta = vincular_comprovantes_action(request)

        assert json.loads(resposta.content)["sucesso"] is True
        assert status_de(processo) == EstadoProcesso.PAGO_EM_CONFERENCIA
        assert processo.data_pagamento == date(2026, 2, 20)
        doc = processo.documentos.get(tipo__tipo_documento__iexact="Comprovante de Pagamento")
        assert doc.ordem == 99
        assert not default_storage.exists(temp), "Arquivo temporário deve ser removido."

    # §14 / guia 3.9 -----------------------------------------------------------
    def test_conferencia_aprova_para_pago_a_contabilizar(self, builder, personas):
        processo = builder.em_status(EstadoProcesso.PAGO_EM_CONFERENCIA)
        operador = personas["operador"]
        resposta = operador.post(reverse("pagamentos:iniciar_conferencia_action"), {"processo_ids": [processo.pk]})
        assert resposta.status_code == 302
        resposta = submeter_formulario(
            operador, resposta["Location"], reverse("pagamentos:aprovar_conferencia_action", args=[processo.pk])
        )
        assert status_de(processo) == EstadoProcesso.PAGO_A_CONTABILIZAR
        # Fila de um item: termina e volta ao painel da etapa.
        assert resposta["Location"] == reverse("pagamentos:conferencia_list")

    # §15 / guia 3.10 ----------------------------------------------------------
    def test_contabilizacao_aprova_via_fila(self, builder, personas):
        processo = builder.em_status(EstadoProcesso.PAGO_A_CONTABILIZAR)
        contador = personas["contador"]
        resposta = contador.post(reverse("pagamentos:iniciar_contabilizacao_action"), {"processo_ids": [processo.pk]})
        resposta = submeter_formulario(
            contador, resposta["Location"], reverse("pagamentos:aprovar_contabilizacao_action", args=[processo.pk])
        )
        assert status_de(processo) == EstadoProcesso.CONTABILIZADO_CONSELHO
        assert resposta["Location"] == reverse("pagamentos:contabilizacao_list")

    def test_fila_segue_para_o_proximo_processo(self, builder, personas):
        """Aprovar pela tela de revisão abre o próximo processo da fila."""
        primeiro = builder.em_status(EstadoProcesso.PAGO_A_CONTABILIZAR)
        segundo = builder.em_status(EstadoProcesso.PAGO_A_CONTABILIZAR)
        contador = personas["contador"]
        contador.post(reverse("pagamentos:iniciar_contabilizacao_action"), {"processo_ids": [primeiro.pk, segundo.pk]})
        resposta = submeter_formulario(
            contador,
            reverse("pagamentos:contabilizacao_processo_detail", args=[primeiro.pk]),
            reverse("pagamentos:aprovar_contabilizacao_action", args=[primeiro.pk]),
        )
        assert resposta["Location"] == reverse("pagamentos:contabilizacao_processo_detail", args=[segundo.pk])

    def test_contabilizacao_recusa_pela_tela_com_pendencia(self, builder, personas):
        from apps.pagamentos.domain_models import TiposDePendencias

        processo = builder.em_status(EstadoProcesso.PAGO_A_CONTABILIZAR)
        tipo, _ = TiposDePendencias.objects.get_or_create(tipo_pendencia="DOCUMENTAÇÃO INCOMPLETA")
        contador = personas["contador"]
        contador.post(reverse("pagamentos:iniciar_contabilizacao_action"), {"processo_ids": [processo.pk]})
        submeter_formulario(
            contador,
            reverse("pagamentos:contabilizacao_processo_detail", args=[processo.pk]),
            reverse("pagamentos:recusar_contabilizacao_action", args=[processo.pk]),
            {"tipo": tipo.pk, "descricao": "Nota fiscal ilegível"},
        )
        assert status_de(processo) == EstadoProcesso.PAGO_EM_CONFERENCIA
        assert processo.pendencias.filter(descricao="Nota fiscal ilegível").exists()

    def test_contabilizacao_aprova_via_rota_direta(self, builder, personas):
        processo = builder.em_status(EstadoProcesso.PAGO_A_CONTABILIZAR)
        resposta = personas["contador"].post(reverse("pagamentos:aprovar_contabilizacao_action", args=[processo.pk]))
        assert status_de(processo) == EstadoProcesso.CONTABILIZADO_CONSELHO
        assert resposta.status_code == 302

    # §16 / guia 3.11 ----------------------------------------------------------
    def test_conselheiro_cria_reuniao_pela_tela(self, personas, builder):
        """pagamentos.md §16.1: a tela lista as reuniões e o formulário "Nova Reunião" cria a reunião."""
        from apps.pagamentos.domain_models import ReuniaoConselho

        builder.reuniao(numero=16)
        conselheiro = personas["conselheiro"]
        pagina = conselheiro.get(reverse("pagamentos:reunioes_list"))
        assert pagina.status_code == 200
        html = pagina.content.decode()
        assert "16ª" in html
        for campo in ('name="numero"', 'name="trimestre_referencia"', 'name="data_reuniao"'):
            assert campo in html

        resposta = conselheiro.post(
            reverse("pagamentos:gerenciar_reunioes_action"),
            {"numero": "17", "trimestre_referencia": "2º Trimestre / 2026", "data_reuniao": "2026-07-01"},
        )

        assert resposta["Location"] == reverse("pagamentos:reunioes_list")
        reuniao = ReuniaoConselho.objects.get(numero=17)
        assert reuniao.data_reuniao == date(2026, 7, 1)
        assert reverse("pagamentos:montar_pauta_reuniao_detail", args=[reuniao.pk]) in conselheiro.get(
            reverse("pagamentos:reunioes_list")
        ).content.decode()

    def test_montar_pauta_e_aprovar_no_conselho(self, builder, personas):
        from apps.pagamentos.domain_models import ReuniaoConselhoStatus

        conselheiro = personas["conselheiro"]
        reuniao = builder.reuniao(numero=18)
        processo = builder.em_status(EstadoProcesso.PAGO_A_CONTABILIZAR)
        avancar(processo, EstadoProcesso.CONTABILIZADO_CONSELHO, personas["contador"].user)

        conselheiro.post(
            reverse("pagamentos:montar_pauta_reuniao_action", args=[reuniao.pk]), {"processos_selecionados": [processo.pk]}
        )
        processo.refresh_from_db()
        assert processo.reuniao_conselho_id == reuniao.pk

        resposta = conselheiro.post(
            reverse("pagamentos:iniciar_conselho_reuniao_action", args=[reuniao.pk]), {"processo_ids": [processo.pk]}
        )
        reuniao.refresh_from_db()
        assert reuniao.status == ReuniaoConselhoStatus.EM_ANALISE

        resposta = submeter_formulario(
            conselheiro, resposta["Location"], reverse("pagamentos:aprovar_conselho_action", args=[processo.pk])
        )
        assert status_de(processo) == EstadoProcesso.APROVADO_PENDENTE_ARQUIVAMENTO
        assert resposta["Location"] == reverse("pagamentos:analise_reuniao_detail", args=[reuniao.pk])

    # §17 / guia 3.12 ----------------------------------------------------------
    def test_arquivamento_definitivo(self, builder, personas):
        processo = builder.em_status(EstadoProcesso.APROVADO_PENDENTE_ARQUIVAMENTO)
        operador = personas["operador"]  # grupo canônico possui pagamentos.pode_arquivar
        assert operador.get(reverse("pagamentos:arquivamento_list")).status_code == 200
        resposta = operador.post(reverse("pagamentos:arquivar_processo_action", args=[processo.pk]))
        assert resposta.status_code == 302
        assert status_de(processo) == EstadoProcesso.ARQUIVADO
        assert processo.arquivo_final.name


# ---------------------------------------------------------------------------
# 3. Jornada ponta a ponta
# ---------------------------------------------------------------------------
def test_esteira_completa_via_http(builder, personas, persona_factory):
    """Criação → arquivamento usando os perfis canônicos de cada etapa.

    As decisões das etapas (liquidação, autorização, conferência, contabilização, pauta, conselho e
    arquivamento) são enviadas pelos formulários das telas (``submeter_formulario``): a etapa só passa
    se o botão existe na interface (BUG-056).
    """
    editor = persona_factory("editor", perms=["pagamentos.pode_editar_processos_pagamento"])
    operador, ordenador = personas["operador"], personas["ordenador"]
    contador, conselheiro = personas["contador"], personas["conselheiro"]

    def ok(resposta, etapa):
        assert resposta.status_code < 400, f"Etapa '{etapa}' respondeu HTTP {resposta.status_code}"
        return resposta

    ok(editor.post(reverse("pagamentos:add_process_action"), _dados_capa(builder, trigger_a_empenhar="on")), "criação")
    processo = Processo.objects.latest("id")
    assert status_de(processo) == EstadoProcesso.A_EMPENHAR

    ok(operador.post(reverse("pagamentos:registrar_empenho_action"), {
        "processo_id": processo.pk, "n_nota_empenho": "2026NE1", "data_empenho": "2026-01-15",
        "siscac_file": pdf_upload("siscac.pdf"),
    }), "empenho")
    assert status_de(processo) == EstadoProcesso.AGUARDANDO_LIQUIDACAO

    # Valores do processo nascem da gestão fiscal: marca o documento como nota e informa a nota.
    documento = builder.anexar(processo, "NOTA FISCAL (NF)")
    resposta = ok(editor.post(reverse("pagamentos:toggle_documento_fiscal_action",
                                      kwargs={"processo_pk": processo.pk, "documento_pk": documento.pk})), "nota")
    nota = DocumentoFiscal.objects.get(pk=resposta.json()["nota_id"])
    emitente = builder.credor()
    ok(editor.post(
        reverse("pagamentos:salvar_nota_fiscal_action", kwargs={"processo_pk": processo.pk, "nota_pk": nota.pk}),
        data=json.dumps({
            "nome_emitente": str(emitente.pk), "serie_nota_fiscal": "A1", "numero_nota_fiscal": "123",
            "data_emissao": "2026-01-20", "valor_bruto": "1500.00", "atestada": False,
            "imposto_codes": [], "imposto_rendimentos": [], "imposto_values": [], "imposto_beneficiarios": [],
        }),
        content_type="application/json",
    ), "salvar nota")
    processo.refresh_from_db()
    assert processo.valor_bruto == processo.valor_liquido == Decimal("1500.00")
    rota_ateste = rota_por_view("alternar_ateste_nota_action")
    assert rota_ateste, "ateste sem rota"
    ok(operador.post(rota_ateste.url_exemplo({"pk": nota.pk}), {"estado_alvo": "true"}), "ateste")
    ok(submeter_formulario(operador, reverse("pagamentos:process_detail", args=[processo.pk]),
                           reverse("pagamentos:avancar_para_pagamento_action", args=[processo.pk])), "liquidação")
    assert status_de(processo) == EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO

    ok(operador.post(reverse("pagamentos:enviar_para_autorizacao_action"), {"processos_selecionados": [processo.pk]}), "envio")
    ok(submeter_formulario(ordenador, reverse("pagamentos:painel_autorizacao"),
                           reverse("pagamentos:autorizar_pagamento_action"),
                           {"processos_selecionados": [processo.pk]}), "autorização")
    assert status_de(processo) == EstadoProcesso.A_PAGAR_AUTORIZADO
    ok(operador.post(reverse("pagamentos:marcar_como_lancado_action"), {"processo_id": processo.pk}), "lançamento")
    assert status_de(processo) == EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE

    rota_comp = rota_por_view("vincular_comprovantes_action")
    assert rota_comp, "vínculo de comprovantes sem rota"
    # Mesmo formato de caminho que o painel gera ao fatiar o PDF do banco (commons/shared/pdf_tools.py).
    temp = default_storage.save("temp/temp_comprovante_e2e_pag1.pdf", ContentFile(pdf_bytes()))
    resposta = ok(operador.post(rota_comp.url_exemplo(), data=json.dumps({"processo_id": processo.pk, "comprovantes": [
        {"temp_path": temp, "valor_pago": str(processo.valor_liquido), "data_pagamento": "2026-02-20"}]}),
        content_type="application/json"), "comprovante")
    assert json.loads(resposta.content)["sucesso"] is True, resposta.content
    assert status_de(processo) == EstadoProcesso.PAGO_EM_CONFERENCIA

    fila = operador.post(reverse("pagamentos:iniciar_conferencia_action"), {"processo_ids": [processo.pk]})
    ok(submeter_formulario(operador, fila["Location"],
                           reverse("pagamentos:aprovar_conferencia_action", args=[processo.pk])), "conferência")
    assert status_de(processo) == EstadoProcesso.PAGO_A_CONTABILIZAR
    fila = contador.post(reverse("pagamentos:iniciar_contabilizacao_action"), {"processo_ids": [processo.pk]})
    ok(submeter_formulario(contador, fila["Location"],
                           reverse("pagamentos:aprovar_contabilizacao_action", args=[processo.pk])), "contabilização")
    assert status_de(processo) == EstadoProcesso.CONTABILIZADO_CONSELHO

    reuniao = builder.reuniao(numero=30)
    ok(submeter_formulario(conselheiro, reverse("pagamentos:montar_pauta_reuniao_detail", args=[reuniao.pk]),
                           reverse("pagamentos:montar_pauta_reuniao_action", args=[reuniao.pk]),
                           {"processos_selecionados": [processo.pk]}), "pauta")
    fila = conselheiro.post(reverse("pagamentos:iniciar_conselho_reuniao_action", args=[reuniao.pk]),
                            {"processo_ids": [processo.pk]})
    ok(submeter_formulario(conselheiro, fila["Location"],
                           reverse("pagamentos:aprovar_conselho_action", args=[processo.pk])), "conselho")
    assert status_de(processo) == EstadoProcesso.APROVADO_PENDENTE_ARQUIVAMENTO
    ok(submeter_formulario(operador, reverse("pagamentos:arquivar_processo_detail", args=[processo.pk]),
                           reverse("pagamentos:arquivar_processo_action", args=[processo.pk])), "arquivamento")
    assert status_de(processo) == EstadoProcesso.ARQUIVADO
    assert Decimal(processo.valor_liquido) == Decimal("1500.00")
