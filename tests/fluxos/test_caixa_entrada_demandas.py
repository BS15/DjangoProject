"""Caixa de entrada de demandas (workflows/demanda_entrada.yaml).

Fase A do plano de integração (docs/arquitetura/plano_integracao_sistema_processos.md): demanda
registrada à mão, triagem (organizar documentos, avisos com "Estou ciente"), aceite criando processo
(pela tela de novo processo) ou juntando a um existente, devolução com justificativa, reenvio na mesma
demanda e descarte.
"""

from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone

from apps.demandas import services
from apps.demandas.models import Demanda, DocumentoDemanda, calcular_hash
from apps.pagamentos.domain_models import EstadoProcesso, Processo
from commons.workflow.models import TransicaoRegistro
from tests.conftest import pdf_bytes

pytestmark = pytest.mark.django_db

HOJE = timezone.localdate()


def _pdf(nome, paginas=1):
    return SimpleUploadedFile(nome, pdf_bytes(paginas), content_type="application/pdf")


@pytest.fixture
def operador(personas):
    return personas["operador"]


@pytest.fixture
def credor(builder):
    return builder.credor()


def _registrar(operador, builder, credor, **extra):
    dados = {
        "origem": "email", "recebida_em": HOJE.isoformat(), "remetente_nome": "Limpeza Sul Ltda",
        "remetente_contato": "financeiro@limpezasul.example", "assunto": "NFS-e 1532 — limpeza dezembro",
        "credor": credor.pk, "tipo_pagamento": builder.tipo_pagamento("CONTAS FIXAS").pk,
        "numero_documento": "1532", "valor_informado": "4800.00",
        "vencimento_informado": (HOJE + timedelta(days=20)).isoformat(),
        "arquivos": [_pdf("boleto.pdf", 1), _pdf("nfse_1532.pdf", 2)],
    }
    dados.update(extra)
    resposta = operador.post(reverse("demandas:nova"), dados)
    demanda = Demanda.objects.latest("id")
    assert resposta.status_code == 302 and resposta.url == reverse("demandas:detalhe", args=[demanda.pk])
    return demanda


def _dados_capa(builder, demanda, **extra):
    dados = {
        "demanda": demanda.pk,
        "processo-credor": demanda.credor_id,
        "processo-data_vencimento": demanda.vencimento_informado.isoformat(),
        "processo-tipo_pagamento": demanda.tipo_pagamento_id,
        "processo-forma_pagamento": builder.forma_pagamento("PIX").pk,
    }
    dados.update(extra)
    return dados


def _caixa(persona, visao=""):
    resposta = persona.get(reverse("demandas:caixa_entrada") + (f"?visao={visao}" if visao else ""))
    assert resposta.status_code == 200
    return resposta.context["demandas"]


def _estado(obj):
    obj.refresh_from_db()
    return obj.estado


# ---------------------------------------------------------------------------------------------------
# Fluxo feliz: registro → organização → novo processo a partir da demanda
# ---------------------------------------------------------------------------------------------------
@pytest.mark.fluxo_feliz
def test_demanda_vira_processo_com_documentos_na_ordem_da_triagem(operador, builder, credor):
    assert operador.get(reverse("demandas:nova")).status_code == 200
    demanda = _registrar(operador, builder, credor)
    assert demanda.estado == "recebida" and demanda.criado_por == operador.user
    boleto, nota = demanda.documentos.order_by("ordem")
    assert boleto.hash_sha256 and boleto.hash_sha256 != nota.hash_sha256

    # Aparece na caixa (visão padrão).
    assert demanda in _caixa(operador)

    operador.post(reverse("demandas:assumir_action", args=[demanda.pk]))
    assert _estado(demanda) == "em_triagem" and demanda.responsavel == operador.user

    # Organiza: nota primeiro, com tipo; boleto depois.
    tipo_nf = builder.tipo_documento("NOTA FISCAL (NF)", demanda.tipo_pagamento)
    operador.post(reverse("demandas:organizar_documentos_action", args=[demanda.pk]), {
        f"ordem_{nota.pk}": 1, f"tipo_{nota.pk}": tipo_nf.pk, f"incluir_{nota.pk}": "on",
        f"ordem_{boleto.pk}": 2, f"incluir_{boleto.pk}": "on",
    })
    detalhe = operador.get(reverse("demandas:detalhe", args=[demanda.pk]))
    assert detalhe.status_code == 200 and 'id="btn-criar-processo"' in detalhe.content.decode()

    # A tela de novo processo vem preenchida com a demanda.
    tela = operador.get(reverse("pagamentos:processo_create") + f"?demanda={demanda.pk}")
    html = tela.content.decode()
    assert tela.status_code == 200 and 'id="card-demanda-origem"' in html and "id_demanda_ciente" not in html
    assert tela.context["processo_form"].initial["credor"] == credor.pk

    resposta = operador.post(reverse("pagamentos:add_process_action"), _dados_capa(builder, demanda))
    processo = Processo.objects.latest("id")
    assert resposta.status_code == 302 and resposta.url == reverse("pagamentos:process_detail", args=[processo.pk])
    assert _estado(demanda) == "aceita" and demanda.processo == processo and not demanda.juntada

    copias = list(processo.documentos.order_by("ordem"))
    assert [c.tipo.tipo_documento for c in copias] == ["NOTA FISCAL (NF)", services.TIPO_DOCUMENTO_PADRAO]
    nota.refresh_from_db()
    assert nota.documento_processo == copias[0]
    with copias[0].arquivo.open("rb") as f:
        assert calcular_hash(f) == nota.hash_sha256  # o arquivo do processo é o mesmo recebido

    aceite = TransicaoRegistro.do_objeto(demanda).get(transicao="aceitar")
    assert aceite.dados["processo"] == processo.pk and aceite.usuario == operador.user
    # Encerrada: sai da caixa.
    assert demanda not in _caixa(operador)


