"""Fluxo de Retenções de Impostos — docs/fluxos/retencoes.md.

Fluxo feliz: preparar revisão (§3.1) → página de revisão (§3.2) → agrupar em um processo IMPOSTOS
por código × competência (§4) → anexar guia e comprovante ao recolhimento (§5) → turnpike de
comprovantes satisfeito (§6).
Exceções: seleção vazia, retenções já agrupadas, recolhimento inexistente, arquivos ausentes,
re-anexação, retenção tardia (D8), turnpike bloqueando processo IMPOSTOS incompleto.
"""

from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.pagamentos.domain_models import (
    EstadoProcesso,
    Processo,
    SubtiposDePagamento,
    TiposDePagamento,
)
from apps.retencoes.models import (
    CodigosImposto,
    DocumentoPagamentoImposto,
    RetencaoImposto,
)
from apps.retencoes.services.impostos import agrupar_retencoes_em_recolhimentos
from commons.workflow.api import get_workflow
from commons.workflow.models import TransicaoRegistro
from tests.conftest import avancar, baixa_do_recolhimento, pdf_bytes, status_de

pytestmark = pytest.mark.django_db

HOJE = timezone.localdate()
GRUPO_OPERADOR_RETENCOES = "OPERADOR(A) DE RETENÇÕES"
PERMISSOES_OPERADOR_RETENCOES = {
    "retencoes.pode_visualizar_retencoes",
    "retencoes.pode_agrupar_retencoes",
    "retencoes.pode_registrar_recolhimento",
    "retencoes.pode_gerar_reinf",
}


def test_grupo_operador_de_retencoes_esta_provisionado(persona_factory):
    """catalogo_permissoes_grupos.md (Fiscal): o setup_headstart cria o grupo com as permissões por ação."""
    operador = persona_factory("ret", grupos=[GRUPO_OPERADOR_RETENCOES]).user
    assert PERMISSOES_OPERADOR_RETENCOES <= operador.get_all_permissions()
    assert not operador.has_perm("retencoes.pode_transmitir_reinf")  # transmissão fica com a contadora (D9)
    assert operador.has_perm("pagamentos.pode_visualizar_processos_pagamento")
    assert not operador.has_perm("pagamentos.pode_editar_processos_pagamento")


def test_views_do_modulo_usam_permissoes_por_acao():
    """Nenhuma view de retenções usa a trava única legada (retencoes.acesso_backoffice, nunca provisionada)."""
    from tests.integridade.rotas import permissoes_declaradas, todas_rotas

    rotas = [r for r in todas_rotas() if r.nome.startswith("retencoes:")]
    assert rotas
    for rota in rotas:
        perms = permissoes_declaradas(rota.callback)
        assert perms and all(p.startswith("retencoes.pode_") for p in perms), (rota.nome, perms)


@pytest.fixture
def fiscal(persona_factory):
    """Operador de retenções com o grupo canônico, exatamente como em produção."""
    return persona_factory("fiscal", grupos=[GRUPO_OPERADOR_RETENCOES])


@pytest.fixture
def nova_retencao(builder):
    seq = {"n": 0}

    def criar(valor=Decimal("100.00"), processo_pagamento=None, codigo="1708"):
        """Por padrão todas as retenções usam o mesmo código e a mesma competência (mês corrente),
        como exige a regra 1 código × 1 competência = 1 recolhimento."""
        seq["n"] += 1
        codigo, _ = CodigosImposto.objects.get_or_create(
            codigo=codigo, defaults={"aliquota": Decimal("1.50"), "regra_competencia": "pagamento"}
        )
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
        nota = builder.nota_fiscal(processo, valor=Decimal("1000.00"))
        retencao = RetencaoImposto.objects.create(
            nota_fiscal=nota, beneficiario=builder.credor(), codigo=codigo, valor=valor,
            data_pagamento=HOJE, rendimento_tributavel=Decimal("1000.00"),
            processo_pagamento=processo_pagamento,
        )
        return retencao
    return criar


