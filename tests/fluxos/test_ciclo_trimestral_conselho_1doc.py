"""Ciclo trimestral completo: demanda no sistema de processos → pagamento → valor a receber → Conselho → parecer.

Atravessa as três entregas recentes num só cenário, com o sistema de processos falso:

* caixa de entrada (fase A): demandas chegam por aviso assinado e por busca, uma é devolvida e reenviada;
* registro 1:1 na contabilização (fase D), no mesmo registro externo da demanda de origem;
* valor a receber (pagamento a maior) apurado depois do registro: vira documento complementar no
  registro externo e sinal de risco para o Conselho;
* Conselho Fiscal com três conselheiros (fases B e C): pauta completa do período, distribuição igual
  com impedimento, análises com ressalva, dossiê com número, protocolo e hash;
* parecer assinado no sistema de processos aprova a pauta em lote e conclui a reunião;
* conciliação sem divergências no fim, e o mesmo ciclo convergindo depois de uma queda do sistema externo.
"""

import json
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.demandas import services as demandas
from apps.demandas.integracao_sistema_processos import receber_demandas
from apps.demandas.models import Demanda
from apps.pagamentos.domain_models import (
    AnaliseConselho,
    EstadoProcesso,
    MembroConselhoFiscal,
    StatusReuniaoConselho,
)
from apps.pagamentos.integracao_sistema_processos import (
    enviar_parecer,
    verificar_pareceres,
)
from apps.pagamentos.services import conselho_fiscal, dossie_conselho
from apps.valores_receber import services as valores
from apps.valores_receber.models import ValorAReceber
from commons.integracoes import conciliacao, fila
from commons.integracoes.models import (
    EnvioExterno,
    ReferenciaExterna,
    RegistroSistemaFalso,
)
from commons.integracoes.sistema_processos.falso import SistemaProcessosFalso
from commons.integracoes.views import assinatura
from commons.workflow.carga import posicionar
from commons.workflow.models import TransicaoRegistro
from tests.conftest import avancar, pdf_bytes, pdf_upload, status_de

pytestmark = pytest.mark.django_db

S = EstadoProcesso
FALSO = "commons.integracoes.sistema_processos.falso.SistemaProcessosFalso"
GRUPO = "CONSELHEIRO(A) FISCAL"
DEPOIS = timedelta(hours=2)


@pytest.fixture(autouse=True)
def sistema_falso(settings):
    settings.SISTEMA_PROCESSOS_BACKEND = FALSO
    settings.SISTEMA_PROCESSOS_WEBHOOK_SEGREDO = "segredo-ciclo"
    settings.CONSELHO_FISCAL_MODO = "integral"
    SistemaProcessosFalso.limpar_falhas()
    yield
    SistemaProcessosFalso.limpar_falhas()


@pytest.fixture
def triagem(persona_factory):
    return persona_factory("triagem", perms=["demandas.pode_triar_demandas", "demandas.pode_visualizar_demandas"])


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
    r = builder.reuniao(numero=1)
    r.periodo_inicio, r.periodo_fim = date(2026, 1, 1), date(2026, 3, 31)
    r.save(update_fields=["periodo_inicio", "periodo_fim"])
    return r


# ------------------------------------------------------------------------------------------ apoio
def _aviso(client, corpo: dict):
    bruto = json.dumps(corpo).encode()
    return client.post(reverse("integracoes:aviso_sistema_processos_action"), bruto, content_type="application/json",
                       HTTP_X_ASSINATURA=assinatura(bruto, "segredo-ciclo"))


def _fora_do_ar(metodo, vezes):
    """Cada falha programada no falso vale uma chamada: ``vezes`` chamadas seguidas falham."""
    for _ in range(vezes):
        SistemaProcessosFalso.programar_falha(metodo)


def _demanda(externo):
    return Demanda.objects.get(origem="sistema_processos", id_externo=externo.identificador)


def _pagar_e_contabilizar(processo, personas):
    posicionar(processo, S.PAGO_A_CONTABILIZAR)
    avancar(processo, S.CONTABILIZADO_CONSELHO, personas["contador"].user)
    processo.refresh_from_db()
    return processo


def _principal(obj):
    return ReferenciaExterna.do_objeto(obj, tipo="principal").get()


def _externo_de(obj):
    return RegistroSistemaFalso.objects.get(identificador=_principal(obj).identificador)


