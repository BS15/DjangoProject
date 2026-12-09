"""Operação da integração com o sistema de processos: cron, aviso, tela Integrações, fila e conciliação.

Complementa tests/fluxos/test_integracao_sistema_processos.py com os caminhos de operação e de erro:
comandos de cron, avisos malformados, botões da tela (reenviar, desistir, simular), limites da fila,
instalação sem sistema de processos e cada categoria da conciliação.
"""

import json
from datetime import timedelta
from io import BytesIO, StringIO

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.demandas.integracao_sistema_processos import receber_demandas, receber_uma
from apps.demandas.models import Demanda
from apps.pagamentos.domain_models import EstadoProcesso
from apps.pagamentos.integracao_sistema_processos import (
    enviar_parecer,
    verificar_pareceres,
)
from commons.integracoes import conciliacao, fila
from commons.integracoes.models import (
    EnvioExterno,
    ReferenciaExterna,
    RegistroSistemaFalso,
)
from commons.integracoes.sistema_processos import ErroIntegracao, obter_backend
from commons.integracoes.sistema_processos.falso import SistemaProcessosFalso
from commons.integracoes.sistema_processos.sem import SemSistemaProcessos
from commons.integracoes.views import assinatura
from commons.workflow.carga import posicionar
from tests.conftest import avancar, mensagens, pdf_bytes, pdf_upload

pytestmark = pytest.mark.django_db

S = EstadoProcesso
FALSO = "commons.integracoes.sistema_processos.falso.SistemaProcessosFalso"
SEM = "commons.integracoes.sistema_processos.sem.SemSistemaProcessos"
SEGREDO = "segredo-operacao"
DEPOIS = timedelta(days=2)


@pytest.fixture(autouse=True)
def sistema_falso(settings):
    settings.SISTEMA_PROCESSOS_BACKEND = FALSO
    settings.SISTEMA_PROCESSOS_WEBHOOK_SEGREDO = SEGREDO
    SistemaProcessosFalso.limpar_falhas()
    yield
    SistemaProcessosFalso.limpar_falhas()


@pytest.fixture
def integrador(persona_factory):
    return persona_factory("integra", perms=["integracoes.pode_administrar_integracoes"])


def _demanda_no_falso(assunto="NFS-e 55"):
    return SistemaProcessosFalso.criar_demanda(assunto=assunto, remetente="Compras",
                                               documentos=[("nf.pdf", pdf_bytes())])


def _contabilizado(builder, personas, **kw):
    processo = builder.em_status(S.A_EMPENHAR, **kw)
    posicionar(processo, S.PAGO_A_CONTABILIZAR)
    avancar(processo, S.CONTABILIZADO_CONSELHO, personas["contador"].user)
    processo.refresh_from_db()
    return processo


def _registrado(builder, personas, **kw):
    processo = _contabilizado(builder, personas, **kw)
    fila.enviar_pendentes()
    processo.refresh_from_db()
    return processo


def _aviso(client, corpo: bytes, segredo=SEGREDO):
    return client.post(reverse("integracoes:aviso_sistema_processos_action"), corpo, content_type="application/json",
                       HTTP_X_ASSINATURA=assinatura(corpo, segredo))


def _erro_registro(builder, personas):
    SistemaProcessosFalso.programar_falha("registrar_processo")
    processo = _contabilizado(builder, personas)
    fila.enviar_pendentes()
    return fila.envios_do_objeto(processo).get(evento="registro")


# ------------------------------------------------------------------------------------- cron
class TestComandos:
    def test_enviar_processa_pendentes(self, builder, personas):
        _contabilizado(builder, personas)
        saida = StringIO()
        call_command("sistema_processos_enviar", stdout=saida)
        assert "Enviados: 1" in saida.getvalue()
        assert EnvioExterno.objects.get().situacao == EnvioExterno.ENVIADO

    def test_receber_traz_demandas_e_consulta_pareceres(self):
        _demanda_no_falso()
        saida = StringIO()
        call_command("sistema_processos_receber", stdout=saida)
        assert "Demandas: 1 nova(s)" in saida.getvalue() and "Pareceres assinados: 0" in saida.getvalue()
        assert Demanda.objects.filter(origem="sistema_processos").count() == 1

    def test_conciliar_sai_com_erro_quando_diverge(self, builder, personas):
        saida = StringIO()
        call_command("sistema_processos_conciliar", stdout=saida)
        assert "0 divergência(s)" in saida.getvalue()

        envio = _erro_registro(builder, personas)
        processo = envio.content_type.get_object_for_this_type(pk=envio.object_id)
        saida = StringIO()
        with pytest.raises(SystemExit) as fim:
            call_command("sistema_processos_conciliar", stdout=saida)
        assert fim.value.code == 1
        assert f"[sem_registro] {processo.numero_gecap}" in saida.getvalue()