@pytest.fixture
def retencao_agrupada(nova_retencao, fiscal):
    """Semeia o resultado do §4 pelo serviço, para testar §5/§6 isolados do agrupamento via HTTP."""
    def criar(**kwargs):
        retencao = nova_retencao(**kwargs)
        agrupar_retencoes_em_recolhimentos([retencao], fiscal.user)
        retencao.refresh_from_db()
        return retencao
    return criar


def _recolhimento(retencao):
    retencao.refresh_from_db()
    return DocumentoPagamentoImposto.objects.get(processo_recolhimento=retencao.processo_pagamento)


def _agrupar(persona, *retencoes, ciente=True):
    """Agrupa pela tela; por padrão marca "Estou ciente" (as retenções do fixture são do mês corrente)."""
    dados = {"retencao_ids": [r.pk for r in retencoes]}
    if ciente:
        dados["confirmar_avisos"] = "1"
    return persona.post(reverse("retencoes:agrupar_retencoes_action"), dados)


def _anexar(persona, retencao, guia=True, comprovante=True, recolhimento_id=None):
    """Guia anexada, baixa do processo com o comprovante do banco e confirmação pela tela do operador."""
    if recolhimento_id is None:
        recolhimento = _recolhimento(retencao)
        if not recolhimento.comprovante_id:
            baixa_do_recolhimento(recolhimento, persona.user, guia=guia, comprovante=comprovante)
        recolhimento_id = recolhimento.pk
    return persona.post(reverse("retencoes:confirmar_recolhimento_action"), {"recolhimento_id": str(recolhimento_id)})


def _processo_agrupado(retencao):
    retencao.refresh_from_db()
    return retencao.processo_pagamento


