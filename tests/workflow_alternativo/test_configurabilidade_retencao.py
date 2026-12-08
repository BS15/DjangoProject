"""Retenção de imposto configurável pelo YAML (Fase 4 do plano de reestruturação).

O cenário ``definicoes_retencao/etapa_extra`` renomeia todos os códigos de estado e de transição da
retenção e acrescenta uma conferência do controle interno (por grupo) depois do registro da guia. As
telas e serviços continuam funcionando porque chamam ações (``acao:``) e consultam etiquetas.
"""

import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.pagamentos.domain_models import EstadoProcesso, Processo
from apps.retencoes.filters import RetencaoIndividualFilter
from apps.retencoes.models import (
    CodigosImposto,
    DocumentoPagamentoImposto,
    RetencaoImposto,
)
from commons.workflow import carregador
from commons.workflow.carga import posicionar
from commons.workflow.excecoes import TransicaoBloqueada
from tests.conftest import pdf_bytes

pytestmark = pytest.mark.django_db

CENARIO = Path(__file__).parent / "definicoes_retencao" / "etapa_extra"
GRUPO_OPERADOR_RETENCOES = "OPERADOR(A) DE RETENÇÕES"


@pytest.fixture
def cenario_etapa_extra():
    base = Path(settings.BASE_DIR) / "workflows"
    destino = Path(tempfile.mkdtemp(prefix="wf_retencao_"))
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


def test_fluxo_renomeado_com_etapa_extra(cenario_etapa_extra, persona_factory, builder, settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    fiscal = persona_factory("fiscal", grupos=[GRUPO_OPERADOR_RETENCOES])
    Group.objects.get_or_create(name="CONTROLE INTERNO")
    controle = persona_factory("controle", grupos=["CONTROLE INTERNO"])

    codigo = CodigosImposto.objects.create(codigo="1708", aliquota=Decimal("1.50"), regra_competencia="pagamento")
    processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
    nota = builder.nota_fiscal(processo, valor=Decimal("1000.00"))
    retencao = RetencaoImposto.objects.create(
        nota_fiscal=nota, beneficiario=builder.credor(), codigo=codigo, valor=Decimal("15.00"),
        data_pagamento=timezone.localdate(), rendimento_tributavel=Decimal("1000.00"),
    )
    assert retencao.estado == "lancada"

    # Filtros listam os estados da definição vigente.
    escolhas = dict(RetencaoIndividualFilter({}, queryset=RetencaoImposto.objects.none()).form.fields["status"].choices)
    assert escolhas.get("guia_paga") == "GUIA PAGA - A CONFERIR"

    # Agrupar pela tela (ação "agrupar" = transição "incluir_em_guia").
    resposta = fiscal.post(reverse("retencoes:agrupar_retencoes_action"), {"retencao_ids": [retencao.pk]})
    assert resposta.status_code == 302
    retencao.refresh_from_db()
    assert retencao.estado == "em_guia" and retencao.processo_pagamento_id

    # Guia e comprovante pela tela (ação "registrar_recolhimento" = transição "pagar_guia").
    recolhimento = DocumentoPagamentoImposto.objects.get(processo_recolhimento=retencao.processo_pagamento)
    # A guia foi paga (processo lançado): só então o comprovante do recolhimento entra.
    posicionar(Processo.objects.get(pk=retencao.processo_pagamento_id), "lancado_aguardando_comprovante")
    fiscal.post(reverse("retencoes:anexar_documentos_retencoes_action"), {
        "recolhimento_id": str(recolhimento.pk),
        "guia_arquivo": SimpleUploadedFile("darf.pdf", pdf_bytes(), content_type="application/pdf"),
        "comprovante_arquivo": SimpleUploadedFile("comp.pdf", pdf_bytes(), content_type="application/pdf"),
    })
    retencao.refresh_from_db()
    assert retencao.estado == "guia_paga"
    assert retencao.rotulo_estado == "GUIA PAGA - A CONFERIR"

    # Sem a etiqueta `recolhida`, a retenção ainda conta como pendente no processo que reteve.
    from apps.retencoes import fluxo
    assert retencao.estado not in fluxo.estados_com_etiqueta(fluxo.RECOLHIDA)

    # Etapa nova: só o controle interno confere.
    with pytest.raises(TransicaoBloqueada):
        retencao.transicionar("conferir_recolhimento", fiscal.user)
    retencao.transicionar("conferir_recolhimento", controle.user)
    retencao.refresh_from_db()
    assert retencao.estado == "quitada"
    assert retencao.estado in fluxo.estados_com_etiqueta(fluxo.RECOLHIDA)

    # O painel fiscal mostra o rótulo configurado.
    painel = fiscal.get(reverse("retencoes:impostos_list"), {"visao": "individual"})
    assert painel.status_code == 200
    assert "RECOLHIMENTO CONFERIDO" in painel.content.decode()
