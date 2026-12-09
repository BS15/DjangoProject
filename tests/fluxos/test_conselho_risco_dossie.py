"""Conselho Fiscal, fase C: painel por risco, modo amostra, dossiê e parecer assinado com aprovação em lote.

Plano de integração, seções 6.2, 7.3 a 7.5 e 7.8.
"""

import io
from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.pagamentos.domain_models import (
    AnaliseConselho,
    EstadoProcesso,
    MembroConselhoFiscal,
    ReuniaoConselhoFiscal,
    StatusReuniaoConselho,
)
from apps.pagamentos.services import conselho_fiscal as servico
from apps.pagamentos.services import dossie_conselho, risco_conselho
from commons.workflow.avisos import registrar_avisos
from commons.workflow.models import AvisoReconhecido, TransicaoRegistro
from tests.conftest import mensagens, pdf_bytes, status_de

pytestmark = pytest.mark.django_db

S = EstadoProcesso
GRUPO = "CONSELHEIRO(A) FISCAL"


@pytest.fixture
def conselho(persona_factory):
    pessoas = {}
    for nome, funcao in (("presidente", MembroConselhoFiscal.PRESIDENTE), ("ana", MembroConselhoFiscal.TITULAR),
                         ("bruno", MembroConselhoFiscal.TITULAR)):
        persona = persona_factory(nome, grupos=[GRUPO])
        persona.membro = MembroConselhoFiscal.objects.create(usuario=persona.user, funcao=funcao,
                                                             inicio_mandato=date(2026, 1, 1))
        pessoas[nome] = persona
    return pessoas


@pytest.fixture
def reuniao(builder):
    r = builder.reuniao(numero=78)
    r.periodo_inicio, r.periodo_fim = date(2026, 1, 1), date(2026, 3, 31)
    r.save(update_fields=["periodo_inicio", "periodo_fim"])
    return r


def _processo(builder, valor="1000.00", **kw):
    processo = builder.em_status(S.CONTABILIZADO_CONSELHO, valor=Decimal(valor), **kw)
    processo.reuniao_conselho = None
    processo.save(update_fields=["reuniao_conselho"])
    return processo


def _analise(processo):
    return AnaliseConselho.objects.get(processo=processo)


def _registrar_todas(reuniao, conselho):
    por_membro = {p.membro.pk: p for p in conselho.values()}
    for a in reuniao.analises.filter(selecionada=True):
        servico.registrar_analise(a, situacao="sem_ressalvas", observacao="", usuario=por_membro[a.relator_id].user)


class TestAvisoReconhecido:
    def test_registrar_aceita_dicionario_e_texto(self, builder, personas):
        processo = builder.criar()
        registrar_avisos(processo, [{"codigo": "vencida", "mensagem": "Vencida."}, "Texto livre"],
                         personas["operador"].user, contexto="teste", codigo_padrao="generico")
        codigos = sorted(AvisoReconhecido.do_objeto(processo).values_list("codigo", flat=True))
        assert codigos == ["generico", "vencida"]

    def test_sem_avisos_nao_grava(self, builder, personas):
        processo = builder.criar()
        assert registrar_avisos(processo, [], personas["operador"].user) == []


class TestPontuacao:
    def test_sinais_e_pesos_configuraveis(self, builder, reuniao, conselho, personas, settings):
        settings.CONSELHO_FISCAL_VALOR_ALTO = "5000"
        settings.CONSELHO_FISCAL_PESOS_RISCO = {"credor_novo": 0, "valor_alto": 4}
        tranquilo = _processo(builder)
        arriscado = _processo(builder, valor="9000.00")
        registrar_avisos(arriscado, ["Pago com aviso."], personas["operador"].user)
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)

        a = _analise(arriscado)
        codigos = {m["codigo"] for m in a.motivos_risco}
        assert codigos == {"valor_alto", "aviso_reconhecido"}
        assert a.pontuacao_risco == 4 + risco_conselho.SINAIS["aviso_reconhecido"][0]
        assert _analise(tranquilo).pontuacao_risco == 0  # credor novo desligado (peso 0)

    def test_credor_novo_e_pago_no_vencimento(self, builder, reuniao, conselho):
        credor = builder.credor()
        antigo = builder.criar(S.ARQUIVADO, credor=credor)
        type(antigo).objects.filter(pk=antigo.pk).update(data_pagamento=date(2025, 6, 1))
        recorrente = _processo(builder, credor=credor)
        novo = _processo(builder)
        type(novo).objects.filter(pk=novo.pk).update(data_vencimento=date(2026, 2, 1))
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        assert "credor_novo" not in {m["codigo"] for m in _analise(recorrente).motivos_risco}
        assert {"credor_novo", "pago_no_vencimento"} <= {m["codigo"] for m in _analise(novo).motivos_risco}

    def test_beneficiario_interno(self, builder, reuniao, conselho):
        processo = _processo(builder, credor=builder.credor(usuario=conselho["ana"].user))
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        assert "beneficiario_interno" in {m["codigo"] for m in _analise(processo).motivos_risco}

    def test_recusa_anterior(self, builder, reuniao, conselho, personas):
        processo = _processo(builder)
        from django.contrib.contenttypes.models import ContentType

        TransicaoRegistro.objects.create(
            content_type=ContentType.objects.get_for_model(processo), object_id=processo.pk, workflow="processo_pagamento", workflow_versao="1",
            transicao="recusar_autorizacao", estado_destino="x")
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        assert "recusa_anterior" in {m["codigo"] for m in _analise(processo).motivos_risco}

    def test_painel_ordena_por_risco(self, builder, reuniao, conselho, personas):
        _processo(builder)
        arriscado = _processo(builder)
        registrar_avisos(arriscado, ["aviso"], personas["operador"].user)
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        resposta = conselho["ana"].get(reverse("pagamentos:analise_reuniao_detail", args=[reuniao.pk]))
        assert resposta.context["processos"][0].pk == arriscado.pk
        assert b'id="card-dossie"' in resposta.content


