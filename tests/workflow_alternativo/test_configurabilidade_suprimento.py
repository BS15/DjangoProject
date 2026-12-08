"""Suprimento de fundos configurável pelo YAML (Fase 4 do plano de reestruturação).

O cenário ``definicoes_suprimento/etapa_extra`` renomeia todos os códigos de estado e de transição
do suprimento e da prestação e acrescenta uma etapa (conferência do controle interno, por grupo)
antes da aprovação. As telas e serviços continuam funcionando porque chamam ações (``acao:``),
consultam etiquetas e acham a fila de revisão pelo painel da rota.
"""

import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth.models import Group
from django.urls import reverse

from apps.pagamentos.domain_models import DevolucaoProcessual, EstadoProcesso
from apps.suprimentos.models import PrestacaoContasSuprimento, SuprimentoDeFundos
from apps.suprimentos.services.processo_integration import FORMA_PAGAMENTO_SUPRIMENTO
from commons.workflow import carregador
from commons.workflow.carga import posicionar
from commons.workflow.excecoes import TransicaoBloqueada
from tests.conftest import pdf_upload

pytestmark = pytest.mark.django_db

CENARIO = Path(__file__).parent / "definicoes_suprimento" / "etapa_extra"


@pytest.fixture
def cenario_etapa_extra():
    base = Path(settings.BASE_DIR) / "workflows"
    destino = Path(tempfile.mkdtemp(prefix="wf_suprimento_"))
    try:
        for arquivo in base.glob("*.yaml"):
            shutil.copy(arquivo, destino)
        for arquivo in CENARIO.glob("*.yaml"):
            shutil.copy(arquivo, destino)
        repo, falhas = carregador.carregar([destino], Path("/nao/existe"))
    finally:
        shutil.rmtree(destino, ignore_errors=True)
    assert not falhas, [str(f) for f in falhas]
    carregador.definir_repositorio(repo)
    yield repo
    carregador.definir_repositorio(None)


@pytest.fixture
def suprido(persona_factory, builder):
    persona = persona_factory("suprido")
    persona.credor = builder.credor(usuario=persona.user, tipo="PF")
    return persona


def test_fluxo_renomeado_com_etapa_extra(cenario_etapa_extra, personas, persona_factory, suprido, builder,
                                         settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    operador = personas["operador"]
    Group.objects.get_or_create(name="CONTROLE INTERNO")
    controle = persona_factory("controle", grupos=["CONTROLE INTERNO"])

    processo = builder.criar(EstadoProcesso.A_EMPENHAR, tipo="SUPRIMENTO DE FUNDOS", forma=FORMA_PAGAMENTO_SUPRIMENTO,
                             credor=suprido.credor, valor=Decimal("500.00"))
    suprimento = SuprimentoDeFundos.objects.create(
        suprido=suprido.credor, valor_liquido=Decimal("500.00"), taxa_saque=Decimal(0),
        inicio_periodo="2026-01-01", fim_periodo="2026-01-31", processo=processo,
    )
    assert suprimento.estado == "em_aplicacao"
    posicionar(processo, EstadoProcesso.PAGO_EM_CONFERENCIA)

    # Suprido lança despesa e envia (ação "enviar" = transição "submeter").
    assert suprido.get(reverse("suprimentos:suprimento_detail", args=[suprimento.pk])).status_code == 200
    resposta = suprido.post(reverse("suprimentos:adicionar_despesa_action", args=[suprimento.pk]), {
        "data": "2026-01-10", "estabelecimento": "Papelaria", "nota_fiscal": "1", "detalhamento": "Papel",
        "valor": "300.00", "arquivo": pdf_upload("nf.pdf"),
    })
    assert resposta.status_code == 302 and suprimento.despesas.count() == 1
    suprido.post(reverse("suprimentos:enviar_prestacao_suprimento_action", args=[suprimento.pk]), {
        "confirma_fidedignidade": "on", "comprovante_devolucao": pdf_upload("gru.pdf"), "data_devolucao": "2026-02-01",
    })
    prestacao = PrestacaoContasSuprimento.objects.get(suprimento=suprimento)
    assert prestacao.estado == "em_conferencia"

    # A fila de revisão mostra os estados do painel ligado à rota (as duas etapas).
    fila = operador.get(reverse("suprimentos:revisar_prestacoes_list"))
    assert reverse("suprimentos:revisar_prestacao_detail", args=[prestacao.pk]) in fila.content.decode()

    # Aprovar ainda não parte deste estado: a etapa nova vem antes.
    assert operador.post(reverse("suprimentos:aprovar_prestacao_suprimento_action", args=[prestacao.pk])).status_code == 302
    prestacao.refresh_from_db()
    assert prestacao.estado == "em_conferencia"
    with pytest.raises(TransicaoBloqueada):
        prestacao.transicionar("conferir", operador.user)  # papel do controle interno, por grupo
    prestacao.transicionar("conferir", controle.user)

    # A conferência do processo segue travada até a aprovação.
    with pytest.raises(TransicaoBloqueada, match="prestação de contas"):
        processo.transicionar("conferir", operador.user)

    # Aprovação (ação "aprovar" = transição "homologar") pela tela de sempre.
    assert operador.post(reverse("suprimentos:aprovar_prestacao_suprimento_action", args=[prestacao.pk])).status_code == 302
    prestacao.refresh_from_db()
    suprimento.refresh_from_db()
    assert prestacao.estado == "homologada"
    assert suprimento.estado == "prestado"
    assert suprimento.rotulo_estado == "CONTAS PRESTADAS"
    assert DevolucaoProcessual.objects.get(processo=processo).valor_devolvido == Decimal("200.00")
    assert processo.workflow.verificar(processo, "conferir") == []

    # Etiqueta aceita_despesas fora do estado: sem novos lançamentos; cancelar (= "anular") segue disponível.
    hub = operador.get(reverse("suprimentos:suprimento_detail", args=[suprimento.pk])).content.decode()
    assert "Cancelar Suprimento" in hub
