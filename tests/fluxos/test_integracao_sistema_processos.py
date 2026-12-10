"""Integração com o sistema de processos, de ponta a ponta com o sistema falso (plano, seções 5 e 6).

Cobre: número GeCap, entrada idempotente (busca e aviso HMAC), devolução e reenvio na mesma demanda,
aceite, registro na contabilização (no mesmo processo da demanda), resposta perdida sem duplicar,
falha temporária com nova tentativa, unicidade no banco, apenso, achados posteriores, cancelamento,
parecer assinado com aprovação em lote, conciliação e a tela Integrações.
"""

import hashlib
import json
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.demandas import services as demandas
from apps.demandas.integracao_sistema_processos import receber_demandas
from apps.demandas.models import Demanda
from apps.pagamentos.domain_models import (
    EstadoProcesso,
    MembroConselhoFiscal,
    StatusReuniaoConselho,
)
from apps.pagamentos.integracao_sistema_processos import verificar_pareceres
from apps.pagamentos.services import conselho_fiscal
from commons.integracoes import conciliacao, fila
from commons.integracoes.models import (
    EnvioExterno,
    ReferenciaExterna,
    RegistroSistemaFalso,
)
from commons.integracoes.sistema_processos.falso import SistemaProcessosFalso
from commons.integracoes.views import assinatura
from commons.workflow.carga import posicionar
from tests.conftest import avancar, pdf_bytes, status_de

pytestmark = pytest.mark.django_db

S = EstadoProcesso
FALSO = "commons.integracoes.sistema_processos.falso.SistemaProcessosFalso"


@pytest.fixture(autouse=True)
def sistema_falso(settings):
    settings.SISTEMA_PROCESSOS_BACKEND = FALSO
    settings.SISTEMA_PROCESSOS_WEBHOOK_SEGREDO = "segredo-teste"
    SistemaProcessosFalso.limpar_falhas()
    yield
    SistemaProcessosFalso.limpar_falhas()


@pytest.fixture
def triagem(persona_factory):
    return persona_factory("triagem", perms=["demandas.pode_triar_demandas", "demandas.pode_visualizar_demandas"])


@pytest.fixture
def integrador(persona_factory):
    return persona_factory("integra", perms=["integracoes.pode_administrar_integracoes"])


def _demanda_no_falso(assunto="NFS-e 77 limpeza", conteudo=None):
    return SistemaProcessosFalso.criar_demanda(assunto=assunto, remetente="Setor de Compras",
                                               documentos=[("nfse_77.pdf", conteudo or pdf_bytes())])


def _contabilizar(processo, personas):
    posicionar(processo, S.PAGO_A_CONTABILIZAR)
    avancar(processo, S.CONTABILIZADO_CONSELHO, personas["contador"].user)
    processo.refresh_from_db()
    return processo


def _envios(obj=None, evento=None):
    qs = EnvioExterno.objects.all()
    if obj is not None:
        qs = fila.envios_do_objeto(obj)
    return qs.filter(evento=evento) if evento else qs


def _demanda_aceita(builder, triagem, *, status=S.A_EMPENHAR):
    externo = _demanda_no_falso()
    receber_demandas()
    demanda = Demanda.objects.get(id_externo=externo.identificador)
    processo = builder.em_status(status)
    demandas.aceitar_criando_processo(demanda, processo, triagem.user, ciente=True)
    return externo, demanda, processo


class TestNumeroGecap:
    def test_numero_atribuido_e_imutavel(self, builder):
        processo = builder.criar()
        processo.refresh_from_db()
        assert processo.numero_gecap == f"GECAP-{timezone.localdate().year}/{processo.pk:06d}"
        processo.numero_gecap = "GECAP-1999/000001"
        with pytest.raises(ValidationError):
            processo.save()