@pytest.mark.fluxo_feliz
class TestFluxoFelizRetencoes:
    def test_painel_abre(self, fiscal):
        assert fiscal.get(reverse("retencoes:impostos_list")).status_code == 200

    @pytest.mark.parametrize("visao", ["individual", "nf", "processo", "recolhimento"])
    def test_painel_abre_com_retencoes(self, fiscal, nova_retencao, visao):
        """§2: as três visões listam retenções existentes (links para o processo incluídos)."""
        nova_retencao()
        assert fiscal.get(reverse("retencoes:impostos_list"), {"visao": visao}).status_code == 200

    def test_preparar_revisao_redireciona_com_ids(self, fiscal, nova_retencao):
        r1, r2 = nova_retencao(), nova_retencao()
        resposta = fiscal.post(reverse("retencoes:preparar_revisao_agrupamento_action"), {"retencao_ids": [r1.pk, r2.pk]})
        assert resposta.status_code == 302
        assert reverse("retencoes:revisar_agrupamento_detail") in resposta.url
        assert str(r1.pk) in resposta.url and str(r2.pk) in resposta.url

    def test_pagina_de_revisao_totaliza(self, fiscal, nova_retencao):
        r1, r2 = nova_retencao(Decimal("100.00")), nova_retencao(Decimal("50.00"))
        resposta = fiscal.get(reverse("retencoes:revisar_agrupamento_detail"), {"ids": f"{r1.pk},{r2.pk}"})
        assert resposta.status_code == 200
        assert resposta.context["qtd"] == 2
        assert resposta.context["total_valor"] == Decimal("150.00")
        assert resposta.context["total_base"] == Decimal("2000.00")

    def test_agrupar_cria_processo_impostos(self, fiscal, nova_retencao):
        r1, r2 = nova_retencao(Decimal("100.00")), nova_retencao(Decimal("50.00"))
        resposta = _agrupar(fiscal, r1, r2)
        processo = _processo_agrupado(r1)
        assert processo is not None and _processo_agrupado(r2) == processo
        assert resposta.status_code == 302
        assert processo.tipo_pagamento.tipo_pagamento == "IMPOSTOS"
        assert status_de(processo) == EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO
        assert processo.valor_bruto == processo.valor_liquido == Decimal("150.00")
        assert processo.credor.nome == "Órgão Arrecadador (A Definir)"
        assert processo.forma_pagamento.forma_pagamento == "GERENCIADOR/BOLETO BANCÁRIO"
        relatorio = processo.documentos.get(ordem=1)
        assert "RETENÇÕES AGRUPADAS" in relatorio.tipo.tipo_documento.upper()

    def test_agrupar_redireciona_para_detalhe_do_processo(self, fiscal, nova_retencao):
        """retencoes.md §4: após agrupar, vai ao detalhe (o operador de retenções não edita processos)."""
        r1 = nova_retencao()
        resposta = _agrupar(fiscal, r1)
        processo = _processo_agrupado(r1)
        assert resposta.url == reverse("pagamentos:process_detail", kwargs={"pk": processo.pk})

    def test_agrupar_cria_recolhimento_com_relacao(self, fiscal, nova_retencao):
        r1 = nova_retencao()
        _agrupar(fiscal, r1)
        recolhimento = _recolhimento(r1)
        assert (recolhimento.codigo_imposto_id, recolhimento.competencia) == (r1.codigo_id, r1.competencia)
        assert recolhimento.relatorio.processo_id == recolhimento.processo_recolhimento_id
        assert not recolhimento.guia_id and not recolhimento.comprovante_id

    def test_anexar_guia_e_comprovante(self, fiscal, retencao_agrupada):
        r1 = retencao_agrupada()
        resposta = _anexar(fiscal, r1)
        recolhimento = _recolhimento(r1)
        assert resposta.status_code == 302
        assert recolhimento.documentacao_completa()
        assert {recolhimento.guia.processo_id, recolhimento.comprovante.processo_id} == {r1.processo_pagamento_id}

    def test_processo_impostos_documentado_passa_no_turnpike_de_comprovantes(self, fiscal, retencao_agrupada):
        """retencoes.md §5 + §6: após anexar guia e comprovante o processo pode avançar para PAGO - EM CONFERÊNCIA."""
        r1 = retencao_agrupada()
        _anexar(fiscal, r1)
        processo = Processo.objects.get(pk=_processo_agrupado(r1).pk)
        erros = get_workflow(processo).verificar(processo, "registrar_comprovante")
        assert not [e for e in erros if "recolhimento" in e.lower()], erros

    def test_fluxo_pela_interface_painel_modal_anexacao(self, fiscal, nova_retencao):
        """Etapa 7: agrupar → visão Recolhimento mostra o formulário → POST → recolhimento completo."""
        r1 = nova_retencao()
        _agrupar(fiscal, r1)
        recolhimento = _recolhimento(r1)
        painel = fiscal.get(reverse("retencoes:impostos_list"), {"visao": "recolhimento"})
        html = painel.content.decode()
        assert painel.status_code == 200
        # Antes da autorização o painel oferece a guia; o comprovante vem da baixa do processo.
        assert reverse("retencoes:anexar_guia_recolhimento_action") in html
        assert f'name="recolhimento_id" value="{recolhimento.pk}"' in html
        assert 'enctype="multipart/form-data"' in html
        _anexar(fiscal, r1)
        recolhimento.refresh_from_db()
        assert recolhimento.documentacao_completa()