class TestModoRevisao:
    def test_integral_seleciona_todos(self, builder, reuniao, conselho):
        for _ in range(4):
            _processo(builder)
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        reuniao.refresh_from_db()
        assert reuniao.modo_revisao == "integral"
        assert reuniao.analises.filter(selecionada=True).count() == 4

    def test_risco_corte_mais_amostra_reprodutivel(self, builder, reuniao, conselho, personas, settings):
        settings.CONSELHO_FISCAL_MODO = "risco"
        settings.CONSELHO_FISCAL_RISCO_CORTE = 2
        settings.CONSELHO_FISCAL_PERCENTUAL_AMOSTRA = 50
        settings.CONSELHO_FISCAL_PESOS_RISCO = {"credor_novo": 0}
        arriscado = _processo(builder)
        registrar_avisos(arriscado, ["aviso"], personas["operador"].user)
        for _ in range(6):
            _processo(builder)
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        reuniao.refresh_from_db()
        assert reuniao.modo_revisao == "risco" and reuniao.semente_amostra
        assert _analise(arriscado).motivo_selecao == AnaliseConselho.MOTIVO_RISCO
        amostra = set(reuniao.analises.filter(motivo_selecao="amostra").values_list("pk", flat=True))
        assert len(amostra) == 3
        assert reuniao.analises.filter(selecionada=False).count() == 3

        # A mesma semente reproduz a mesma amostra.
        reuniao.analises.update(selecionada=True, motivo_selecao="integral")
        risco_conselho.selecionar(reuniao)
        assert set(reuniao.analises.filter(motivo_selecao="amostra").values_list("pk", flat=True)) == amostra

    def test_fora_da_amostra_nao_recebe_relator_e_nao_bloqueia(self, builder, reuniao, conselho, settings):
        settings.CONSELHO_FISCAL_MODO = "risco"
        settings.CONSELHO_FISCAL_PERCENTUAL_AMOSTRA = 0
        settings.CONSELHO_FISCAL_ANALISE_POR_RELATOR = True
        settings.CONSELHO_FISCAL_PESOS_RISCO = {"credor_novo": 0}
        processo = _processo(builder)
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        servico.distribuir(reuniao, conselho["presidente"].user)
        analise = _analise(processo)
        assert not analise.selecionada and analise.relator_id is None
        with pytest.raises(ValidationError):
            servico.atribuir_relator(analise, conselho["ana"].membro, conselho["presidente"].user)
        conselho["presidente"].post(reverse("pagamentos:aprovar_conselho_action", args=[processo.pk]))
        assert status_de(processo) == S.APROVADO_PENDENTE_ARQUIVAMENTO
        assert servico.pendencias_para_concluir(reuniao) == []


class TestDistribuicaoPorRisco:
    def test_espalha_os_de_maior_risco(self, builder, reuniao, conselho, personas, settings):
        settings.CONSELHO_FISCAL_PESOS_RISCO = {"credor_novo": 0}
        reuniao.criterio_distribuicao = ReuniaoConselhoFiscal.CRITERIO_RISCO
        reuniao.save(update_fields=["criterio_distribuicao"])
        arriscados = [_processo(builder) for _ in range(3)]
        for p in arriscados:
            registrar_avisos(p, ["aviso"], personas["operador"].user)
        for _ in range(3):
            _processo(builder, valor="99000.00")  # valor alto, sem risco: no critério igual iriam primeiro
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        servico.distribuir(reuniao, conselho["presidente"].user)
        relatores = {_analise(p).relator_id for p in arriscados}
        assert len(relatores) == 3, "cada relator recebe um dos processos de risco"