class TestEntrada:
    def test_busca_periodica_idempotente(self):
        conteudo = pdf_bytes(2)
        externo = _demanda_no_falso(conteudo=conteudo)
        assert receber_demandas()["nova"] == 1
        assert receber_demandas()["nova"] == 0  # repetir não duplica
        demanda = Demanda.objects.get(origem="sistema_processos", id_externo=externo.identificador)
        assert demanda.protocolo_externo == externo.protocolo
        assert demanda.documentos.get().hash_sha256 == hashlib.sha256(conteudo).hexdigest()

    def test_devolucao_e_reenvio_na_mesma_demanda(self, triagem):
        externo = _demanda_no_falso()
        receber_demandas()
        demanda = Demanda.objects.get(id_externo=externo.identificador)
        demandas.devolver(demanda, justificativa="Falta o boleto.", usuario=triagem.user)
        fila.enviar_pendentes()
        externo.refresh_from_db()
        assert externo.situacao == "devolvida"
        assert externo.historico[-1]["justificativa"] == "Falta o boleto."

        SistemaProcessosFalso.reenviar_demanda(externo.identificador, [("boleto.pdf", pdf_bytes(3))])
        assert receber_demandas()["reenvio"] == 1
        demanda.refresh_from_db()
        assert demanda.estado == "reenviada" and demanda.reenvios == 1
        assert demanda.documentos.count() == 2
        assert Demanda.objects.filter(id_externo=externo.identificador).count() == 1

    def test_aviso_assinado(self, client):
        externo = _demanda_no_falso()
        url = reverse("integracoes:aviso_sistema_processos_action")
        corpo = json.dumps({"evento": "demanda", "id": externo.identificador}).encode()
        ruim = client.post(url, corpo, content_type="application/json", HTTP_X_ASSINATURA="errada")
        assert ruim.status_code == 403 and not Demanda.objects.exists()
        ok = client.post(url, corpo, content_type="application/json",
                         HTTP_X_ASSINATURA=assinatura(corpo, "segredo-teste"))
        assert ok.status_code == 200 and ok.json()["situacao"] == "nova"
        assert Demanda.objects.filter(id_externo=externo.identificador).exists()

    def test_aviso_sem_segredo_configurado_e_recusado(self, client, settings):
        settings.SISTEMA_PROCESSOS_WEBHOOK_SEGREDO = ""
        corpo = b'{"evento": "parecer"}'
        resposta = client.post(reverse("integracoes:aviso_sistema_processos_action"), corpo, content_type="application/json",
                               HTTP_X_ASSINATURA=assinatura(corpo, ""))
        assert resposta.status_code == 403