@pytest.mark.excecao
class TestExcecoesRetencoes:
    @pytest.mark.parametrize("rota", ["preparar_revisao_agrupamento_action", "agrupar_retencoes_action",
                                      "confirmar_recolhimento_action"])
    def test_selecao_vazia_volta_ao_painel(self, fiscal, rota):
        resposta = fiscal.post(reverse(f"retencoes:{rota}"), {})
        assert resposta.status_code == 302
        assert resposta.url == reverse("retencoes:impostos_list")

    def test_revisao_sem_elegiveis_volta_ao_painel(self, fiscal, nova_retencao, builder):
        ja_agrupada = nova_retencao(processo_pagamento=builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO))
        resposta = fiscal.get(reverse("retencoes:revisar_agrupamento_detail"), {"ids": str(ja_agrupada.pk)})
        assert resposta.status_code == 302

    def test_revisao_com_ids_invalidos_nao_quebra(self, fiscal):
        resposta = fiscal.get(reverse("retencoes:revisar_agrupamento_detail"), {"ids": "abc,,-1"})
        assert resposta.status_code < 500

    def test_agrupamento_e_idempotente(self, fiscal, nova_retencao):
        """§4 item 1: retenções já agrupadas não entram em um segundo processo."""
        r1 = nova_retencao()
        _agrupar(fiscal, r1)
        antes = Processo.objects.count()
        _agrupar(fiscal, r1)
        assert Processo.objects.count() == antes

    def test_agrupamento_de_valor_zero_e_recusado(self, fiscal, nova_retencao):
        r1 = nova_retencao(Decimal("0.00"))
        antes = Processo.objects.count()
        _agrupar(fiscal, r1)
        assert Processo.objects.count() == antes
        assert _processo_agrupado(r1) is None

    @pytest.mark.parametrize("ajuste", [{"guia": False}, {"comprovante": False}, {"recolhimento_id": "x"},
                                        {"recolhimento_id": 999999}])
    def test_anexacao_com_entrada_invalida_e_recusada(self, fiscal, retencao_agrupada, ajuste):
        r1 = retencao_agrupada()
        resposta = _anexar(fiscal, r1, **ajuste)
        recolhimento = _recolhimento(r1)
        assert resposta.status_code == 302
        assert not recolhimento.documentacao_completa()
        assert not recolhimento.comprovante_confirmado_em

    def test_reanexacao_e_recusada(self, fiscal, retencao_agrupada):
        r1 = retencao_agrupada()
        _anexar(fiscal, r1)
        guia = _recolhimento(r1).guia_id
        docs = r1.processo_pagamento.documentos.count()
        _anexar(fiscal, r1)
        assert _recolhimento(r1).guia_id == guia
        assert r1.processo_pagamento.documentos.count() == docs

    def test_turnpike_bloqueia_processo_impostos_sem_documentacao(self, fiscal, retencao_agrupada):
        r1 = retencao_agrupada()
        processo = _processo_agrupado(r1)
        erros = get_workflow(processo).verificar(processo, "registrar_comprovante")
        assert any("recolhimento" in e.lower() and "guia" in e for e in erros)

    def test_retencao_sem_competencia_nao_e_agrupada(self, fiscal, nova_retencao):
        r1 = nova_retencao()
        RetencaoImposto.objects.filter(pk=r1.pk).update(competencia=None)
        _agrupar(fiscal, r1)
        assert _processo_agrupado(r1) is None

    def test_retencao_tardia_entra_no_processo_ainda_nao_enviado(self, fiscal, nova_retencao):
        """D8: o par já tem processo, ainda não enviado para autorização → a retenção entra nele."""
        r1 = nova_retencao(Decimal("100.00"))
        _agrupar(fiscal, r1)
        processo = _processo_agrupado(r1)
        r2 = nova_retencao(Decimal("40.00"))
        resposta = _agrupar(fiscal, r2)
        processo.refresh_from_db()
        assert _processo_agrupado(r2) == processo
        assert processo.valor_liquido == processo.valor_bruto == Decimal("140.00")
        assert resposta.url == reverse("pagamentos:process_detail", kwargs={"pk": processo.pk})
        assert DocumentoPagamentoImposto.objects.filter(codigo_imposto=r1.codigo, competencia=r1.competencia).count() == 1

    def test_retencao_tardia_e_recusada_apos_envio_para_autorizacao(self, fiscal, nova_retencao, personas):
        r1 = nova_retencao()
        _agrupar(fiscal, r1)
        processo = _processo_agrupado(r1)
        fiscal.post(reverse("retencoes:anexar_guia_recolhimento_action"), {
            "recolhimento_id": _recolhimento(r1).pk, "valor_guia": "100.00", "vencimento_guia": "2099-12-31",
            "guia_arquivo": SimpleUploadedFile("darf.pdf", pdf_bytes(), content_type="application/pdf"),
        })
        avancar(processo, EstadoProcesso.A_PAGAR_ENVIADO_PARA_AUTORIZACAO, personas["operador"].user)
        r2 = nova_retencao()
        _agrupar(fiscal, r2)
        processo.refresh_from_db()
        assert _processo_agrupado(r2) is None
        assert processo.valor_liquido == Decimal("100.00")

    def test_operador_de_contas_a_pagar_nao_agrupa_retencoes(self, personas, nova_retencao):
        """Segregação: agrupar retenções é do operador de retenções, não do contas a pagar."""
        r1 = nova_retencao()
        assert _agrupar(personas["operador"], r1).status_code == 403
        assert _processo_agrupado(r1) is None