class TestDossie:
    def test_pdf_e_planilha(self, builder, reuniao, conselho, personas):
        processo = _processo(builder)
        registrar_avisos(processo, ["Vencimento próximo."], personas["operador"].user)
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        servico.distribuir(reuniao, conselho["presidente"].user)

        pdf = conselho["ana"].get(reverse("pagamentos:dossie_reuniao_pdf_detail", args=[reuniao.pk]))
        assert pdf.status_code == 200 and pdf["Content-Type"] == "application/pdf"
        assert pdf.content.startswith(b"%PDF")

        xlsx = conselho["ana"].get(reverse("pagamentos:dossie_reuniao_planilha_detail", args=[reuniao.pk]))
        assert xlsx.status_code == 200
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(xlsx.content))
        linhas = list(wb["Pauta"].iter_rows(values_only=True))
        assert linhas[1][0] == processo.pk
        assert any("Vencimento próximo." in (r[2] or "") for r in wb["Exceções"].iter_rows(values_only=True))

    def test_dossie_exige_conselho(self, reuniao, personas):
        url = reverse("pagamentos:dossie_reuniao_pdf_detail", args=[reuniao.pk])
        assert personas["operador"].get(url).status_code == 403

    def test_totais(self, builder, reuniao, conselho):
        _processo(builder, valor="100.00")
        _processo(builder, valor="250.00")
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        soma = dossie_conselho.totais(dossie_conselho.linhas(reuniao))
        assert soma["quantidade"] == 2 and soma["valor"] == Decimal("350.00")


class TestParecer:
    def _parecer(self, nome="parecer.pdf"):
        return SimpleUploadedFile(nome, pdf_bytes(), content_type="application/pdf")

    def test_parecer_exige_100_por_cento(self, builder, reuniao, conselho):
        _processo(builder)
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        servico.distribuir(reuniao, conselho["presidente"].user)
        with pytest.raises(ValidationError, match="sem análise conclusiva"):
            servico.registrar_parecer(reuniao, numero="01/2026", arquivo=self._parecer(),
                                      usuario=conselho["presidente"].user)

    def test_parecer_aprova_em_lote_e_conclui(self, builder, reuniao, conselho, settings):
        settings.CONSELHO_FISCAL_ANALISE_POR_RELATOR = True
        processos = [_processo(builder) for _ in range(3)]
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        servico.distribuir(reuniao, conselho["presidente"].user)
        _registrar_todas(reuniao, conselho)

        resposta = conselho["presidente"].post(
            reverse("pagamentos:registrar_parecer_reuniao_action", args=[reuniao.pk]),
            {"parecer_numero": "01/2026", "parecer_assinado": self._parecer()}, follow=True)
        assert any("3 processo(s) aprovado(s)" in m for m in mensagens(resposta))
        for p in processos:
            assert status_de(p) == S.APROVADO_PENDENTE_ARQUIVAMENTO
            registro = TransicaoRegistro.do_objeto(p).get(transicao="aprovar_conselho")
            assert registro.dados["parecer_conselho"] == "01/2026"
        reuniao.refresh_from_db()
        assert reuniao.status == StatusReuniaoConselho.CONCLUIDA
        assert reuniao.parecer_numero == "01/2026" and reuniao.parecer_assinado

    def test_parecer_recusa_arquivo_que_nao_e_pdf(self, builder, reuniao, conselho):
        with pytest.raises(ValidationError, match="PDF"):
            servico.registrar_parecer(reuniao, numero="1", arquivo=self._parecer("parecer.docx"),
                                      usuario=conselho["presidente"].user)

    def test_diligencia_impede_parecer(self, builder, reuniao, conselho):
        processo = _processo(builder)
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        servico.distribuir(reuniao, conselho["presidente"].user)
        a = _analise(processo)
        relator = next(p for p in conselho.values() if p.membro.pk == a.relator_id)
        servico.registrar_analise(a, situacao="diligencia", observacao="Falta contrato.", usuario=relator.user)
        with pytest.raises(ValidationError):
            servico.registrar_parecer(reuniao, numero="1", arquivo=self._parecer(), usuario=conselho["presidente"].user)
        assert status_de(processo) == S.CONTABILIZADO_CONSELHO

    def test_so_presidencia_registra_parecer(self, reuniao, conselho):
        url = reverse("pagamentos:registrar_parecer_reuniao_action", args=[reuniao.pk])
        assert conselho["ana"].post(url, {"parecer_numero": "1"}).status_code == 403
