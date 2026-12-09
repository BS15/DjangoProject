"""Telas da presidência e dos relatores do Conselho Fiscal: o que cada botão aceita e recusa.

Complementa os testes de serviço (test_conselho_fiscal_colegiado.py e test_conselho_risco_dossie.py)
pelo caminho das telas: cadastro de membros, período e critério da reunião, pauta, distribuição,
troca de relator, recálculo de risco, conclusão, análise pelo relator e as recusas de acesso.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import (
    AnaliseConselho,
    EstadoProcesso,
    MembroConselhoFiscal,
    StatusReuniaoConselho,
)
from apps.pagamentos.services import conselho_fiscal as servico
from tests.conftest import mensagens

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
    r = builder.reuniao(numero=40)
    r.periodo_inicio, r.periodo_fim = date(2026, 1, 1), date(2026, 3, 31)
    r.save(update_fields=["periodo_inicio", "periodo_fim"])
    return r


def _processo(builder, valor="1000.00", **kw):
    processo = builder.em_status(S.CONTABILIZADO_CONSELHO, valor=Decimal(valor), **kw)
    processo.reuniao_conselho = None
    processo.save(update_fields=["reuniao_conselho"])
    return processo


def _post(persona, rota, *args, **dados):
    return persona.post(reverse(f"pagamentos:{rota}", args=args), dados, follow=True)


def _texto(resposta):
    return " ".join(mensagens(resposta))


# ------------------------------------------------------------------------------------------- membros
class TestMembros:
    def test_inclui_edita_e_desativa(self, conselho, persona_factory):
        presidente = conselho["presidente"]
        suplente = persona_factory("carla", grupos=[GRUPO])
        assert presidente.get(reverse("pagamentos:membros_conselho_list")).status_code == 200

        resposta = _post(presidente, "salvar_membro_conselho_action", usuario=suplente.user.pk, funcao="suplente",
                         inicio_mandato="2026-01-01", fim_mandato="2027-12-31")
        assert "salvo" in _texto(resposta)
        membro = MembroConselhoFiscal.objects.get(usuario=suplente.user)
        assert membro.ativo and membro.funcao == "suplente" and not membro.participa_distribuicao

        _post(presidente, "salvar_membro_conselho_action", membro=membro.pk, funcao="titular",
              inicio_mandato="2026-01-01", participa_distribuicao="on", ativo_presente="1")
        membro.refresh_from_db()
        assert membro.funcao == "titular" and membro.participa_distribuicao
        assert not membro.ativo and membro.fim_mandato is None  # checkbox "ativo" desmarcado

    def test_recusa_sem_inicio_ou_com_data_invalida(self, conselho, persona_factory):
        outro = persona_factory("davi", grupos=[GRUPO])
        presidente = conselho["presidente"]
        assert "início do mandato" in _texto(_post(presidente, "salvar_membro_conselho_action", usuario=outro.user.pk))
        assert "Data inválida" in _texto(_post(presidente, "salvar_membro_conselho_action", usuario=outro.user.pk,
                                               inicio_mandato="31/01/2026"))
        assert not MembroConselhoFiscal.objects.filter(usuario=outro.user).exists()

    def test_titular_ve_mas_nao_cadastra(self, conselho, persona_factory):
        outro = persona_factory("eva")
        ana = conselho["ana"]
        assert ana.get(reverse("pagamentos:membros_conselho_list")).status_code == 200
        resposta = ana.post(reverse("pagamentos:salvar_membro_conselho_action"),
                            {"usuario": outro.user.pk, "inicio_mandato": "2026-01-01"})
        assert resposta.status_code == 403

    def test_quem_nao_e_do_conselho_nao_entra(self, personas):
        assert personas["operador"].get(reverse("pagamentos:membros_conselho_list")).status_code == 403
        assert personas["operador"].get(reverse("pagamentos:minha_parte_conselho_list")).status_code == 403

    def test_anonimo_vai_para_o_login(self, client):
        resposta = client.get(reverse("pagamentos:minha_parte_conselho_list"))
        assert resposta.status_code == 302 and "login" in resposta.url


# ---------------------------------------------------------------------------------- período e pauta
class TestPeriodoEPauta:
    def test_periodo_e_criterio(self, conselho, reuniao):
        presidente = conselho["presidente"]
        _post(presidente, "definir_periodo_reuniao_action", reuniao.pk, periodo_inicio="2026-04-01",
              periodo_fim="2026-06-30", criterio_distribuicao="manual")
        reuniao.refresh_from_db()
        assert (reuniao.periodo_inicio, reuniao.periodo_fim) == (date(2026, 4, 1), date(2026, 6, 30))
        assert reuniao.criterio_distribuicao == "manual"

        assert "anterior ao início" in _texto(_post(presidente, "definir_periodo_reuniao_action", reuniao.pk,
                                                    periodo_inicio="2026-06-30", periodo_fim="2026-04-01"))
        assert "Critério de distribuição inválido" in _texto(_post(
            presidente, "definir_periodo_reuniao_action", reuniao.pk, periodo_inicio="2026-04-01",
            periodo_fim="2026-06-30", criterio_distribuicao="sorteio"))

    def test_pauta_sem_periodo_explica(self, conselho, builder):
        sem_periodo = builder.reuniao(numero=41)
        resposta = _post(conselho["presidente"], "montar_pauta_periodo_action", sem_periodo.pk)
        assert "Informe o período" in _texto(resposta)

    def test_pauta_distribuicao_e_troca_de_relator(self, conselho, reuniao, builder):
        presidente = conselho["presidente"]
        for i in range(4):
            _processo(builder, valor=f"{100 + i}.00")
        assert "4 processo(s) do período" in _texto(_post(presidente, "montar_pauta_periodo_action", reuniao.pk))
        assert "distribuído(s)" in _texto(_post(presidente, "distribuir_pauta_action", reuniao.pk))
        assert not reuniao.analises.filter(relator__isnull=True).exists()

        analise = reuniao.analises.first()
        destino = conselho["bruno"].membro if analise.relator_id != conselho["bruno"].membro.pk \
            else conselho["ana"].membro
        assert "atribuído a" in _texto(_post(presidente, "atribuir_relator_action", analise.pk, relator=destino.pk))
        analise.refresh_from_db()
        assert analise.relator_id == destino.pk

    def test_distribuicao_avisa_quando_todos_estao_impedidos(self, conselho, reuniao, builder):
        presidente = conselho["presidente"]
        processo = _processo(builder, credor=builder.credor(usuario=conselho["ana"].user))
        for nome in ("presidente", "bruno"):
            membro = conselho[nome].membro
            membro.participa_distribuicao = False
            membro.save(update_fields=["participa_distribuicao"])
        _post(presidente, "montar_pauta_periodo_action", reuniao.pk)
        resposta = _post(presidente, "distribuir_pauta_action", reuniao.pk)
        assert f"#{processo.pk}" in _texto(resposta) and "Sem relator desimpedido" in _texto(resposta)

    def test_recalcular_risco_nos_dois_modos(self, conselho, reuniao, builder, settings):
        presidente = conselho["presidente"]
        for i in range(4):
            _processo(builder, valor=f"{100 + i}.00")
        _post(presidente, "montar_pauta_periodo_action", reuniao.pk)
        assert "Revisão integral" in _texto(_post(presidente, "recalcular_risco_reuniao_action", reuniao.pk))

        settings.CONSELHO_FISCAL_MODO = "risco"
        settings.CONSELHO_FISCAL_PERCENTUAL_AMOSTRA = 50
        reuniao.modo_revisao = ""
        reuniao.save(update_fields=["modo_revisao"])
        texto = _texto(_post(presidente, "recalcular_risco_reuniao_action", reuniao.pk))
        assert "processo(s) para análise" in texto and "semente" in texto

    def test_reuniao_concluida_nao_aceita_mudancas(self, conselho, reuniao):
        reuniao.status = StatusReuniaoConselho.CONCLUIDA
        reuniao.save(update_fields=["status"])
        presidente = conselho["presidente"]
        assert "Reunião concluída" in _texto(_post(presidente, "definir_periodo_reuniao_action", reuniao.pk,
                                                   periodo_inicio="2026-01-01", periodo_fim="2026-03-31"))
        assert "concluída" in _texto(_post(presidente, "recalcular_risco_reuniao_action", reuniao.pk))
        assert "já concluída" in _texto(_post(presidente, "concluir_reuniao_action", reuniao.pk))

    def test_concluir_lista_o_que_falta(self, conselho, reuniao, builder):
        presidente = conselho["presidente"]
        _processo(builder)
        _post(presidente, "montar_pauta_periodo_action", reuniao.pk)
        texto = _texto(_post(presidente, "concluir_reuniao_action", reuniao.pk))
        assert "sem análise conclusiva" in texto and "sem relator" in texto
        reuniao.refresh_from_db()
        assert reuniao.status != StatusReuniaoConselho.CONCLUIDA

    @pytest.mark.parametrize("rota", ["montar_pauta_periodo_action", "distribuir_pauta_action",
                                      "concluir_reuniao_action", "recalcular_risco_reuniao_action"])
    def test_so_a_presidencia(self, rota, conselho, reuniao):
        assert conselho["ana"].post(reverse(f"pagamentos:{rota}", args=[reuniao.pk])).status_code == 403


# ------------------------------------------------------------------------------------- relator
class TestRelator:
    def _distribuida(self, conselho, reuniao, builder, n=3):
        for i in range(n):
            _processo(builder, valor=f"{200 + i}.00")
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        servico.distribuir(reuniao, conselho["presidente"].user)

    def test_minha_parte_lista_so_as_minhas(self, conselho, reuniao, builder):
        self._distribuida(conselho, reuniao, builder)
        ana = conselho["ana"]
        tela = ana.get(reverse("pagamentos:minha_parte_conselho_list"))
        minhas = set(AnaliseConselho.objects.filter(relator=ana.membro).values_list("pk", flat=True))
        assert {a.pk for a in tela.context["analises"]} == minhas
        assert len(tela.context["pendentes"]) == len(minhas)

    def test_sem_mandato_ve_tela_vazia(self, persona_factory):
        sem_mandato = persona_factory("ex", perms=["pagamentos.pode_auditar_conselho"])
        tela = sem_mandato.get(reverse("pagamentos:minha_parte_conselho_list"))
        assert tela.status_code == 200 and tela.context["membro"] is None and not list(tela.context["analises"])

    def test_registrar_pela_tela_e_voltar_ao_processo(self, conselho, reuniao, builder):
        self._distribuida(conselho, reuniao, builder)
        ana = conselho["ana"]
        analise = AnaliseConselho.objects.filter(relator=ana.membro).first()
        url = reverse("pagamentos:registrar_analise_conselho_action", args=[analise.pk])

        resposta = ana.post(url, {"situacao": "com_ressalva", "observacao": "", "voltar": "processo"}, follow=True)
        assert "Descreva a ressalva" in _texto(resposta)
        resposta = ana.post(url, {"situacao": "com_ressalva", "observacao": "Falta atesto.", "voltar": "processo"})
        assert resposta.url == reverse("pagamentos:conselho_processo_detail", args=[analise.processo_id])
        analise.refresh_from_db()
        assert analise.situacao == "com_ressalva" and analise.analisado_por == ana.user

    def test_outro_conselheiro_nao_registra_a_analise_alheia(self, conselho, reuniao, builder):
        self._distribuida(conselho, reuniao, builder)
        analise = AnaliseConselho.objects.filter(relator=conselho["ana"].membro).first()
        resposta = conselho["bruno"].post(reverse("pagamentos:registrar_analise_conselho_action", args=[analise.pk]),
                                          {"situacao": "sem_ressalvas"}, follow=True)
        assert "O relator do processo" in _texto(resposta)
        analise.refresh_from_db()
        assert analise.situacao == AnaliseConselho.PENDENTE

    def test_situacao_invalida(self, conselho, reuniao, builder):
        self._distribuida(conselho, reuniao, builder)
        ana = conselho["ana"]
        analise = AnaliseConselho.objects.filter(relator=ana.membro).first()
        resposta = ana.post(reverse("pagamentos:registrar_analise_conselho_action", args=[analise.pk]),
                            {"situacao": "pendente"}, follow=True)
        assert "Escolha a situação" in _texto(resposta)