# ---------------------------------------------------------------------------
# Defeitos do diagnóstico de 2026-12 (docs/qualidade/plano_correcao_retencoes.md)
# ---------------------------------------------------------------------------
def test_agrupamento_separa_por_codigo_de_imposto(fiscal, nova_retencao):
    """Regra: um processo de recolhimento por (código de imposto, competência)."""
    inss, irrf = nova_retencao(codigo="1162"), nova_retencao(codigo="1708")
    _agrupar(fiscal, inss, irrf)
    p_inss, p_irrf = _processo_agrupado(inss), _processo_agrupado(irrf)
    assert p_inss is not None and p_irrf is not None
    assert p_inss != p_irrf


def test_retencao_agrupada_muda_de_status(fiscal, nova_retencao):
    r1 = nova_retencao()
    _agrupar(fiscal, r1)
    r1.refresh_from_db()
    assert r1.processo_pagamento is not None
    assert r1.rotulo_estado == "AGRUPADA"
    assert TransicaoRegistro.do_objeto(r1).filter(transicao="agrupar", usuario=fiscal.user).exists()


def test_retencao_recolhida_apos_anexar_guia_e_comprovante(fiscal, nova_retencao):
    r1 = nova_retencao()
    _agrupar(fiscal, r1)
    _anexar(fiscal, r1)
    r1.refresh_from_db()
    assert r1.rotulo_estado == "RECOLHIDA"
    assert TransicaoRegistro.do_objeto(r1).filter(transicao="registrar_recolhimento", usuario=fiscal.user).exists()


def test_agrupamento_separa_por_competencia(fiscal, nova_retencao):
    from datetime import date
    r1, r2 = nova_retencao(), nova_retencao()
    RetencaoImposto.objects.filter(pk=r2.pk).update(competencia=date(2025, 1, 1))
    _agrupar(fiscal, r1, r2)
    assert _processo_agrupado(r1) != _processo_agrupado(r2)


def test_painel_marca_retencao_documentada(fiscal, retencao_agrupada):
    r1 = retencao_agrupada()
    _anexar(fiscal, r1)
    resposta = fiscal.get(reverse("retencoes:impostos_list"), {"visao": "individual"})
    assert resposta.status_code == 200
    linha = next(r for r in resposta.context["retencoes"] if r.pk == r1.pk)
    assert linha.documentacao_completa


def _templates_que_referenciam(nome_url):
    from tests.integridade.rotas import referencias_de_url
    return {arq for arq in referencias_de_url().get(nome_url, set()) if arq.endswith(".html")}


def test_anexacao_tem_formulario_na_interface():
    assert _templates_que_referenciam("retencoes:confirmar_recolhimento_action")


def test_painel_reinf_esta_no_menu():
    assert "commons/templates/partials/sidebar.html" in _templates_que_referenciam("retencoes:reinf_list")


# ---------------------------------------------------------------------------
# Subtipo do processo de recolhimento (ISS por prefeitura, INSS de terceiros, tributos federais)
# ---------------------------------------------------------------------------
def test_recolhimento_recebe_subtipo_configurado_no_codigo(nova_retencao, fiscal):
    def subtipo(nome):  # subtipos de ISS vêm da configuração da instalação (IMPOSTOS_MUNICIPIOS_ISS)
        impostos = TiposDePagamento.objects.get(tipo_pagamento="IMPOSTOS")
        return SubtiposDePagamento.objects.get_or_create(tipo_pagamento=impostos, subtipo_pagamento=nome)[0]

    floripa, blumenau = nova_retencao(codigo="ISS-FLN"), nova_retencao(codigo="ISS-BNU")
    CodigosImposto.objects.filter(codigo="ISS-FLN").update(subtipo_pagamento=subtipo("ISS - FLORIANÓPOLIS"))
    CodigosImposto.objects.filter(codigo="ISS-BNU").update(subtipo_pagamento=subtipo("ISS - BLUMENAU"))
    floripa.refresh_from_db()
    blumenau.refresh_from_db()

    agrupar_retencoes_em_recolhimentos([floripa, blumenau], fiscal.user)

    assert _processo_agrupado(floripa).subtipo_pagamento == subtipo("ISS - FLORIANÓPOLIS")
    assert _processo_agrupado(blumenau).subtipo_pagamento == subtipo("ISS - BLUMENAU")


