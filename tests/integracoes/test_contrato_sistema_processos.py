"""Teste de contrato do adaptador do sistema de processos (plano, seção 5.2).

Roda contra o falso. Para rodar contra a homologação real, aponte
``SISTEMA_PROCESSOS_CONTRATO_BACKEND`` para a classe (ex.: ``...umdoc.UmDoc``) com URL e token no
ambiente: os mesmos testes valem para qualquer implementação.
"""

import hashlib
import os
from decimal import Decimal

import pytest
from django.utils.module_loading import import_string

from commons.integracoes.sistema_processos import (
    DocumentoSaida,
    ErroIntegracao,
    ErroTemporario,
    ParecerConselho,
    RegistroProcesso,
    SistemaProcessos,
)
from commons.integracoes.sistema_processos.falso import SistemaProcessosFalso
from commons.integracoes.sistema_processos.sem import SemSistemaProcessos
from tests.conftest import pdf_bytes

pytestmark = pytest.mark.django_db

CAMINHO = os.getenv("SISTEMA_PROCESSOS_CONTRATO_BACKEND",
                    "commons.integracoes.sistema_processos.falso.SistemaProcessosFalso")
EH_FALSO = CAMINHO.endswith("SistemaProcessosFalso")


@pytest.fixture
def backend():
    SistemaProcessosFalso.limpar_falhas()
    yield import_string(CAMINHO)()
    SistemaProcessosFalso.limpar_falhas()


def _doc(nome="registro.pdf"):
    conteudo = pdf_bytes()
    return DocumentoSaida(nome=nome, conteudo=conteudo, sha256=hashlib.sha256(conteudo).hexdigest())


def _registro(numero="GECAP-2026/990001", protocolo_origem="", chave="k-1"):
    return RegistroProcesso(
        numero_gecap=numero, uuid="00000000-0000-0000-0000-000000000001", assunto="PAGAMENTO", pdf=_doc(),
        manifesto=({"ordem": 1, "sha256": "x"},), credor_nome="Credor", credor_documento="11222333000181",
        valor_bruto=Decimal("100.00"), valor_liquido=Decimal("95.00"), data_pagamento=None, data_vencimento=None,
        tipo_pagamento="CONTAS FIXAS", situacao="contabilizado_conselho", protocolo_origem=protocolo_origem,
        chave_idempotencia=chave,
    )


def test_implementa_o_protocolo(backend):
    assert isinstance(backend, SistemaProcessos)
    assert backend.ativo and backend.verificar_conexao().ok


def test_sem_sistema_nao_faz_nada():
    sem = SemSistemaProcessos()
    assert isinstance(sem, SistemaProcessos)
    assert not sem.ativo and sem.listar_demandas(None) == []
    with pytest.raises(ErroIntegracao):
        sem.registrar_processo(_registro())


@pytest.mark.skipif(not EH_FALSO, reason="cria demanda pelo lado de lá (só o falso)")
def test_demanda_documentos_e_hash(backend):
    conteudo = pdf_bytes(2)
    registro = SistemaProcessosFalso.criar_demanda(assunto="NF 10", remetente="Setor X",
                                                   documentos=[("nf.pdf", conteudo)])
    dto = next(d for d in backend.listar_demandas(None) if d.id == registro.identificador)
    assert dto.protocolo == registro.protocolo and dto.documentos[0].sha256 == hashlib.sha256(conteudo).hexdigest()
    assert backend.baixar_documento(dto.id, dto.documentos[0].id) == conteudo


@pytest.mark.skipif(not EH_FALSO, reason="cria demanda pelo lado de lá (só o falso)")
def test_registro_no_mesmo_processo_da_demanda(backend):
    demanda = SistemaProcessosFalso.criar_demanda(assunto="NF", remetente="X", documentos=[("a.pdf", pdf_bytes())])
    protocolo = backend.registrar_processo(_registro(protocolo_origem=demanda.identificador))
    assert protocolo.identificador == demanda.identificador
    assert backend.consultar_processo(demanda.identificador).numero_gecap == "GECAP-2026/990001"


def test_registro_novo_busca_por_numero_e_idempotencia(backend):
    protocolo = backend.registrar_processo(_registro())
    assert backend.buscar_por_numero_gecap("GECAP-2026/990001").identificador == protocolo.identificador
    de_novo = backend.registrar_processo(_registro())  # mesma chave de idempotência
    assert de_novo.identificador == protocolo.identificador
    assert backend.consultar_processo(protocolo.identificador).hash_documento == protocolo.hash_registrado


@pytest.mark.skipif(not EH_FALSO, reason="falhas programadas só no falso")
def test_falhas_programadas(backend):
    SistemaProcessosFalso.programar_falha("registrar_processo")
    with pytest.raises(ErroTemporario):
        backend.registrar_processo(_registro())
    SistemaProcessosFalso.programar_falha("registrar_processo", depois=True)
    with pytest.raises(ErroTemporario):
        backend.registrar_processo(_registro(numero="GECAP-2026/990002", chave="k-2"))
    assert backend.buscar_por_numero_gecap("GECAP-2026/990002") is not None  # registrou; a resposta "se perdeu"


def test_complemento_e_parecer(backend):
    protocolo = backend.registrar_processo(_registro())
    backend.anexar_documento(protocolo.identificador, _doc("complemento.pdf"))
    parecer = backend.registrar_parecer(ParecerConselho(
        reuniao="REUNIAO-1", periodo="T1", minuta=_doc("minuta.pdf"), dossie=_doc("dossie.pdf"),
        processos=({"numero_gecap": "GECAP-2026/990001", "protocolo": protocolo.protocolo},)))
    assert not backend.consultar_parecer(parecer.identificador).assinado
    if EH_FALSO:
        SistemaProcessosFalso.assinar_parecer(parecer.identificador, numero="01/2026", pdf=pdf_bytes())
        situacao = backend.consultar_parecer(parecer.identificador)
        assert situacao.assinado and situacao.numero == "01/2026" and situacao.pdf_assinado.startswith(b"%PDF")
