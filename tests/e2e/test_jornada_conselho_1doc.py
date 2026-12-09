"""Jornadas no navegador das entregas recentes: integração com o sistema de processos, valores a
receber e Conselho Fiscal com N conselheiros.

Os testes de serviço já cobrem as regras; aqui o que se prova é que os formulários das telas enviam
os campos certos (nomes, arquivos, caixas de "Estou ciente") e que cada papel chega ao botão que precisa:

1. Integrações → caixa de entrada: cria uma demanda no sistema falso pela tela, sincroniza, assume a
   triagem e devolve com justificativa; a devolução chega ao sistema externo.
2. Valores a receber: libera a cobrança sem contraditório (justificativa + ciente) e registra o
   recebimento com comprovante; o valor fica quitado.
3. Conselho: a presidência define período, monta a pauta e distribui; o relator registra a análise na
   tela do processo; a presidência envia o parecer para assinatura e o parecer assinado aprova a pauta.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.demandas.models import Demanda
from apps.pagamentos.domain_models import (
    AnaliseConselho,
    EstadoProcesso,
    MembroConselhoFiscal,
)
from apps.pagamentos.integracao_sistema_processos import verificar_pareceres
from apps.valores_receber import services as valores
from apps.valores_receber.models import ValorAReceber
from commons.integracoes import fila
from commons.integracoes.models import ReferenciaExterna, RegistroSistemaFalso
from commons.integracoes.sistema_processos.falso import SistemaProcessosFalso
from tests.conftest import pdf_bytes, status_de
from tests.e2e.navegador_django import navegador

pytestmark = pytest.mark.django_db

S = EstadoProcesso
FALSO = "commons.integracoes.sistema_processos.falso.SistemaProcessosFalso"


@pytest.fixture(autouse=True)
def sistema_falso(settings):
    settings.SISTEMA_PROCESSOS_BACKEND = FALSO
    settings.SISTEMA_PROCESSOS_ENVIAR_NA_HORA = False  # o envio é feito depois, pelo "cron" do teste
    SistemaProcessosFalso.limpar_falhas()
    yield
    SistemaProcessosFalso.limpar_falhas()


def _pdf(nome):
    return {"name": nome, "mimeType": "application/pdf", "buffer": pdf_bytes()}


# ---------------------------------------------------------------------------------- 1. integrações
def test_demanda_simulada_sincronizada_e_devolvida(persona_factory):
    triagem = persona_factory("triagem_e2e", perms=[
        "integracoes.pode_administrar_integracoes", "demandas.pode_triar_demandas",
        "demandas.pode_visualizar_demandas"])

    with navegador(triagem.client) as nav:
        pagina = nav.abrir(reverse("integracoes:painel"))
        page = pagina.page
        page.fill("input[name=assunto]", "Boleto de água - março")
        page.fill("input[name=remetente]", "Setor Administrativo")
        pagina.agir("anexa o PDF", page.set_input_files, "input[name=arquivo]", _pdf("agua.pdf"))
        pagina.agir("cria a demanda", page.click, "text=Criar demanda")
        assert "criada no sistema falso" in page.inner_text("body")
        pagina.agir("sincroniza", page.click, "#btn-sincronizar")
        assert "Demandas: 1 nova(s)" in page.inner_text("body")
        pagina.assert_sem_problemas()

        demanda = Demanda.objects.get(origem="sistema_processos")
        pagina = nav.abrir(reverse("demandas:caixa_entrada"))
        page = pagina.page
        assert "Boleto de água - março" in page.inner_text("body")
        pagina = nav.abrir(reverse("demandas:detalhe", args=[demanda.pk]))
        page = pagina.page
        if page.query_selector("#form-assumir"):
            pagina.agir("assume a triagem", page.click, "#form-assumir button")
        page.fill("#form-devolver textarea[name=justificativa]", "Falta o código de barras do boleto.")
        pagina.agir("devolve", page.click, "#form-devolver button")
        pagina.assert_sem_problemas()

    demanda.refresh_from_db()
    assert demanda.estado == "devolvida"
    fila.enviar_pendentes()
    externo = RegistroSistemaFalso.objects.get(identificador=demanda.id_externo)
    assert externo.situacao == "devolvida"
    assert externo.historico[-1]["justificativa"] == "Falta o código de barras do boleto."


# ----------------------------------------------------------------------------- 2. valores a receber
def test_cobranca_sem_contraditorio_e_recebimento_pela_tela(personas, builder):
    operador = personas["operador"]
    processo = builder.em_status(S.PAGO_EM_CONFERENCIA)
    valor = valores.criar_valor_a_receber(
        processo=processo, motivo=ValorAReceber.MOTIVO_PAGAMENTO_A_MAIOR, valor=Decimal("75.00"),
        descricao="Tarifa cobrada em duplicidade.", usuario=operador.user, devedor=processo.credor)

    with navegador(operador.client) as nav:
        pagina = nav.abrir(reverse("valores_receber:detalhe", args=[valor.pk]))
        page = pagina.page
        page.fill("#form-dispensar [name=justificativa]", "O credor reconheceu e vai devolver por depósito.")
        page.check("#form-dispensar [name=ciente]")
        pagina.agir("libera a cobrança", page.click, "#form-dispensar button")
        pagina.assert_sem_problemas()

        page.fill("#form-recebimento [name=valor]", "75.00")
        page.fill("#form-recebimento [name=data]", timezone.localdate().isoformat())
        pagina.agir("anexa comprovante", page.set_input_files, "#form-recebimento [name=comprovante]",
                    _pdf("deposito.pdf"))
        pagina.agir("registra o recebimento", page.click, "#form-recebimento button")
        pagina.assert_sem_problemas()
        assert "RECEBIDO" in page.inner_text("body")

    valor.refresh_from_db()
    assert valor.estado == "recebido" and valor.recebimentos.count() == 1


# ----------------------------------------------------------------------------------- 3. conselho
def test_presidencia_distribui_relator_analisa_e_parecer_assinado_aprova(persona_factory, builder, personas):
    conselho = {}
    for nome, funcao in (("pres_e2e", MembroConselhoFiscal.PRESIDENTE), ("ana_e2e", MembroConselhoFiscal.TITULAR)):
        persona = persona_factory(nome, grupos=["CONSELHEIRO(A) FISCAL"])
        persona.membro = MembroConselhoFiscal.objects.create(usuario=persona.user, funcao=funcao,
                                                             inicio_mandato=date(2026, 1, 1))
        conselho[nome] = persona
    presidente = conselho["pres_e2e"]
    presidente.membro.participa_distribuicao = False  # só a relatora recebe processos
    presidente.membro.save(update_fields=["participa_distribuicao"])
    processo = builder.em_status(S.CONTABILIZADO_CONSELHO, com_lastro=False)
    processo.reuniao_conselho = None
    processo.save(update_fields=["reuniao_conselho"])
    reuniao = builder.reuniao(numero=33)
    url_reuniao = reverse("pagamentos:analise_reuniao_detail", kwargs={"reuniao_id": reuniao.pk})

    # Presidência: período, pauta completa e distribuição.
    with navegador(presidente.client) as nav:
        pagina = nav.abrir(url_reuniao)
        page = pagina.page
        page.fill("#form-periodo [name=periodo_inicio]", "2026-01-01")
        page.fill("#form-periodo [name=periodo_fim]", "2026-03-31")
        pagina.agir("salva período", page.click, "#form-periodo button")
        pagina.agir("monta a pauta do período", page.click, "#form-pauta-periodo button")
        assert "1 processo(s) do período" in page.inner_text("body")
        pagina.agir("distribui", page.click, "#form-distribuir button")
        assert "1 processo(s) distribuído(s)" in page.inner_text("body")
        pagina.assert_sem_problemas()

    analise = AnaliseConselho.objects.get(processo=processo)
    assert analise.relator_id == conselho["ana_e2e"].membro.pk

    # Relatora: "minha parte" leva ao processo, onde registra a análise.
    with navegador(conselho["ana_e2e"].client) as nav:
        pagina = nav.abrir(reverse("pagamentos:minha_parte_conselho_list"))
        page = pagina.page
        pagina.agir("abre o processo", page.click, "text=Analisar")
        page.wait_for_selector("#form-analise")
        page.check("#form-analise input[name=situacao][value=sem_ressalvas]")
        pagina.agir("registra a análise", page.click, "#form-analise button")
        assert "registrada" in page.inner_text("body")
        pagina.assert_sem_problemas()

    analise.refresh_from_db()
    assert analise.situacao == "sem_ressalvas"

    # Presidência: envia o parecer para assinatura no sistema de processos.
    with navegador(presidente.client) as nav:
        pagina = nav.abrir(url_reuniao)
        page = pagina.page
        pagina.agir("envia para assinatura", page.click, "#form-enviar-parecer button")
        pagina.assert_sem_problemas()

    fila.enviar_pendentes()
    ref = ReferenciaExterna.do_objeto(reuniao, tipo="parecer").get()
    SistemaProcessosFalso.assinar_parecer(ref.identificador, numero="07/2026", pdf=pdf_bytes())
    assert verificar_pareceres()["assinados"] == 1
    assert status_de(processo) == S.APROVADO_PENDENTE_ARQUIVAMENTO