@pytest.mark.parametrize(("codigo", "serie", "esperado"), [
    ("1162", "S2000", "INSS DE TERCEIROS"),
    ("1708", "S4000", "TRIBUTOS FEDERAIS"),
])
def test_codigo_da_reinf_sem_subtipo_segue_a_serie(nova_retencao, fiscal, codigo, serie, esperado):
    retencao = nova_retencao(codigo=codigo)
    CodigosImposto.objects.filter(codigo=codigo).update(serie_reinf=serie)
    retencao.refresh_from_db()

    agrupar_retencoes_em_recolhimentos([retencao], fiscal.user)

    assert _processo_agrupado(retencao).subtipo_pagamento.subtipo_pagamento == esperado


def test_codigo_sem_subtipo_e_fora_da_reinf_fica_sem_subtipo(nova_retencao, fiscal):
    retencao = nova_retencao(codigo="9999")

    agrupar_retencoes_em_recolhimentos([retencao], fiscal.user)

    assert _processo_agrupado(retencao).subtipo_pagamento is None


# ---------------------------------------------------------------------------
# Ciclo da retenção no motor de workflow (workflows/retencao_imposto.yaml)
# ---------------------------------------------------------------------------
def test_retencao_nasce_no_estado_inicial_do_workflow(nova_retencao):
    retencao = nova_retencao()
    assert retencao.estado == get_workflow(retencao).definicao.estado_inicial.codigo
    assert TransicaoRegistro.do_objeto(retencao).filter(transicao="__inicio__").exists()


def test_agrupar_sem_processo_de_recolhimento_e_bloqueado(fiscal, nova_retencao):
    from commons.workflow.excecoes import TransicaoBloqueada

    retencao = nova_retencao()
    with pytest.raises(TransicaoBloqueada, match="processo de recolhimento"):
        retencao.transicionar("agrupar", fiscal.user)


def test_recolher_sem_guia_e_comprovante_e_bloqueado(fiscal, retencao_agrupada):
    from commons.workflow.excecoes import TransicaoBloqueada

    retencao = retencao_agrupada()
    with pytest.raises(TransicaoBloqueada, match="guia e comprovante"):
        retencao.transicionar("registrar_recolhimento", fiscal.user)


def test_estado_nao_muda_fora_do_motor(nova_retencao):
    from django.core.exceptions import ValidationError

    retencao = nova_retencao()
    with pytest.raises(ValidationError):
        RetencaoImposto.objects.filter(pk=retencao.pk).update(estado="recolhida")
    retencao.estado = "recolhida"
    with pytest.raises(ValidationError):
        retencao.save()


def test_usuario_sem_papel_nao_agrupa(persona_factory, nova_retencao):
    retencao = nova_retencao()
    intruso = persona_factory("sem_papel")
    resposta = _agrupar(intruso, retencao)
    assert resposta.status_code == 403
    retencao.refresh_from_db()
    assert retencao.processo_pagamento_id is None


def test_conferencia_so_libera_retencao_recolhida(fiscal, nova_retencao):
    """O painel de conferência marca o processo com retenção ainda não recolhida (etiqueta `recolhida`)."""
    from apps.retencoes import fluxo

    retencao = nova_retencao()
    _agrupar(fiscal, retencao)
    retencao.refresh_from_db()
    assert retencao.estado not in fluxo.estados_com_etiqueta(fluxo.RECOLHIDA)
    _anexar(fiscal, retencao)
    retencao.refresh_from_db()
    assert retencao.estado in fluxo.estados_com_etiqueta(fluxo.RECOLHIDA)