# ------------------------------------------------------------------------------------- aviso
class TestAviso:
    def test_json_invalido_e_evento_desconhecido(self, client):
        assert _aviso(client, b"{nao e json").status_code == 400
        resposta = _aviso(client, json.dumps({"evento": "outro"}).encode())
        assert resposta.status_code == 400 and resposta.json()["erro"] == "evento desconhecido"
        assert _aviso(client, json.dumps({"evento": "demanda"}).encode()).status_code == 400  # sem id

    def test_demanda_inexistente_responde_502(self, client):
        resposta = _aviso(client, json.dumps({"evento": "demanda", "id": "F-999"}).encode())
        assert resposta.status_code == 502 and "F-999" in resposta.json()["erro"]

    def test_assinatura_com_outro_segredo_e_recusada(self, client):
        externo = _demanda_no_falso()
        corpo = json.dumps({"evento": "demanda", "id": externo.identificador}).encode()
        assert _aviso(client, corpo, segredo="outro").status_code == 403
        assert not Demanda.objects.exists()

    def test_aviso_repetido_nao_duplica(self, client):
        externo = _demanda_no_falso()
        corpo = json.dumps({"evento": "demanda", "id": externo.identificador}).encode()
        assert _aviso(client, corpo).json()["situacao"] == "nova"
        assert _aviso(client, corpo).json()["situacao"] == "ignorada"
        assert Demanda.objects.count() == 1

    def test_so_post(self, client):
        assert client.get(reverse("integracoes:aviso_sistema_processos_action")).status_code == 405

    def test_aviso_de_parecer_sem_pendentes(self, client):
        resposta = _aviso(client, json.dumps({"evento": "parecer"}).encode())
        assert resposta.json() == {"assinados": 0, "aguardando": 0, "erros": 0}