class TestSaida:
    def test_aceite_avisa_a_origem(self, builder, triagem):
        externo, demanda, processo = _demanda_aceita(builder, triagem)
        assert _envios(demanda, "aceite").get().situacao == "pendente"
        fila.enviar_pendentes()
        externo.refresh_from_db()
        assert externo.situacao == "em_tramitacao_gecap" and externo.numero_gecap == processo.numero_gecap

    def test_registro_no_mesmo_processo_da_demanda(self, builder, triagem, personas):
        externo, _, processo = _demanda_aceita(builder, triagem)
        _contabilizar(processo, personas)
        fila.enviar_pendentes()
        ref = ReferenciaExterna.do_objeto(processo, tipo="principal").get()
        assert ref.identificador == externo.identificador and ref.confirmada_em
        processo.refresh_from_db()
        externo.refresh_from_db()
        assert externo.situacao == "registrado" and externo.metadados["hash"] == processo.arquivo_final_hash
        assert processo.manifesto_documentos and all(len(i["sha256"]) == 64 for i in processo.manifesto_documentos)
        assert RegistroSistemaFalso.objects.filter(tipo="processo").count() == 1  # nada criado à parte

    def test_processo_sem_demanda_cria_registro_novo(self, builder, personas):
        processo = _contabilizar(builder.em_status(S.A_EMPENHAR), personas)
        fila.enviar_pendentes()
        ref = ReferenciaExterna.do_objeto(processo, tipo="principal").get()
        assert RegistroSistemaFalso.objects.get(identificador=ref.identificador).numero_gecap == processo.numero_gecap

    def test_sem_backend_nada_e_enfileirado(self, builder, personas, settings):
        settings.SISTEMA_PROCESSOS_BACKEND = "commons.integracoes.sistema_processos.sem.SemSistemaProcessos"
        _contabilizar(builder.em_status(S.A_EMPENHAR), personas)
        assert not EnvioExterno.objects.exists()

    def test_resposta_perdida_nao_duplica(self, builder, personas):
        processo = _contabilizar(builder.em_status(S.A_EMPENHAR), personas)
        SistemaProcessosFalso.programar_falha("registrar_processo", depois=True)
        fila.enviar_pendentes()
        envio = _envios(processo, "registro").get()
        assert envio.situacao == "erro" and not ReferenciaExterna.objects.exists()
        fila.enviar_pendentes(agora=timezone.now() + timedelta(hours=1))
        envio.refresh_from_db()
        assert envio.situacao == "enviado"
        assert RegistroSistemaFalso.objects.filter(numero_gecap=processo.numero_gecap).count() == 1
        assert ReferenciaExterna.do_objeto(processo, tipo="principal").count() == 1

    def test_falha_temporaria_espera_e_reenvia(self, builder, personas, integrador):
        processo = _contabilizar(builder.em_status(S.A_EMPENHAR), personas)
        SistemaProcessosFalso.programar_falha("registrar_processo")
        fila.enviar_pendentes()
        envio = _envios(processo, "registro").get()
        assert envio.situacao == "erro" and "Temporário" in envio.ultimo_erro and envio.proxima_tentativa > timezone.now()
        assert fila.enviar_pendentes() == {"enviados": 0, "erros": 0}  # ainda não chegou a hora
        integrador.post(reverse("integracoes:reenviar_envio_action", args=[envio.pk]))  # botão "reenviar"
        envio.refresh_from_db()
        assert envio.situacao == "enviado"

    def test_banco_recusa_ambiguidade(self, builder):
        from django.contrib.contenttypes.models import ContentType

        a, b = builder.criar(), builder.criar()
        ct = ContentType.objects.get_for_model(a)
        ReferenciaExterna.objects.create(content_type=ct, object_id=a.pk, sistema="falso", tipo="principal",
                                         identificador="F-9")
        with pytest.raises(IntegrityError), transaction.atomic():  # um registro externo, dois processos
            ReferenciaExterna.objects.create(content_type=ct, object_id=b.pk, sistema="falso", tipo="principal",
                                             identificador="F-9")
        with pytest.raises(IntegrityError), transaction.atomic():  # um processo, dois principais
            ReferenciaExterna.objects.create(content_type=ct, object_id=a.pk, sistema="falso", tipo="principal",
                                             identificador="F-10")

    def test_demanda_juntada_a_processo_registrado_vira_apenso(self, builder, triagem, personas):
        processo = _contabilizar(builder.em_status(S.A_EMPENHAR), personas)
        fila.enviar_pendentes()
        principal = ReferenciaExterna.do_objeto(processo, tipo="principal").get()
        segunda = _demanda_no_falso(assunto="Boleto corrigido")
        receber_demandas()
        demanda = Demanda.objects.get(id_externo=segunda.identificador)
        posicionar(processo, S.PAGO_EM_CONFERENCIA)  # juntada exige processo que aceite documentos
        demandas.juntar_a_processo(demanda, processo, triagem.user, ciente=True)
        fila.enviar_pendentes()
        segunda.refresh_from_db()
        assert segunda.situacao == "apensada" and segunda.vinculado_a == principal.identificador
        assert ReferenciaExterna.do_objeto(processo, tipo="apenso").get().identificador == segunda.identificador

    def test_achado_posterior_vira_complemento(self, builder, personas):
        from apps.valores_receber import services as valores
        from apps.valores_receber.models import ValorAReceber

        processo = _contabilizar(builder.em_status(S.A_EMPENHAR), personas)
        fila.enviar_pendentes()
        valores.criar_valor_a_receber(processo=processo, motivo=ValorAReceber.MOTIVO_PAGAMENTO_A_MAIOR, valor="10.00", descricao="Glosa de item.",
                                      usuario=personas["operador"].user)
        fila.enviar_pendentes()
        ref = ReferenciaExterna.do_objeto(processo, tipo="principal").get()
        externo = RegistroSistemaFalso.objects.get(identificador=ref.identificador)
        assert any("complemento" in d["nome"] for d in externo.documentos)

    def test_cancelamento_depois_do_registro(self, builder, personas):
        processo = _contabilizar(builder.em_status(S.A_EMPENHAR), personas)
        fila.enviar_pendentes()
        processo.transicionar("cancelar", personas["operador"].user, justificativa="Pagamento em duplicidade.")
        assert _envios(processo, "complemento").get().payload["texto"] == "Pagamento em duplicidade."

    def test_cancelamento_de_processo_que_veio_do_sistema_externo(self, builder, triagem, personas):
        externo, _, processo = _demanda_aceita(builder, triagem)
        processo.transicionar("cancelar", personas["operador"].user, justificativa="Serviço não prestado.")
        fila.enviar_pendentes()
        externo.refresh_from_db()
        assert externo.situacao == "cancelado"

    def test_arquivar_exige_registro_quando_ligado(self, builder, personas, settings):
        settings.SISTEMA_PROCESSOS_EXIGE_REGISTRO_PARA_ARQUIVAR = True
        from apps.pagamentos.workflow_regras import registro_externo_confirmado

        processo = builder.em_status(S.APROVADO_PENDENTE_ARQUIVAMENTO)
        ligada = "SISTEMA_PROCESSOS_EXIGE_REGISTRO_PARA_ARQUIVAR"
        assert registro_externo_confirmado(processo, ligada_por=ligada)
        settings.SISTEMA_PROCESSOS_EXIGE_REGISTRO_PARA_ARQUIVAR = False
        assert registro_externo_confirmado(processo, ligada_por=ligada) == []