# ---------------------------------------------------------------------------
# Simulação de retenções (rodada 6, 2026-12-08): nota cancelada e transmissão da Reinf
# ---------------------------------------------------------------------------
def _retencao_de_processo_cancelado(builder, codigo="1708"):
    codigo, _ = CodigosImposto.objects.get_or_create(
        codigo=codigo, defaults={"aliquota": Decimal("1.50"), "regra_competencia": "pagamento"})
    processo = builder.criar(EstadoProcesso.CANCELADO_ANULADO)
    nota = builder.nota_fiscal(processo, valor=Decimal("1000.00"))
    return RetencaoImposto.objects.create(
        nota_fiscal=nota, beneficiario=builder.credor(), codigo=codigo, valor=Decimal("60.00"),
        data_pagamento=HOJE, rendimento_tributavel=Decimal("1000.00"),
    )


def test_retencao_de_processo_cancelado_nao_vai_para_recolhimento(fiscal, builder, nova_retencao):
    """A NF foi cancelada e o processo também: não houve pagamento, não há imposto a recolher. No mesmo lote,
    a retenção válida segue para o recolhimento."""
    cancelada = _retencao_de_processo_cancelado(builder)
    valida = nova_retencao(Decimal("100.00"))

    resposta = _agrupar(fiscal, cancelada, valida)

    assert _processo_agrupado(cancelada) is None
    assert cancelada.estado == get_workflow(cancelada).definicao.estado_inicial.codigo
    processo = _processo_agrupado(valida)
    assert processo is not None and processo.valor_liquido == Decimal("100.00")
    mensagens = [str(m) for m in resposta.wsgi_request._messages]
    assert any("processo encerrado sem pagamento" in m for m in mensagens)


def test_guarda_recusa_agrupar_retencao_de_processo_cancelado(fiscal, builder, nova_retencao):
    from commons.workflow.excecoes import TransicaoBloqueada

    cancelada = _retencao_de_processo_cancelado(builder)
    outra = nova_retencao()
    agrupar_retencoes_em_recolhimentos([outra], fiscal.user)
    outra.refresh_from_db()
    RetencaoImposto.objects.filter(pk=cancelada.pk).update(processo_pagamento=outra.processo_pagamento)
    cancelada.refresh_from_db()
    with pytest.raises(TransicaoBloqueada, match="não há imposto a recolher"):
        cancelada.transicionar("agrupar", fiscal.user)


# ---------------------------------------------------------------------------------------------------
# Bordas apontadas pelo teste de mutação (docs/qualidade/avaliacao_estrutura_testes.md §5.1)
# ---------------------------------------------------------------------------------------------------
def _retencao_solta(pk, codigo_id, competencia, valor="10.00", base=None):
    from types import SimpleNamespace

    codigo = SimpleNamespace(pk=codigo_id, codigo=str(codigo_id)) if codigo_id else None
    return SimpleNamespace(pk=pk, codigo_id=codigo_id, codigo=codigo, competencia=competencia,
                           valor=Decimal(valor), rendimento_tributavel=base)


def test_separar_blocos_recusa_sem_codigo_ou_sem_competencia_isoladamente():
    from datetime import date

    from apps.retencoes.services.impostos import separar_em_blocos_de_recolhimento

    ok = _retencao_solta(1, 1708, date(2026, 11, 1), base=Decimal("1000.00"))
    sem_codigo = _retencao_solta(2, None, date(2026, 11, 1))
    sem_competencia = _retencao_solta(3, 1708, None)
    mesma_chave = _retencao_solta(4, 1708, date(2026, 11, 1), valor="5.00")
    blocos, recusadas = separar_em_blocos_de_recolhimento([ok, sem_codigo, sem_competencia, mesma_chave])
    assert {r.pk for r in recusadas} == {2, 3}
    assert len(blocos) == 1
    assert blocos[0].qtd == 2 and blocos[0].total_valor == Decimal("15.00")
    assert blocos[0].total_base == Decimal("1000.00")  # base ausente conta como zero


@pytest.mark.parametrize("dias, avisa", [(-1, True), (0, False), (1, False)])
def test_aviso_de_prazo_vencido_so_depois_do_dia_do_vencimento(dias, avisa):
    from datetime import timedelta
    from types import SimpleNamespace

    from apps.retencoes.services.impostos import _avisos_do_novo_recolhimento

    bloco = SimpleNamespace(rotulo="1708 – 11/2026", codigo=SimpleNamespace(credor_recolhimento_id=1))
    processo = SimpleNamespace(pk=9, data_vencimento=timezone.localdate() + timedelta(days=dias))
    avisos = _avisos_do_novo_recolhimento(bloco, processo)
    assert any("prazo legal venceu" in a for a in avisos) is avisa