def _analisar_tudo(reuniao, conselho, ressalvas=()):
    for analise in reuniao.analises.select_related("relator"):
        relator = next(p for p in conselho.values() if p.membro.pk == analise.relator_id)
        com_ressalva = analise.processo_id in ressalvas
        conselho_fiscal.registrar_analise(
            analise, situacao="com_ressalva" if com_ressalva else "sem_ressalvas",
            observacao="Pagamento a maior apurado e já devolvido." if com_ressalva else "", usuario=relator.user)


# ------------------------------------------------------------------------------------------ cenário
@pytest.mark.fluxo_feliz
def test_trimestre_completo_do_1doc_ao_parecer_assinado(client, builder, personas, triagem, conselho, reuniao):
    operador = personas["operador"].user

    # 1. Três demandas chegam ao sistema de processos. Uma é avisada (tarefa BPMN); as outras vêm na busca.
    limpeza = SistemaProcessosFalso.criar_demanda(assunto="NFS-e 101 limpeza", remetente="Compras",
                                                  documentos=[("nfse_101.pdf", pdf_bytes())])
    energia = SistemaProcessosFalso.criar_demanda(assunto="Fatura de energia", remetente="Administrativo",
                                                  documentos=[("fatura.pdf", pdf_bytes())])
    diaria = SistemaProcessosFalso.criar_demanda(assunto="Reembolso a conselheira", remetente="Gabinete",
                                                 documentos=[("recibo.pdf", pdf_bytes())])
    assert _aviso(client, {"evento": "demanda", "id": limpeza.identificador}).json()["situacao"] == "nova"
    assert receber_demandas()["nova"] == 2
    assert receber_demandas()["nova"] == 0  # a segunda busca não duplica
    assert Demanda.objects.filter(origem="sistema_processos").count() == 3

    # 2. A fatura chega sem o código de barras: devolvida com justificativa, reenviada na mesma demanda.
    demandas.devolver(_demanda(energia), justificativa="Falta a fatura com código de barras.", usuario=triagem.user)
    fila.enviar_pendentes()
    energia.refresh_from_db()
    assert energia.situacao == "devolvida"
    SistemaProcessosFalso.reenviar_demanda(energia.identificador, [("fatura_completa.pdf", pdf_bytes(2))])
    assert receber_demandas()["reenvio"] == 1
    assert _demanda(energia).reenvios == 1

    # 3. Triagem aceita as três; um quarto pagamento nasce direto no GeCap (sem demanda externa).
    credor_ana = builder.credor(usuario=conselho["ana"].user)
    p_limpeza = builder.em_status(S.A_EMPENHAR, valor=Decimal("1200.00"))
    p_energia = builder.em_status(S.A_EMPENHAR, valor=Decimal("845.37"))
    p_diaria = builder.em_status(S.A_EMPENHAR, valor=Decimal("350.00"), credor=credor_ana)
    for externo, processo in ((limpeza, p_limpeza), (energia, p_energia), (diaria, p_diaria)):
        demandas.aceitar_criando_processo(_demanda(externo), processo, triagem.user, ciente=True)
    p_direto = builder.em_status(S.A_EMPENHAR, valor=Decimal("99.90"))
    fila.enviar_pendentes()
    for externo, processo in ((limpeza, p_limpeza), (energia, p_energia), (diaria, p_diaria)):
        externo.refresh_from_db()
        processo.refresh_from_db()
        assert externo.situacao == "em_tramitacao_gecap" and externo.numero_gecap == processo.numero_gecap

    # 4. Pagos e contabilizados: cada um registrado uma vez, no registro externo de origem quando há.
    pauta = [_pagar_e_contabilizar(p, personas) for p in (p_limpeza, p_energia, p_diaria, p_direto)]
    assert fila.enviar_pendentes()["erros"] == 0
    for externo, processo in ((limpeza, p_limpeza), (energia, p_energia), (diaria, p_diaria)):
        assert _principal(processo).identificador == externo.identificador
        externo.refresh_from_db()
        processo.refresh_from_db()
        assert externo.situacao == "registrado" and externo.metadados["hash"] == processo.arquivo_final_hash
    assert _externo_de(p_direto).numero_gecap == p_direto.numero_gecap
    assert RegistroSistemaFalso.objects.filter(tipo="processo").count() == 4

    # 5. Contas a pagar apura pagamento a maior na limpeza: valor a receber, complemento no registro externo,
    #    cobrança sem contraditório (credor reconheceu) e recebimento integral.
    valor = valores.criar_valor_a_receber(
        processo=p_limpeza, motivo=ValorAReceber.MOTIVO_PAGAMENTO_A_MAIOR, valor=Decimal("120.00"),
        descricao="ISS retido a menor: diferença paga ao credor.", usuario=operador, devedor=p_limpeza.credor)
    fila.enviar_pendentes()
    assert any("complemento" in d["nome"] for d in _externo_de(p_limpeza).documentos)
    valores.dispensar_contraditorio(valor, justificativa="Credor reconheceu por e-mail.", ciente=True,
                                    usuario=operador)
    valores.registrar_recebimento(valor, valor="120.00", data=timezone.localdate(), comprovante=pdf_upload("gru.pdf"),
                                  usuario=operador)
    valor.refresh_from_db()
    assert valor.estado == "recebido" and valor.saldo_a_receber == 0

    # 6. Presidência monta a pauta completa do período e distribui igualmente, com impedimento.
    presidente = conselho["presidente"].user
    assert conselho_fiscal.montar_pauta_do_periodo(reuniao, presidente) == 4
    assert conselho_fiscal.distribuir(reuniao, presidente)["distribuidos"] == 4
    analises = {a.processo_id: a for a in reuniao.analises.select_related("relator")}
    assert analises[p_diaria.pk].relator_id != conselho["ana"].membro.pk  # conselheira não analisa o próprio
    cargas = sorted(c["total"] for c in conselho_fiscal.carga_por_relator(reuniao))
    assert cargas[-1] - cargas[0] <= 1  # divisão igual
    assert all(a.selecionada for a in analises.values())  # revisão integral

    # Risco ordena: a limpeza (valor a receber) e a diária (beneficiária interna) aparecem com motivos.
    codigos = {pk: {m["codigo"] for m in a.motivos_risco} for pk, a in analises.items()}
    assert "valor_a_receber" in codigos[p_limpeza.pk]
    assert "beneficiario_interno" in codigos[p_diaria.pk]
    assert "demanda_reenviada" in codigos[p_energia.pk]

    # 7. Nada vai para assinatura com processo sem análise conclusiva.
    with pytest.raises(ValidationError, match="sem análise conclusiva"):
        enviar_parecer(reuniao, usuario=presidente)
    _analisar_tudo(reuniao, conselho, ressalvas={p_limpeza.pk})

    # 8. Dossiê com número GeCap, protocolo e hash de cada processo da pauta.
    linhas = {linha["processo"]: linha for linha in dossie_conselho.linhas(reuniao)}
    for processo in pauta:
        processo.refresh_from_db()
        assert linhas[processo.pk]["numero_gecap"] == processo.numero_gecap
        assert linhas[processo.pk]["protocolo"] == _principal(processo).protocolo
        assert linhas[processo.pk]["hash"] == processo.arquivo_final_hash
    assert linhas[p_limpeza.pk]["situacao"] == "Com ressalva"
    assert dossie_conselho.gerar_pdf(reuniao)[:4] == b"%PDF"

    # 9. Parecer para assinatura no sistema de processos; o assinado aprova em lote e conclui.
    enviar_parecer(reuniao, usuario=presidente)
    fila.enviar_pendentes()
    parecer = RegistroSistemaFalso.objects.get(identificador=ReferenciaExterna.do_objeto(reuniao, tipo="parecer")
                                               .get().identificador)
    assert {p["numero_gecap"] for p in parecer.metadados["processos"]} == {p.numero_gecap for p in pauta}
    assert verificar_pareceres()["aguardando"] == 1
    assert all(status_de(p) == S.CONTABILIZADO_CONSELHO for p in pauta)  # ainda sem deliberação

    SistemaProcessosFalso.assinar_parecer(parecer.identificador, numero="01/2026", pdf=pdf_bytes())
    assert _aviso(client, {"evento": "parecer"}).json()["assinados"] == 1
    reuniao.refresh_from_db()
    assert reuniao.status == StatusReuniaoConselho.CONCLUIDA and reuniao.parecer_numero == "01/2026"
    assert reuniao.parecer_assinado.name.endswith(".pdf")
    for processo in pauta:
        assert status_de(processo) == S.APROVADO_PENDENTE_ARQUIVAMENTO
        ultima = TransicaoRegistro.do_objeto(processo).order_by("-criado_em", "-id").first()
        assert ultima.transicao == "aprovar_conselho" and ultima.dados["parecer_conselho"] == "01/2026"
    assert AnaliseConselho.objects.get(processo=p_limpeza).situacao == "com_ressalva"

    # 10. Fim do trimestre: correspondência 1:1 conferida, nada a conciliar, nenhum envio pendente.
    assert conciliacao.conciliar() == []
    assert not EnvioExterno.objects.exclude(situacao=EnvioExterno.ENVIADO).exists()
    assert verificar_pareceres() == {"assinados": 0, "aguardando": 0, "erros": 0}  # reunião já concluída