class TestParecer:
    def test_parecer_assinado_aprova_em_lote(self, builder, personas, persona_factory):
        presidente = persona_factory("pres", grupos=["CONSELHEIRO(A) FISCAL"])
        MembroConselhoFiscal.objects.create(usuario=presidente.user, funcao="presidente", inicio_mandato=date(2026, 1, 1))
        reuniao = builder.reuniao(numero=90)
        reuniao.periodo_inicio, reuniao.periodo_fim = date(2026, 1, 1), date(2026, 3, 31)
        reuniao.save(update_fields=["periodo_inicio", "periodo_fim"])
        processo = _contabilizar(builder.em_status(S.A_EMPENHAR, valor=Decimal("500.00")), personas)
        fila.enviar_pendentes()
        conselho_fiscal.montar_pauta_do_periodo(reuniao, presidente.user)
        conselho_fiscal.distribuir(reuniao, presidente.user)
        analise = reuniao.analises.get()
        conselho_fiscal.registrar_analise(analise, situacao="sem_ressalvas", observacao="", usuario=presidente.user)

        presidente.post(reverse("pagamentos:enviar_parecer_reuniao_action", args=[reuniao.pk]))
        fila.enviar_pendentes()
        ref = ReferenciaExterna.do_objeto(reuniao, tipo="parecer").get()
        parecer = RegistroSistemaFalso.objects.get(identificador=ref.identificador)
        assert parecer.metadados["processos"][0]["numero_gecap"] == processo.numero_gecap
        assert verificar_pareceres()["aguardando"] == 1

        SistemaProcessosFalso.assinar_parecer(ref.identificador, numero="03/2026", pdf=pdf_bytes())
        assert verificar_pareceres()["assinados"] == 1
        reuniao.refresh_from_db()
        assert reuniao.status == StatusReuniaoConselho.CONCLUIDA and reuniao.parecer_numero == "03/2026"
        assert status_de(processo) == S.APROVADO_PENDENTE_ARQUIVAMENTO