def test_documento_desmarcado_nao_vai_para_o_processo(operador, builder, credor):
    demanda = _registrar(operador, builder, credor)
    boleto, nota = demanda.documentos.order_by("ordem")
    operador.post(reverse("demandas:organizar_documentos_action", args=[demanda.pk]), {
        f"ordem_{boleto.pk}": 1, f"ordem_{nota.pk}": 2, f"incluir_{nota.pk}": "on",
    })
    operador.post(reverse("pagamentos:add_process_action"), _dados_capa(builder, demanda))
    processo = Processo.objects.latest("id")
    assert processo.documentos.count() == 1


# ---------------------------------------------------------------------------------------------------
# Avisos: nunca bloqueiam, exigem "Estou ciente" e ficam na trilha
# ---------------------------------------------------------------------------------------------------
@pytest.mark.excecao
def test_vencimento_passado_exige_ciencia_e_fica_registrado(operador, builder, credor):
    demanda = _registrar(operador, builder, credor, vencimento_informado=(HOJE - timedelta(days=2)).isoformat())
    assert [a["codigo"] for a in services.avisos(demanda)] == ["vencida"]
    tela = operador.get(reverse("pagamentos:processo_create") + f"?demanda={demanda.pk}")
    assert "id_demanda_ciente" in tela.content.decode()

    capa = _dados_capa(builder, demanda, **{"processo-data_vencimento": (HOJE + timedelta(days=5)).isoformat()})
    antes = Processo.objects.count()
    resposta = operador.post(reverse("pagamentos:add_process_action"), capa)
    assert Processo.objects.count() == antes, "sem ciência o processo não é criado (mesma transação)"
    assert resposta.url == reverse("pagamentos:processo_create") + f"?demanda={demanda.pk}"
    assert _estado(demanda) == "recebida"

    operador.post(reverse("pagamentos:add_process_action"), {**capa, "demanda_ciente": "on"})
    assert _estado(demanda) == "aceita"
    aceite = TransicaoRegistro.do_objeto(demanda).get(transicao="aceitar")
    assert aceite.dados["ciente"] is True and aceite.dados["avisos"][0]["codigo"] == "vencida"
    from commons.workflow.models import AvisoReconhecido

    demanda.refresh_from_db()
    reconhecido = AvisoReconhecido.do_objeto(demanda.processo).get()
    assert reconhecido.codigo == "vencida" and reconhecido.usuario == operador.user


def test_avisos_de_duplicidade(operador, builder, credor):
    primeira = _registrar(operador, builder, credor)
    segunda = _registrar(operador, builder, credor, arquivos=[_pdf("boleto_de_novo.pdf", 1)])
    codigos = {a["codigo"] for a in services.avisos(segunda)}
    assert {"arquivo_duplicado", "nota_em_outra_demanda"} <= codigos

    # Nota já lançada num processo (gestão fiscal).
    processo = builder.criar()
    nota = builder.nota_fiscal(processo)
    nota.nome_emitente = credor
    nota.numero_nota_fiscal = "1532"
    nota.save()
    assert "nota_ja_lancada" in {a["codigo"] for a in services.avisos(primeira)}

    # Descartada não conta mais como duplicidade.
    services.descartar(primeira, justificativa="Reenvio do mesmo boleto.", usuario=operador.user)
    assert "arquivo_duplicado" not in {a["codigo"] for a in services.avisos(segunda)}


# ---------------------------------------------------------------------------------------------------
# Juntar a processo existente
# ---------------------------------------------------------------------------------------------------
def test_juntar_documentos_a_processo_existente(operador, builder, credor):
    processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
    antes = processo.documentos.count()
    demanda = _registrar(operador, builder, credor, arquivos=[_pdf("boleto_corrigido.pdf", 3)],
                         numero_documento="")
    resposta = operador.post(reverse("demandas:juntar_action", args=[demanda.pk]), {"processo": processo.pk})
    assert resposta.url == reverse("pagamentos:process_detail", args=[processo.pk])
    assert _estado(demanda) == "aceita" and demanda.juntada and demanda.processo == processo
    assert processo.documentos.count() == antes + 1