def test_queda_do_sistema_externo_no_meio_do_trimestre_converge(builder, personas, conselho, reuniao, settings):
    """O sistema externo cai durante registros e parecer: nada trava o pagamento, a conciliação aponta,
    o cron repete e tudo converge sem duplicar."""
    presidente = conselho["presidente"].user
    _fora_do_ar("registrar_processo", 3)
    processos = [_pagar_e_contabilizar(builder.em_status(S.A_EMPENHAR, valor=Decimal(f"{100 + i}.00")), personas)
                 for i in range(3)]
    resultado = fila.enviar_pendentes()
    assert resultado["erros"] == 3 and not ReferenciaExterna.objects.exists()
    assert all(status_de(p) == S.CONTABILIZADO_CONSELHO for p in processos)  # pagamento não espera o externo

    sem_registro = {i.referencia for i in conciliacao.conciliar() if i.categoria == "sem_registro"}
    assert sem_registro == {p.numero_gecap for p in processos}

    # O Conselho trabalha enquanto o externo está fora.
    conselho_fiscal.montar_pauta_do_periodo(reuniao, presidente)
    conselho_fiscal.distribuir(reuniao, presidente)
    _analisar_tudo(reuniao, conselho)

    # Volta o serviço: o cron (com a espera vencida) registra os três, uma vez cada.
    SistemaProcessosFalso.limpar_falhas()
    assert fila.enviar_pendentes(agora=timezone.now() + DEPOIS) == {"enviados": 3, "erros": 0}
    assert fila.enviar_pendentes(agora=timezone.now() + DEPOIS) == {"enviados": 0, "erros": 0}
    assert RegistroSistemaFalso.objects.filter(tipo="processo").count() == 3

    # Parecer: a resposta do envio se perde; a nova tentativa não cria um segundo parecer.
    SistemaProcessosFalso.programar_falha("registrar_parecer", depois=True)
    enviar_parecer(reuniao, usuario=presidente)
    fila.enviar_pendentes()
    assert EnvioExterno.objects.get(evento="parecer").situacao == "erro"
    fila.enviar_pendentes(agora=timezone.now() + DEPOIS)
    assert ReferenciaExterna.do_objeto(reuniao, tipo="parecer").count() == 1
    assert RegistroSistemaFalso.objects.filter(tipo="parecer").count() == 1

    # Consulta do parecer falha uma vez; na seguinte, assinado, aprova a pauta.
    ref = ReferenciaExterna.do_objeto(reuniao, tipo="parecer").get()
    SistemaProcessosFalso.assinar_parecer(ref.identificador, numero="02/2026", pdf=pdf_bytes())
    SistemaProcessosFalso.programar_falha("consultar_parecer")
    assert verificar_pareceres()["erros"] == 1
    assert all(status_de(p) == S.CONTABILIZADO_CONSELHO for p in processos)
    SistemaProcessosFalso.limpar_falhas()
    assert verificar_pareceres()["assinados"] == 1
    assert all(status_de(p) == S.APROVADO_PENDENTE_ARQUIVAMENTO for p in processos)
    assert conciliacao.conciliar() == []