def test_agrupamento_relata_retencao_sem_competencia(fiscal, nova_retencao):
    valida, sem_competencia = nova_retencao(), nova_retencao()
    RetencaoImposto.objects.filter(pk=sem_competencia.pk).update(competencia=None)
    sem_competencia.refresh_from_db()
    resultado = agrupar_retencoes_em_recolhimentos([valida, sem_competencia], fiscal.user)
    assert any("1 retenção(ões) sem código de imposto ou competência" in r for r in resultado.recusas)
    assert _processo_agrupado(valida) is not None and _processo_agrupado(sem_competencia) is None


def test_guia_entra_depois_dos_documentos_existentes(fiscal, retencao_agrupada):
    retencao = retencao_agrupada()
    recolhimento = _recolhimento(retencao)
    baixa_do_recolhimento(recolhimento, fiscal.user, comprovante=False)
    recolhimento.refresh_from_db()
    ordens = list(recolhimento.processo_recolhimento.documentos.order_by("ordem").values_list("ordem", flat=True))
    assert len(ordens) == len(set(ordens)) >= 2
    assert recolhimento.guia.ordem == max(ordens)


def test_completude_na_baixa_dispensa_o_comprovante(fiscal, retencao_agrupada):
    from apps.retencoes.services.impostos import (
        verificar_completude_documentos_impostos,
    )

    retencao = retencao_agrupada()
    recolhimento = _recolhimento(retencao)
    baixa_do_recolhimento(recolhimento, fiscal.user, comprovante=False)
    processo = recolhimento.processo_recolhimento
    assert verificar_completude_documentos_impostos(processo, exigir_comprovante=False) == []
    assert verificar_completude_documentos_impostos(processo) == ["comprovante"]


class TestCompetenciaEmCurso:
    """Agrupar no mês da própria competência fecha o recolhimento cedo: avisa e pede "Estou ciente"."""

    def test_sem_ciencia_volta_para_a_revisao_sem_agrupar(self, fiscal, nova_retencao):
        retencao = nova_retencao()
        resposta = _agrupar(fiscal, retencao, ciente=False)
        assert resposta.status_code == 302
        assert resposta.url.startswith(reverse("retencoes:revisar_agrupamento_detail"))
        retencao.refresh_from_db()
        assert retencao.processo_pagamento_id is None

    def test_revisao_mostra_o_aviso_e_a_confirmacao(self, fiscal, nova_retencao):
        retencao = nova_retencao()
        html = fiscal.get(reverse("retencoes:revisar_agrupamento_detail"), {"ids": str(retencao.pk)}).content.decode()
        assert "competência ainda está em curso" in html
        assert 'name="confirmar_avisos"' in html

    def test_com_ciencia_agrupa_e_registra_o_aviso(self, fiscal, nova_retencao):
        from commons.workflow.models import AvisoReconhecido

        retencao = nova_retencao()
        _agrupar(fiscal, retencao, ciente=True)
        retencao.refresh_from_db()
        assert retencao.processo_pagamento_id
        aviso = AvisoReconhecido.do_objeto(retencao.processo_pagamento).get()
        assert aviso.codigo == "retencao_competencia_em_curso"
        assert aviso.usuario == fiscal.user

    def test_competencia_encerrada_agrupa_sem_aviso(self, fiscal, nova_retencao):
        retencao = nova_retencao()
        mes_passado = (HOJE.replace(day=1) - timezone.timedelta(days=1)).replace(day=1)
        RetencaoImposto.objects.filter(pk=retencao.pk).update(competencia=mes_passado)
        html = fiscal.get(reverse("retencoes:revisar_agrupamento_detail"), {"ids": str(retencao.pk)}).content.decode()
        assert 'name="confirmar_avisos"' not in html
        _agrupar(fiscal, retencao, ciente=False)
        retencao.refresh_from_db()
        assert retencao.processo_pagamento_id
