"""Diárias: correções dos achados da simulação de setores (simulacao/, casos C11 e C13, defeito D11).

1. A solicitação tem tela de documentos: o dono anexa, em rascunho, o documento que a instalação exige
   para viagem fora da jurisdição (CRECI-SC: autorização do COFECI) e então consegue solicitar.
2. A prestação de contas encerrada pode ser devolvida ao beneficiário para correção, com o motivo.
3. A conferência do processo da diária espera a prestação de contas aceita (como no suprimento).
4. Quem autoriza a diária não pode ser o próprio beneficiário.
"""

from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso, TiposDocumento
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import PrestacaoContasDiaria
from commons.workflow.api import get_workflow
from commons.workflow.carga import posicionar
from commons.workflow.models import TransicaoRegistro
from tests.conftest import mensagens, pdf_upload
from tests.fabricas_verbas import diaria_veiculo_proprio

COFECI = "AUTORIZAÇÃO DO COFECI"


def _documentos(diaria, tipo):
    return {
        "documento-TOTAL_FORMS": "1", "documento-INITIAL_FORMS": "0",
        "documento-MIN_NUM_FORMS": "0", "documento-MAX_NUM_FORMS": "1000",
        "documento-0-tipo": str(tipo.pk), "documento-0-ordem": "1",
        "documento-0-arquivo": pdf_upload("cofeci.pdf"),
    }


class TestDocumentosDaSolicitacao:
    def _cenario(self, settings, builder, persona_factory):
        from django.core.management import call_command

        settings.VERBAS_DOCUMENTO_EXIGIDO_FORA_JURISDICAO = COFECI
        call_command("setup_headstart", verbosity=0)  # semeia o tipo de documento da instalação
        dono = persona_factory("solicitante_fora")
        diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.RASCUNHO,
                                        criado_por=dono.user, fora_da_jurisdicao=True)
        tipo = TiposDocumento.objects.get(tipo_documento=COFECI, tipo_pagamento__tipo_pagamento="VERBAS INDENIZATÓRIAS")
        return dono, diaria, tipo

    def test_dono_anexa_a_autorizacao_e_solicita(self, settings, builder, persona_factory):
        dono, diaria, tipo = self._cenario(settings, builder, persona_factory)
        hub = dono.get(reverse("verbas_indenizatorias:diaria_detail", args=[diaria.pk])).content.decode()
        assert reverse("verbas_indenizatorias:diaria_documentos_detail", args=[diaria.pk]) in hub
        assert COFECI in hub  # aviso do documento exigido

        tela = dono.get(reverse("verbas_indenizatorias:diaria_documentos_detail", args=[diaria.pk]))
        assert tela.status_code == 200 and 'type="file"' in tela.content.decode()
        resposta = dono.post(reverse("verbas_indenizatorias:diaria_documentos_action", args=[diaria.pk]),
                             _documentos(diaria, tipo), follow=True)
        assert resposta.status_code == 200, mensagens(resposta)
        assert diaria.documentos.filter(tipo=tipo).exists()

        dono.post(reverse("verbas_indenizatorias:solicitar_autorizacao_diaria_action", args=[diaria.pk]))
        diaria.refresh_from_db()
        assert diaria.estado == EstadoVerba.SOLICITADA

    def test_colega_nao_anexa_e_fora_do_rascunho_nao_muda(self, settings, builder, persona_factory):
        dono, diaria, tipo = self._cenario(settings, builder, persona_factory)
        colega = persona_factory("colega_curioso")
        url = reverse("verbas_indenizatorias:diaria_documentos_action", args=[diaria.pk])
        assert colega.get(reverse("verbas_indenizatorias:diaria_documentos_detail", args=[diaria.pk])).status_code == 403
        assert colega.post(url, _documentos(diaria, tipo)).status_code == 403

        posicionar(diaria, EstadoVerba.SOLICITADA)
        assert dono.post(url, _documentos(diaria, tipo)).status_code == 403  # dono só edita em rascunho
        assert not diaria.documentos.exists()