def test_arquivamento_exige_registro_externo_quando_a_instalacao_liga(builder, personas, conselho, reuniao, settings):
    """Com a exigência ligada, o processo aprovado só arquiva depois do registro confirmado."""
    settings.SISTEMA_PROCESSOS_EXIGE_REGISTRO_PARA_ARQUIVAR = True
    presidente = conselho["presidente"].user
    SistemaProcessosFalso.programar_falha("registrar_processo")
    processo = _pagar_e_contabilizar(builder.em_status(S.A_EMPENHAR), personas)
    fila.enviar_pendentes()
    conselho_fiscal.montar_pauta_do_periodo(reuniao, presidente)
    conselho_fiscal.distribuir(reuniao, presidente)
    _analisar_tudo(reuniao, conselho)
    conselho_fiscal.registrar_parecer(reuniao, numero="03/2026", arquivo=pdf_upload("parecer.pdf"),
                                      usuario=presidente)  # registro manual do parecer também aprova
    assert status_de(processo) == S.APROVADO_PENDENTE_ARQUIVAMENTO

    from commons.workflow.excecoes import TransicaoBloqueada

    with pytest.raises(TransicaoBloqueada):
        processo.transicionar("arquivar", personas["admin"].user)
    SistemaProcessosFalso.limpar_falhas()
    fila.enviar_pendentes(agora=timezone.now() + DEPOIS)
    processo.refresh_from_db()
    processo.transicionar("arquivar", personas["admin"].user)
    assert status_de(processo) == S.ARQUIVADO