class TestConciliacao:
    def test_zero_divergencias_depois_do_fluxo(self, builder, triagem, personas):
        _, _, processo = _demanda_aceita(builder, triagem)
        _contabilizar(processo, personas)
        fila.enviar_pendentes()
        assert conciliacao.conciliar() == []

    def test_aponta_cada_divergencia(self, builder, personas):
        registrado = _contabilizar(builder.em_status(S.A_EMPENHAR), personas)
        fila.enviar_pendentes()
        sem_registro = _contabilizar(builder.em_status(S.A_EMPENHAR), personas)  # envio fica pendente
        orfao = SistemaProcessosFalso._novo_registro(situacao="registrado", assunto="PAGAMENTO",
                                                     metadados={"assunto_financeiro": True})
        ref = ReferenciaExterna.do_objeto(registrado, tipo="principal").get()
        externo = RegistroSistemaFalso.objects.get(identificador=ref.identificador)
        externo.metadados = {**externo.metadados, "valor_liquido": "1.00", "hash": "0" * 64}
        externo.save()

        categorias = {(i.categoria, i.referencia) for i in conciliacao.conciliar()}
        assert ("sem_registro", sem_registro.numero_gecap) in categorias
        assert ("orfao_externo", orfao.protocolo) in categorias
        assert ("metadados_divergentes", registrado.numero_gecap) in categorias
        assert ("hash_divergente", registrado.numero_gecap) in categorias

    def test_devolucao_sem_resposta_e_envio_com_erro_antigos(self, triagem):
        from commons.workflow.models import TransicaoRegistro

        externo = _demanda_no_falso()
        receber_demandas()
        demanda = Demanda.objects.get(id_externo=externo.identificador)
        SistemaProcessosFalso.programar_falha("devolver_demanda")
        demandas.devolver(demanda, justificativa="Falta nota.", usuario=triagem.user)
        fila.enviar_pendentes()
        antigo = timezone.now() - timedelta(days=30)
        TransicaoRegistro.do_objeto(demanda).filter(transicao="devolver").update(criado_em=antigo)
        EnvioExterno.objects.filter(evento="devolucao").update(criado_em=antigo)
        categorias = {i.categoria for i in conciliacao.conciliar()}
        assert {"devolucao_sem_resposta", "envio_com_erro"} <= categorias


class TestTelaIntegracoes:
    def test_painel_conciliacao_e_permissao(self, integrador, personas, builder):
        assert integrador.get(reverse("integracoes:painel")).status_code == 200
        assert integrador.get(reverse("integracoes:conciliacao")).status_code == 200
        planilha = integrador.get(reverse("integracoes:conciliacao") + "?formato=xlsx")
        assert planilha.status_code == 200 and planilha.content[:2] == b"PK"
        assert personas["operador"].get(reverse("integracoes:painel")).status_code == 403

    def test_sincronizar_agora_traz_demanda(self, integrador):
        _demanda_no_falso()
        integrador.post(reverse("integracoes:sincronizar_action"))
        assert Demanda.objects.filter(origem="sistema_processos").count() == 1

    def test_hub_mostra_numero_e_protocolo(self, builder, personas):
        processo = _contabilizar(builder.em_status(S.A_EMPENHAR), personas)
        fila.enviar_pendentes()
        tela = personas["admin"].get(reverse("pagamentos:process_detail", args=[processo.pk])).content.decode()
        ref = ReferenciaExterna.do_objeto(processo, tipo="principal").get()
        assert processo.numero_gecap in tela and ref.protocolo in tela
