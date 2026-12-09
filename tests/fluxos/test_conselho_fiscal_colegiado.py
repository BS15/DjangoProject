"""Conselho Fiscal com N conselheiros (plano de integração, fase B; seções 7.2, 7.3 e 7.8).

Cobre: mandatos, pauta completa do período, distribuição igual com impedimento, troca manual de
relator, "minha parte", análise só pelo relator, guarda ligada por configuração e a regra dos 100%
para concluir a reunião.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.pagamentos.domain_models import (
    AnaliseConselho,
    EstadoProcesso,
    MembroConselhoFiscal,
    StatusReuniaoConselho,
)
from apps.pagamentos.services import conselho_fiscal as servico
from tests.conftest import mensagens, status_de

pytestmark = pytest.mark.django_db

S = EstadoProcesso
GRUPO = "CONSELHEIRO(A) FISCAL"
INICIO = date(2026, 1, 1)


@pytest.fixture
def conselho(persona_factory):
    """Presidente + 2 titulares, todos com mandato vigente e no grupo do Conselho."""
    pessoas = {}
    for nome, funcao in (("presidente", MembroConselhoFiscal.PRESIDENTE), ("ana", MembroConselhoFiscal.TITULAR),
                         ("bruno", MembroConselhoFiscal.TITULAR)):
        persona = persona_factory(nome, grupos=[GRUPO])
        persona.membro = MembroConselhoFiscal.objects.create(usuario=persona.user, funcao=funcao,
                                                             inicio_mandato=INICIO)
        pessoas[nome] = persona
    return pessoas


@pytest.fixture
def reuniao(builder):
    r = builder.reuniao(numero=77)
    r.periodo_inicio, r.periodo_fim = date(2026, 1, 1), date(2026, 3, 31)
    r.save(update_fields=["periodo_inicio", "periodo_fim"])
    return r


def _processo_do_periodo(builder, valor="1000.00", **kw):
    """Processo contabilizado aguardando o Conselho, pago no período, ainda sem reunião."""
    processo = builder.em_status(S.CONTABILIZADO_CONSELHO, valor=Decimal(valor), **kw)
    processo.reuniao_conselho = None
    processo.save(update_fields=["reuniao_conselho"])
    return processo


def _pauta_distribuida(builder, reuniao, conselho, n=3):
    processos = [_processo_do_periodo(builder, valor=f"{1000 + i}.00") for i in range(n)]
    servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
    servico.distribuir(reuniao, conselho["presidente"].user)
    return processos


class TestMandato:
    def test_vigentes_respeita_inicio_fim_e_ativo(self, conselho):
        ana = conselho["ana"].membro
        ana.fim_mandato = date(2026, 6, 30)
        ana.save()
        bruno = conselho["bruno"].membro
        bruno.ativo = False
        bruno.save()
        vigentes_julho = set(MembroConselhoFiscal.objects.vigentes(date(2026, 7, 1)))
        assert vigentes_julho == {conselho["presidente"].membro}
        assert ana in MembroConselhoFiscal.objects.vigentes(date(2026, 6, 30))
        assert not MembroConselhoFiscal.objects.vigentes(date(2025, 12, 31)).exists()

    def test_fim_antes_do_inicio_e_invalido(self, conselho):
        membro = conselho["ana"].membro
        membro.fim_mandato = INICIO - timedelta(days=1)
        with pytest.raises(ValidationError):
            membro.full_clean()

    def test_presidente_cadastra_membro_e_titular_nao(self, conselho, persona_factory):
        novo = persona_factory("carla")
        url = reverse("pagamentos:salvar_membro_conselho_action")
        dados = {"usuario": novo.user.pk, "funcao": "suplente", "inicio_mandato": "2026-01-01"}
        assert conselho["ana"].post(url, dados).status_code == 403
        conselho["presidente"].post(url, dados)
        membro = MembroConselhoFiscal.objects.get(usuario=novo.user)
        assert membro.funcao == "suplente" and membro.ativo
        assert not membro.participa_distribuicao  # checkbox não enviado

    def test_tela_de_membros(self, conselho):
        resposta = conselho["ana"].get(reverse("pagamentos:membros_conselho_list"))
        assert resposta.status_code == 200
        assert len(resposta.context["membros"]) == 3


class TestPautaDoPeriodo:
    def test_pauta_traz_todos_os_processos_pagos_no_periodo(self, builder, reuniao, conselho):
        dentro = [_processo_do_periodo(builder) for _ in range(2)]
        fora = _processo_do_periodo(builder)
        type(fora).objects.filter(pk=fora.pk).update(data_pagamento=date(2026, 4, 2))
        assert servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user) == 2
        assert set(reuniao.processos_em_pauta.all()) == set(dentro)
        assert reuniao.analises.count() == 2
        assert not servico.fora_da_pauta(reuniao).exists()

    def test_pauta_do_periodo_exige_periodo(self, builder, reuniao, conselho):
        reuniao.periodo_inicio = None
        reuniao.save(update_fields=["periodo_inicio"])
        with pytest.raises(ValidationError):
            servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)

    def test_pauta_manual_tambem_cria_analises(self, builder, reuniao, personas):
        processo = _processo_do_periodo(builder)
        personas["admin"].post(reverse("pagamentos:montar_pauta_reuniao_action", args=[reuniao.pk]),
                               {"processos_selecionados": [processo.pk]})
        processo.refresh_from_db()
        assert processo.reuniao_conselho_id == reuniao.pk
        assert AnaliseConselho.objects.filter(reuniao=reuniao, processo=processo).exists()


class TestDistribuicao:
    def test_distribuicao_igual(self, builder, reuniao, conselho):
        _pauta_distribuida(builder, reuniao, conselho, n=6)
        cargas = sorted(linha["total"] for linha in servico.carga_por_relator(reuniao))
        assert cargas == [2, 2, 2]

    def test_conselheiro_nunca_relata_processo_em_que_e_beneficiario(self, builder, reuniao, conselho):
        ana = conselho["ana"]
        credor_ana = builder.credor(usuario=ana.user)
        processos = [_processo_do_periodo(builder, credor=credor_ana) for _ in range(4)]
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        resultado = servico.distribuir(reuniao, conselho["presidente"].user)
        assert resultado == {"distribuidos": 4, "sem_relator": []}
        relatores = set(AnaliseConselho.objects.filter(processo__in=processos).values_list("relator", flat=True))
        assert ana.membro.pk not in relatores

    def test_sem_membro_desimpedido_fica_sem_relator(self, builder, reuniao, conselho):
        # Só a Ana recebe processos e ela é a credora.
        MembroConselhoFiscal.objects.exclude(pk=conselho["ana"].membro.pk).update(participa_distribuicao=False)
        processo = _processo_do_periodo(builder, credor=builder.credor(usuario=conselho["ana"].user))
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        assert servico.distribuir(reuniao, conselho["presidente"].user)["sem_relator"] == [processo.pk]

    def test_troca_manual_para_impedido_e_recusada(self, builder, reuniao, conselho):
        processo = _processo_do_periodo(builder, credor=builder.credor(usuario=conselho["bruno"].user))
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        servico.distribuir(reuniao, conselho["presidente"].user)
        analise = AnaliseConselho.objects.get(processo=processo)
        with pytest.raises(ValidationError):
            servico.atribuir_relator(analise, conselho["bruno"].membro, conselho["presidente"].user)
        resposta = conselho["presidente"].post(reverse("pagamentos:atribuir_relator_action", args=[analise.pk]),
                                               {"relator": conselho["bruno"].membro.pk})
        assert resposta.status_code == 302
        analise.refresh_from_db()
        assert analise.relator_id != conselho["bruno"].membro.pk

    def test_so_presidencia_distribui(self, builder, reuniao, conselho):
        url = reverse("pagamentos:distribuir_pauta_action", args=[reuniao.pk])
        assert conselho["ana"].post(url).status_code == 403
        assert conselho["presidente"].post(url).status_code == 302


class TestAnalise:
    def test_minha_parte_lista_so_os_processos_do_relator(self, builder, reuniao, conselho):
        _pauta_distribuida(builder, reuniao, conselho, n=3)
        resposta = conselho["ana"].get(reverse("pagamentos:minha_parte_conselho_list"))
        assert resposta.status_code == 200
        assert [a.relator_id for a in resposta.context["analises"]] == [conselho["ana"].membro.pk]

    def test_so_o_relator_registra_a_analise(self, builder, reuniao, conselho):
        _pauta_distribuida(builder, reuniao, conselho, n=3)
        analise = AnaliseConselho.objects.get(relator=conselho["ana"].membro)
        with pytest.raises(PermissionDenied):
            servico.registrar_analise(analise, situacao="sem_ressalvas", observacao="", usuario=conselho["bruno"].user)
        servico.registrar_analise(analise, situacao="sem_ressalvas", observacao="", usuario=conselho["ana"].user)
        analise.refresh_from_db()
        assert analise.concluida and analise.analisado_por == conselho["ana"].user
        reuniao.refresh_from_db()
        assert reuniao.status == StatusReuniaoConselho.EM_ANALISE

    def test_ressalva_e_diligencia_exigem_observacao(self, builder, reuniao, conselho):
        _pauta_distribuida(builder, reuniao, conselho, n=3)
        analise = AnaliseConselho.objects.get(relator=conselho["ana"].membro)
        for situacao in ("com_ressalva", "diligencia"):
            with pytest.raises(ValidationError):
                servico.registrar_analise(analise, situacao=situacao, observacao=" ", usuario=conselho["ana"].user)

    def test_mandato_vencido_nao_registra(self, builder, reuniao, conselho):
        _pauta_distribuida(builder, reuniao, conselho, n=3)
        analise = AnaliseConselho.objects.get(relator=conselho["ana"].membro)
        MembroConselhoFiscal.objects.filter(pk=conselho["ana"].membro.pk).update(fim_mandato=date(2026, 1, 31))
        with pytest.raises(PermissionDenied):
            servico.registrar_analise(analise, situacao="sem_ressalvas", observacao="", usuario=conselho["ana"].user)

    def test_abrir_o_processo_registra_evidencia_de_apreciacao(self, builder, reuniao, conselho):
        _pauta_distribuida(builder, reuniao, conselho, n=3)
        analise = AnaliseConselho.objects.get(relator=conselho["ana"].membro)
        resposta = conselho["ana"].get(reverse("pagamentos:conselho_processo_detail", args=[analise.processo_id]))
        assert resposta.status_code == 200
        analise.refresh_from_db()
        assert analise.aberto_pela_primeira_vez_em is not None
        assert resposta.context["pode_registrar_analise"]

    def test_registro_pela_tela(self, builder, reuniao, conselho):
        _pauta_distribuida(builder, reuniao, conselho, n=3)
        analise = AnaliseConselho.objects.get(relator=conselho["ana"].membro)
        resposta = conselho["ana"].post(
            reverse("pagamentos:registrar_analise_conselho_action", args=[analise.pk]),
            {"situacao": "com_ressalva", "observacao": "Nota sem atesto do fiscal.", "voltar": "processo"},
        )
        assert resposta.url == reverse("pagamentos:conselho_processo_detail", args=[analise.processo_id])
        analise.refresh_from_db()
        assert analise.situacao == "com_ressalva"


class TestGuardaPorConfiguracao:
    def test_desligada_aprovacao_dispensa_analise(self, builder, reuniao, conselho, settings):
        settings.CONSELHO_FISCAL_ANALISE_POR_RELATOR = False
        processo = _pauta_distribuida(builder, reuniao, conselho, n=1)[0]
        conselho["ana"].post(reverse("pagamentos:aprovar_conselho_action", args=[processo.pk]))
        assert status_de(processo) == S.APROVADO_PENDENTE_ARQUIVAMENTO

    def test_ligada_aprovacao_exige_analise_registrada(self, builder, reuniao, conselho, settings):
        settings.CONSELHO_FISCAL_ANALISE_POR_RELATOR = True
        processo = _pauta_distribuida(builder, reuniao, conselho, n=1)[0]
        url = reverse("pagamentos:aprovar_conselho_action", args=[processo.pk])
        conselho["presidente"].post(url)
        assert status_de(processo) == S.CONTABILIZADO_CONSELHO
        analise = AnaliseConselho.objects.get(processo=processo)
        relator = next(p for p in conselho.values() if p.membro.pk == analise.relator_id)
        servico.registrar_analise(analise, situacao="diligencia", observacao="Falta contrato.", usuario=relator.user)
        conselho["presidente"].post(url)
        assert status_de(processo) == S.CONTABILIZADO_CONSELHO  # diligência não aprova
        servico.registrar_analise(analise, situacao="sem_ressalvas", observacao="", usuario=relator.user)
        conselho["presidente"].post(url)
        assert status_de(processo) == S.APROVADO_PENDENTE_ARQUIVAMENTO


class TestConclusao:
    def test_reuniao_so_conclui_com_100_por_cento(self, builder, reuniao, conselho):
        processos = _pauta_distribuida(builder, reuniao, conselho, n=3)
        presidente = conselho["presidente"]
        url = reverse("pagamentos:concluir_reuniao_action", args=[reuniao.pk])
        resposta = presidente.post(url, follow=True)
        assert any("sem análise conclusiva" in m for m in mensagens(resposta))
        reuniao.refresh_from_db()
        assert reuniao.status != StatusReuniaoConselho.CONCLUIDA

        por_membro = {p.membro.pk: p for p in conselho.values()}
        for analise in reuniao.analises.all():
            servico.registrar_analise(analise, situacao="sem_ressalvas", observacao="",
                                      usuario=por_membro[analise.relator_id].user)
        # Análises completas, mas os processos ainda aguardam a deliberação.
        assert any("aguardam a deliberação" in e for e in servico.pendencias_para_concluir(reuniao))
        for processo in processos:
            presidente.post(reverse("pagamentos:aprovar_conselho_action", args=[processo.pk]))
        # Um processo pago no período ficou fora da pauta: também impede.
        _processo_do_periodo(builder)
        assert any("fora da pauta" in e for e in servico.pendencias_para_concluir(reuniao))
        servico.montar_pauta_do_periodo(reuniao, presidente.user)
        servico.distribuir(reuniao, presidente.user)
        nova = reuniao.analises.get(situacao=AnaliseConselho.PENDENTE)
        servico.registrar_analise(nova, situacao="sem_ressalvas", observacao="",
                                  usuario=por_membro[nova.relator_id].user)
        presidente.post(reverse("pagamentos:aprovar_conselho_action", args=[nova.processo_id]))

        assert servico.pendencias_para_concluir(reuniao) == []
        presidente.post(url)
        reuniao.refresh_from_db()
        assert reuniao.status == StatusReuniaoConselho.CONCLUIDA
        assert reuniao.concluida_por == presidente.user

    def test_titular_nao_conclui(self, reuniao, conselho):
        assert conselho["ana"].post(reverse("pagamentos:concluir_reuniao_action", args=[reuniao.pk])).status_code == 403

    def test_tela_da_reuniao_mostra_presidencia_e_carga(self, builder, reuniao, conselho):
        _pauta_distribuida(builder, reuniao, conselho, n=3)
        resposta = conselho["presidente"].get(reverse("pagamentos:analise_reuniao_detail", args=[reuniao.pk]))
        assert resposta.status_code == 200
        assert resposta.context["pode_presidir"]
        assert b'id="card-presidencia"' in resposta.content
        assert len(resposta.context["carga"]) == 3


class TestAcoesDaPresidencia:
    """Validações das actions da presidência (lacunas do teste de mutação, avaliacao_estrutura_testes.md §5.1)."""

    def _definir(self, presidente, reuniao, **dados):
        url = reverse("pagamentos:definir_periodo_reuniao_action", args=[reuniao.pk])
        return mensagens(presidente.post(url, dados, follow=True))

    def test_define_periodo_e_criterio(self, reuniao, conselho):
        msgs = self._definir(conselho["presidente"], reuniao, periodo_inicio="2026-04-01",
                             periodo_fim="2026-06-30", criterio_distribuicao="risco")
        assert any("salvos" in m for m in msgs)
        reuniao.refresh_from_db()
        assert (reuniao.periodo_inicio, reuniao.periodo_fim) == (date(2026, 4, 1), date(2026, 6, 30))
        assert reuniao.criterio_distribuicao == "risco"

    def test_periodo_com_fim_antes_do_inicio_e_recusado(self, reuniao, conselho):
        msgs = self._definir(conselho["presidente"], reuniao, periodo_inicio="2026-06-30", periodo_fim="2026-04-01")
        assert any("anterior ao início" in m for m in msgs)
        reuniao.refresh_from_db()
        assert reuniao.periodo_fim == date(2026, 3, 31)

    def test_periodo_de_um_dia_e_aceito(self, reuniao, conselho):
        self._definir(conselho["presidente"], reuniao, periodo_inicio="2026-05-10", periodo_fim="2026-05-10")
        reuniao.refresh_from_db()
        assert reuniao.periodo_inicio == reuniao.periodo_fim == date(2026, 5, 10)

    def test_criterio_invalido_e_recusado(self, reuniao, conselho):
        msgs = self._definir(conselho["presidente"], reuniao, periodo_inicio="2026-01-01",
                             periodo_fim="2026-03-31", criterio_distribuicao="sorteio")
        assert any("Critério de distribuição inválido" in m for m in msgs)
        reuniao.refresh_from_db()
        assert reuniao.criterio_distribuicao == "igual"

    def test_data_invalida_e_recusada(self, reuniao, conselho):
        msgs = self._definir(conselho["presidente"], reuniao, periodo_inicio="31/01/2026", periodo_fim="2026-03-31")
        assert any("Data inválida" in m for m in msgs)

    def test_reuniao_concluida_nao_muda_periodo(self, reuniao, conselho):
        reuniao.status = StatusReuniaoConselho.CONCLUIDA
        reuniao.save(update_fields=["status"])
        msgs = self._definir(conselho["presidente"], reuniao, periodo_inicio="2026-04-01", periodo_fim="2026-06-30")
        assert any("Reunião concluída" in m for m in msgs)
        reuniao.refresh_from_db()
        assert reuniao.periodo_inicio == date(2026, 1, 1)

    def test_distribuir_pela_tela_avisa_processo_sem_relator(self, builder, reuniao, conselho):
        MembroConselhoFiscal.objects.exclude(pk=conselho["ana"].membro.pk).update(participa_distribuicao=False)
        livre = _processo_do_periodo(builder)
        impedido = _processo_do_periodo(builder, credor=builder.credor(usuario=conselho["ana"].user))
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        resposta = conselho["presidente"].post(reverse("pagamentos:distribuir_pauta_action", args=[reuniao.pk]),
                                               follow=True)
        msgs = mensagens(resposta)
        assert any(m == "1 processo(s) distribuído(s)." for m in msgs)
        assert any("Sem relator desimpedido" in m and f"#{impedido.pk}" in m for m in msgs)
        assert not any(f"#{livre.pk}" in m for m in msgs if "Sem relator" in m)

    def test_distribuir_sem_impedimento_nao_avisa(self, builder, reuniao, conselho):
        _processo_do_periodo(builder)
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        resposta = conselho["presidente"].post(reverse("pagamentos:distribuir_pauta_action", args=[reuniao.pk]),
                                               follow=True)
        assert not any("Sem relator" in m for m in mensagens(resposta))

    def test_recalcular_risco_informa_o_modo(self, builder, reuniao, conselho):
        _processo_do_periodo(builder)
        servico.montar_pauta_do_periodo(reuniao, conselho["presidente"].user)
        resposta = conselho["presidente"].post(
            reverse("pagamentos:recalcular_risco_reuniao_action", args=[reuniao.pk]), follow=True)
        msgs = [m for m in mensagens(resposta) if "Risco recalculado" in m]
        assert len(msgs) == 1
        assert ("semente" in msgs[0]) != ("Revisão integral" in msgs[0])

    def test_edicao_de_membro_desmarca_ativo(self, conselho):
        membro = conselho["bruno"].membro
        conselho["presidente"].post(reverse("pagamentos:salvar_membro_conselho_action"), {
            "membro": membro.pk, "funcao": "titular", "inicio_mandato": "2026-01-01", "ativo_presente": "1",
        })
        membro.refresh_from_db()
        assert not membro.ativo

    def test_membro_sem_inicio_de_mandato_e_recusado(self, conselho, persona_factory):
        novo = persona_factory("dora")
        resposta = conselho["presidente"].post(reverse("pagamentos:salvar_membro_conselho_action"),
                                               {"usuario": novo.user.pk, "funcao": "suplente"}, follow=True)
        assert any("início do mandato" in m for m in mensagens(resposta))
        assert not MembroConselhoFiscal.objects.filter(usuario=novo.user).exists()

    def test_tela_de_membros_so_para_o_conselho_e_presidencia_marcada(self, conselho, persona_factory):
        url = reverse("pagamentos:membros_conselho_list")
        assert persona_factory("fora_do_conselho").get(url).status_code == 403
        assert conselho["presidente"].get(url).context["pode_presidir"]
        assert not conselho["ana"].get(url).context["pode_presidir"]