@pytest.mark.excecao
def test_nao_junta_a_processo_encerrado(operador, builder, credor):
    arquivado = builder.em_status(EstadoProcesso.ARQUIVADO)
    demanda = _registrar(operador, builder, credor, numero_documento="")
    operador.post(reverse("demandas:juntar_action", args=[demanda.pk]), {"processo": arquivado.pk})
    assert _estado(demanda) == "recebida" and demanda.processo is None


# ---------------------------------------------------------------------------------------------------
# Devolução, reenvio na mesma demanda e descarte
# ---------------------------------------------------------------------------------------------------
@pytest.mark.excecao
def test_devolucao_com_justificativa_e_reenvio_volta_para_a_caixa(operador, builder, credor):
    demanda = _registrar(operador, builder, credor)
    operador.post(reverse("demandas:devolver_action", args=[demanda.pk]), {"justificativa": ""})
    assert _estado(demanda) == "recebida", "devolução sem justificativa não acontece"

    operador.post(reverse("demandas:devolver_action", args=[demanda.pk]),
                  {"justificativa": "Boleto vencido: envie boleto atualizado."})
    assert _estado(demanda) == "devolvida"
    assert demanda.ultima_devolucao.justificativa == "Boleto vencido: envie boleto atualizado."
    assert demanda in _caixa(operador, "devolvidas")
    assert demanda not in _caixa(operador)

    operador.post(reverse("demandas:reenvio_action", args=[demanda.pk]),
                  {"arquivos": [_pdf("boleto_novo.pdf", 4)], "observacao": "Chegou por e-mail."})
    assert _estado(demanda) == "reenviada" and demanda.reenvios == 1
    novo = demanda.documentos.get(rodada=1)
    assert novo.ordem == 3
    # A mesma demanda segue: pode ser aceita normalmente.
    operador.post(reverse("pagamentos:add_process_action"), _dados_capa(builder, demanda))
    assert _estado(demanda) == "aceita"


def test_descarte_exige_justificativa(operador, builder, credor):
    demanda = _registrar(operador, builder, credor)
    operador.post(reverse("demandas:descartar_action", args=[demanda.pk]), {"justificativa": "Setor errado."})
    assert _estado(demanda) == "descartada"
    # Encerrada: não vira processo.
    resposta = operador.get(reverse("pagamentos:processo_create") + f"?demanda={demanda.pk}")
    assert resposta.url == reverse("demandas:caixa_entrada")


# ---------------------------------------------------------------------------------------------------
# Acesso e integridade
# ---------------------------------------------------------------------------------------------------
@pytest.mark.excecao
def test_acesso_por_perfil(personas, operador, builder, credor):
    demanda = _registrar(operador, builder, credor)
    conselheiro = personas["conselheiro"]
    assert conselheiro.get(reverse("demandas:caixa_entrada")).status_code == 200
    assert conselheiro.get(reverse("demandas:detalhe", args=[demanda.pk])).status_code == 200
    assert conselheiro.get(reverse("demandas:nova")).status_code == 403
    assert conselheiro.post(reverse("demandas:descartar_action", args=[demanda.pk]),
                            {"justificativa": "x"}).status_code == 403
    assert personas["sem_permissao"].get(reverse("demandas:caixa_entrada")).status_code == 403
    assert personas["supervisor"].get(reverse("demandas:nova")).status_code == 200


def test_download_seguro_do_documento_da_demanda(personas, operador, builder, credor):
    demanda = _registrar(operador, builder, credor)
    doc = demanda.documentos.first()
    url = reverse("pagamentos:arquivo_seguro_detail", args=["demanda_doc", doc.pk])
    assert operador.get(url).status_code == 200
    assert personas["sem_permissao"].get(url).status_code == 403


def test_identificador_externo_unico_por_origem(operador, builder, credor):
    a = _registrar(operador, builder, credor)
    Demanda.objects.filter(pk=a.pk).update(origem="sistema_processos", id_externo="1DOC-123")
    b = _registrar(operador, builder, credor)
    with pytest.raises(IntegrityError):
        Demanda.objects.filter(pk=b.pk).update(origem="sistema_processos", id_externo="1DOC-123")


def test_registro_sem_arquivo_nao_e_aceito(operador, builder, credor):
    resposta = operador.post(reverse("demandas:nova"), {
        "origem": "email", "remetente_nome": "X", "assunto": "Sem anexo",
    })
    assert resposta.status_code == 200 and not Demanda.objects.exists()
    assert not DocumentoDemanda.objects.exists()