class TestDevolverPrestacao:
    def test_analista_devolve_com_motivo_e_beneficiario_ve_e_reenvia(self, builder, personas, persona_factory):
        beneficiario = persona_factory("beneficiario_prestacao")
        diaria = diaria_veiculo_proprio(builder.credor(tipo="PF", usuario=beneficiario.user), estado=EstadoVerba.PAGA)
        prestacao = PrestacaoContasDiaria.objects.create(diaria=diaria)
        posicionar(prestacao, PrestacaoContasDiaria.ESTADO_ENCERRADA)
        operador = personas["operador"]
        url = reverse("verbas_indenizatorias:devolver_prestacao_action", args=[prestacao.pk])

        tela = operador.get(reverse("verbas_indenizatorias:revisar_prestacao_detail", args=[prestacao.pk]))
        assert url in tela.content.decode()
        operador.post(url, {"justificativa": ""})
        prestacao.refresh_from_db()
        assert prestacao.estado == PrestacaoContasDiaria.ESTADO_ENCERRADA  # sem motivo não devolve
        assert beneficiario.post(url, {"justificativa": "x"}).status_code == 403

        operador.post(url, {"justificativa": "Falta o comprovante da volta ou a declaração de presença."})
        prestacao.refresh_from_db()
        assert prestacao.estado == PrestacaoContasDiaria.ESTADO_ABERTA
        assert TransicaoRegistro.objects.filter(
            content_type=ContentType.objects.get_for_model(prestacao), object_id=prestacao.pk,
            transicao="devolver_para_correcao").exists()

        pagina = beneficiario.get(reverse("verbas_indenizatorias:prestacao_diaria_detail", args=[diaria.pk]))
        assert "Falta o comprovante da volta" in pagina.content.decode()
        beneficiario.post(reverse("verbas_indenizatorias:encerrar_prestacao_action", args=[diaria.pk]))
        prestacao.refresh_from_db()
        assert prestacao.estado == PrestacaoContasDiaria.ESTADO_ENCERRADA


def test_conferencia_do_processo_espera_a_prestacao_da_diaria(builder):
    processo = builder.em_status(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
    diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.PAGA, processo=processo)
    posicionar(processo, EstadoProcesso.PAGO_EM_CONFERENCIA)

    def bloqueios():
        return [b for b in get_workflow(processo).verificar(processo, "conferir") if "prestação de contas" in b]

    assert bloqueios() and f"#{diaria.pk}" in bloqueios()[0]
    prestacao = PrestacaoContasDiaria.objects.create(diaria=diaria)
    assert bloqueios()
    posicionar(prestacao, PrestacaoContasDiaria.ESTADO_ACEITA)
    assert not bloqueios()


class TestAutoaprovacao:
    def test_cadastro_recusa_proponente_que_e_o_beneficiario(self, builder, personas):
        from tests.fabricas_verbas import veiculo_proprio

        ordenador = personas["ordenador"]  # pode autorizar diárias
        credor = builder.credor(tipo="PF", usuario=ordenador.user)
        resposta = ordenador.post(reverse("verbas_indenizatorias:add_diaria_action"), {
            "data_solicitacao": "2030-05-02", "beneficiario": credor.pk, "proponente": ordenador.user.pk,
            "tipo_solicitacao": "INICIAL", "data_saida": "2030-05-10", "data_retorno": "2030-05-12",
            "cidade_origem": "FLORIANOPOLIS", "cidade_destino": "LAGES", "objetivo": "Reunião",
            "meio_de_transporte": veiculo_proprio().pk, "quantidade_diarias": "2.5", "valor_total": "",
        })
        assert resposta.status_code == 400
        assert "próprio beneficiário" in resposta.content.decode()

    def test_guarda_barra_solicitar_e_autorizar(self, builder, personas):
        ordenador = personas["ordenador"]
        diaria = diaria_veiculo_proprio(builder.credor(tipo="PF", usuario=ordenador.user), estado=EstadoVerba.RASCUNHO,
                                        proponente=ordenador.user, criado_por=ordenador.user)
        resposta = ordenador.post(
            reverse("verbas_indenizatorias:solicitar_autorizacao_diaria_action", args=[diaria.pk]), follow=True)
        assert any("próprio beneficiário" in m for m in mensagens(resposta))
        diaria.refresh_from_db()
        assert diaria.estado == EstadoVerba.RASCUNHO

        posicionar(diaria, EstadoVerba.SOLICITADA)  # ex.: importada já solicitada
        resposta = ordenador.post(reverse("verbas_indenizatorias:autorizar_diaria_action", args=[diaria.pk]), follow=True)
        assert any("próprio beneficiário" in m for m in mensagens(resposta))
        diaria.refresh_from_db()
        assert diaria.estado == EstadoVerba.SOLICITADA