# ------------------------------------------------------------------------------------- tela
class TestTela:
    def test_filtro_por_situacao_e_contagem(self, integrador, builder, personas):
        envio = _erro_registro(builder, personas)
        tela = integrador.get(reverse("integracoes:painel") + "?situacao=erro")
        assert tela.status_code == 200
        assert list(tela.context["envios"]) == [envio]
        assert tela.context["contagem"]["erro"] == 1 and tela.context["eh_falso"]
        assert not list(integrador.get(reverse("integracoes:painel") + "?situacao=enviado").context["envios"])

    def test_desistir_exige_justificativa_e_tira_da_fila(self, integrador, builder, personas):
        envio = _erro_registro(builder, personas)
        url = reverse("integracoes:desistir_envio_action", args=[envio.pk])
        resposta = integrador.post(url, {"justificativa": "  "}, follow=True)
        assert "Justifique" in " ".join(mensagens(resposta))
        envio.refresh_from_db()
        assert envio.situacao == EnvioExterno.ERRO

        integrador.post(url, {"justificativa": "Registrado à mão no 1Doc."})
        envio.refresh_from_db()
        assert envio.situacao == EnvioExterno.DESISTIDO and "Registrado à mão" in envio.ultimo_erro
        assert fila.enviar_pendentes(agora=timezone.now() + DEPOIS) == {"enviados": 0, "erros": 0}
        assert fila.processar(envio.pk).situacao == EnvioExterno.DESISTIDO  # processar não ressuscita

    def test_desistir_de_envio_ja_feito_e_recusado(self, integrador, builder, personas):
        processo = _registrado(builder, personas)
        envio = fila.envios_do_objeto(processo).get(evento="registro")
        resposta = integrador.post(reverse("integracoes:desistir_envio_action", args=[envio.pk]),
                                   {"justificativa": "x"}, follow=True)
        assert "já foi feito" in " ".join(mensagens(resposta))

    def test_reenviar_que_falha_de_novo_mostra_o_erro(self, integrador, builder, personas):
        envio = _erro_registro(builder, personas)
        SistemaProcessosFalso.programar_falha("registrar_processo")
        resposta = integrador.post(reverse("integracoes:reenviar_envio_action", args=[envio.pk]), follow=True)
        assert "Falhou de novo" in " ".join(mensagens(resposta))
        envio.refresh_from_db()
        assert envio.situacao == EnvioExterno.ERRO and envio.tentativas == 2

    def test_reenviar_envio_ja_feito_nao_repete(self, integrador, builder, personas):
        processo = _registrado(builder, personas)
        envio = fila.envios_do_objeto(processo).get(evento="registro")
        integrador.post(reverse("integracoes:reenviar_envio_action", args=[envio.pk]))
        envio.refresh_from_db()
        assert envio.tentativas == 1
        assert RegistroSistemaFalso.objects.filter(tipo="processo").count() == 1

    def test_simular_demanda(self, integrador):
        url = reverse("integracoes:simular_demanda_action")
        resposta = integrador.post(url, {"assunto": "Teste"}, follow=True)
        assert "Anexe o PDF" in " ".join(mensagens(resposta))
        integrador.post(url, {"assunto": "Boleto de água", "arquivo": pdf_upload("agua.pdf")})
        registro = RegistroSistemaFalso.objects.get(tipo="processo")
        assert registro.assunto == "Boleto de água" and registro.situacao == "demanda"

    def test_simular_so_com_o_falso(self, integrador, settings):
        settings.SISTEMA_PROCESSOS_BACKEND = SEM
        resposta = integrador.post(reverse("integracoes:simular_demanda_action"),
                                   {"arquivo": pdf_upload("x.pdf")}, follow=True)
        assert "só com o sistema de processos falso" in " ".join(mensagens(resposta))
        assert not RegistroSistemaFalso.objects.exists()

    def test_sincronizar_resume_o_que_fez(self, integrador, builder, personas):
        _contabilizado(builder, personas)
        _demanda_no_falso()
        resposta = integrador.post(reverse("integracoes:sincronizar_action"), follow=True)
        texto = " ".join(mensagens(resposta))
        assert "Envios: 1 ok" in texto and "Demandas: 1 nova(s)" in texto

    @pytest.mark.parametrize("rota", ["reenviar_envio_action", "desistir_envio_action"])
    def test_acoes_por_envio_exigem_permissao(self, rota, builder, personas):
        envio = _erro_registro(builder, personas)
        assert personas["operador"].post(reverse(f"integracoes:{rota}", args=[envio.pk])).status_code == 403

    @pytest.mark.parametrize("rota", ["sincronizar_action", "simular_demanda_action", "conciliacao"])
    def test_acoes_gerais_exigem_permissao(self, rota, personas):
        metodo = personas["contador"].get if rota == "conciliacao" else personas["contador"].post
        assert metodo(reverse(f"integracoes:{rota}")).status_code == 403

    def test_tela_sem_sistema_configurado(self, integrador, settings):
        settings.SISTEMA_PROCESSOS_BACKEND = SEM
        tela = integrador.get(reverse("integracoes:painel"))
        assert tela.status_code == 200 and not tela.context["eh_falso"]
        assert "Sem sistema de processos configurado" in tela.content.decode()


# ------------------------------------------------------------------------------------- fila
class TestFila:
    def test_enfileirar_deduplica_pendente(self, builder):
        processo = builder.criar()
        primeiro = fila.enfileirar(processo, EnvioExterno.COMPLEMENTO, payload={"texto": "a"}, enviar_agora=False)
        assert fila.enfileirar(processo, EnvioExterno.COMPLEMENTO, payload={"texto": "b"}, enviar_agora=False) == primeiro
        outro = fila.enfileirar(processo, EnvioExterno.COMPLEMENTO, payload={"texto": "c"}, enviar_agora=False,
                                deduplicar=False)
        assert outro != primeiro and EnvioExterno.objects.count() == 2

    def test_evento_sem_tratador_vira_erro_legivel(self, builder):
        processo = builder.criar()
        from django.contrib.contenttypes.models import ContentType

        envio = EnvioExterno.objects.create(content_type=ContentType.objects.get_for_model(processo),
                                            object_id=processo.pk, sistema="falso", evento="inexistente",
                                            proxima_tentativa=timezone.now())
        envio = fila.processar(envio.pk)
        assert envio.situacao == EnvioExterno.ERRO and "Nenhum tratador" in envio.ultimo_erro

    def test_espera_cresce_e_cron_para_no_limite(self, builder, personas, settings):
        settings.SISTEMA_PROCESSOS_MAX_TENTATIVAS = 3
        for _ in range(5):
            SistemaProcessosFalso.programar_falha("registrar_processo")
        processo = _contabilizado(builder, personas)
        envio = fila.envios_do_objeto(processo).get(evento="registro")
        esperas = []
        agora = timezone.now()
        for _ in range(4):
            fila.enviar_pendentes(agora=agora)
            envio.refresh_from_db()
            esperas.append(envio.proxima_tentativa)
            agora = envio.proxima_tentativa + timedelta(seconds=1)
        assert envio.tentativas == 3  # a quarta rodada do cron não tenta mais
        assert esperas[0] < esperas[1] < esperas[2] == esperas[3]  # espera crescente; a 4ª rodada não mexeu
        SistemaProcessosFalso.limpar_falhas()
        assert fila.reenviar(envio, personas["admin"].user).situacao == EnvioExterno.ENVIADO  # botão ignora o limite

    def test_complemento_antes_do_registro_espera(self, builder, personas):
        processo = _contabilizado(builder, personas)  # registro ainda pendente na fila
        complemento = fila.enfileirar(processo, EnvioExterno.COMPLEMENTO, payload={"texto": "x"}, enviar_agora=False,
                                      deduplicar=False)
        fila.processar(complemento.pk)
        complemento.refresh_from_db()
        assert complemento.situacao == EnvioExterno.ERRO and "ainda não foi registrado" in complemento.ultimo_erro
        fila.enviar_pendentes(agora=timezone.now() + DEPOIS)  # registro e complemento, em ordem
        complemento.refresh_from_db()
        assert complemento.situacao == EnvioExterno.ENVIADO