# ---------------------------------------------------------------------------
# Achados da primeira rodada com agentes Claude (C01 + C09, todos os setores)
# ---------------------------------------------------------------------------
def _texto_pdf(conteudo):
    import io

    from pypdf import PdfReader

    return " ".join(pagina.extract_text() or "" for pagina in PdfReader(io.BytesIO(conteudo)).pages)


class TestAchadosDaRodadaComAgentes:
    def test_agrupar_recusa_verba_sem_valor(self, builder, personas):
        diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.REVISADA)
        diaria.valor_total = None  # cargo sem tabela de valores: nada a calcular
        diaria._bypass_domain_seal = True
        diaria.save(update_fields=["valor_total"])
        resposta = personas["operador"].post(reverse("verbas_indenizatorias:agrupar_verbas_detail", args=["diaria"]),
                                             {"verbas_selecionadas": [diaria.pk]}, follow=True)
        diaria.refresh_from_db()
        assert diaria.processo is None and diaria.estado == EstadoVerba.REVISADA
        assert any("sem valor calculado" in m for m in mensagens(resposta))

    def test_pcd_sem_numero_siscac_mostra_o_numero_da_diaria(self, builder):
        from apps.verbas_indenizatorias.pdf_generators import PCDDocument

        diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), numero_siscac=None)
        texto = _texto_pdf(PCDDocument(diaria, letterhead_path="").generate())
        assert "None" not in texto and f"Nº {diaria.pk}" in texto

    def test_termo_de_prestacao_lista_o_tipo_do_documento(self, builder):
        from apps.verbas_indenizatorias.models import DocumentoComprovacao
        from apps.verbas_indenizatorias.pdf_generators import (
            TermoPrestacaoContasDocument,
        )

        diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.PAGA)
        prestacao = PrestacaoContasDiaria.objects.create(diaria=diaria)
        tipo, _ = TiposDocumento.objects.get_or_create(tipo_documento="BILHETE DE PASSAGEM")
        DocumentoComprovacao.objects.create(prestacao=prestacao, tipo=tipo, arquivo=pdf_upload("bilhete.pdf"))
        texto = _texto_pdf(TermoPrestacaoContasDocument(diaria, letterhead_path="").generate())
        assert "BILHETE DE PASSAGEM" in texto and "Sem tipo" not in texto

    def test_recusa_com_descricao_longa_diz_qual_campo_falhou(self, builder, personas):
        from apps.pagamentos.domain_models import TiposDePendencias

        processo = builder.em_status(EstadoProcesso.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        tipo, _ = TiposDePendencias.objects.get_or_create(tipo_pendencia="DOCUMENTAÇÃO INCOMPLETA")
        resposta = personas["ordenador"].post(reverse("pagamentos:recusar_autorizacao_action", args=[processo.pk]),
                                              {"tipo": tipo.pk, "descricao": "x" * 250}, follow=True)
        aviso = " ".join(mensagens(resposta))
        assert "Erro ao registrar recusa" in aviso and "200" in aviso