# ------------------------------------------------------------------------------- sem sistema
class TestSemSistemaDeProcessos:
    @pytest.fixture(autouse=True)
    def sem(self, settings):
        settings.SISTEMA_PROCESSOS_BACKEND = SEM

    def test_backend_padrao_nao_faz_nada(self):
        backend = obter_backend()
        assert isinstance(backend, SemSistemaProcessos) and not backend.ativo
        assert backend.listar_demandas(None) == [] and backend.obter_demanda("x") is None
        assert backend.consultar_processo("x") is None and backend.buscar_por_numero_gecap("x") is None
        assert backend.verificar_conexao().ok
        with pytest.raises(ErroIntegracao):
            backend.registrar_processo(None)

    def test_fluxos_seguem_sem_integracao(self, builder, personas):
        _contabilizado(builder, personas)
        assert not EnvioExterno.objects.exists()
        assert receber_demandas() == {"nova": 0, "reenvio": 0, "ignorada": 0, "erro": 0}
        assert verificar_pareceres() == {"assinados": 0, "aguardando": 0, "erros": 0}
        assert conciliacao.conciliar() == []
        with pytest.raises(ErroIntegracao):
            receber_uma("F-1")

    def test_parecer_sem_sistema_pede_registro_manual(self, builder):
        reuniao = builder.reuniao(numero=5)
        with pytest.raises(ValidationError, match="registre o parecer assinado à mão"):
            enviar_parecer(reuniao, usuario=None)


# ----------------------------------------------------------------------------- conciliação
class TestCategoriasDaConciliacao:
    def test_referencia_quebrada(self, builder, personas):
        processo = _registrado(builder, personas)
        RegistroSistemaFalso.objects.filter(identificador=ReferenciaExterna.do_objeto(processo).get().identificador) \
            .delete()
        itens = conciliacao.conciliar()
        assert [i.categoria for i in itens] == ["referencia_quebrada"]
        assert "sistema externo" in itens[0].descricao and itens[0].titulo and itens[0].acao

    def test_credor_numero_e_cancelamento_divergentes(self, builder, personas):
        processo = _registrado(builder, personas)
        externo = RegistroSistemaFalso.objects.get(identificador=ReferenciaExterna.do_objeto(processo).get()
                                                   .identificador)
        externo.numero_gecap = "GECAP-1999/000001"
        externo.situacao = "cancelado"
        externo.metadados = {**externo.metadados, "credor_documento": "00.000.000/0001-91"}
        externo.save()
        item = next(i for i in conciliacao.conciliar() if i.categoria == "metadados_divergentes")
        assert "número GeCap" in item.descricao and "credor" in item.descricao
        assert "cancelado só no sistema externo" in item.descricao
        assert item.url == reverse("pagamentos:process_detail", args=[processo.pk])

    def test_planilha_tem_uma_linha_por_divergencia(self, builder, personas):
        from openpyxl import load_workbook

        _erro_registro(builder, personas)
        _erro_registro(builder, personas)
        itens = conciliacao.conciliar()
        planilha = load_workbook(BytesIO(conciliacao.planilha(itens))).active
        assert planilha.max_row == 1 + len(itens) == 3
        assert planilha.cell(row=2, column=1).value == "Processo sem registro confirmado"

