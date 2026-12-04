"""Fluxo de Retenções de Impostos — docs/fluxos/retencoes.md.

Fluxo feliz: preparar revisão (§3.1) → página de revisão (§3.2) → agrupar em processo IMPOSTOS (§4)
→ anexar guia/comprovante/relatório mensal (§5) → turnpike de comprovantes satisfeito (§6).
Exceções: seleção vazia, retenções já agrupadas, competência sem retenções, mês inválido,
arquivos ausentes, turnpike bloqueando processo IMPOSTOS incompleto.
"""

from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.pagamentos.domain_models import Processo, ProcessoStatus
from apps.pagamentos.validators import verificar_turnpike
from apps.retencoes.models import CodigosImposto, RetencaoImposto
from tests.conftest import pdf_bytes, status_de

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
        processo = builder.criar(ProcessoStatus.A_PAGAR_PENDENTE_AUTORIZACAO)
        nota = builder.nota_fiscal(processo, valor=Decimal("1000.00"))
        retencao = RetencaoImposto.objects.create(
            nota_fiscal=nota, beneficiario=builder.credor(), codigo=codigo, valor=valor,
            data_pagamento=HOJE, rendimento_tributavel=Decimal("1000.00"),
            processo_pagamento=processo_pagamento,
        )
        return retencao
    return criar


@pytest.fixture
def retencao_agrupada(nova_retencao, builder):
    """Semeia o resultado do §4 diretamente, para testar §5/§6 isolados do agrupamento via HTTP."""
    def criar():
        processo = builder.criar(ProcessoStatus.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="IMPOSTOS")
        return nova_retencao(processo_pagamento=processo)
    return criar


def _agrupar(persona, *retencoes):
    return persona.post(reverse("retencoes:agrupar_retencoes_action"), {"retencao_ids": [r.pk for r in retencoes]})


def _anexar(persona, retencoes, mes=None, ano=None, guia=True, comprovante=True):
    dados = {
        "retencao_ids": [r.pk for r in retencoes],
        "mes_referencia": str(HOJE.month if mes is None else mes),
        "ano_referencia": str(HOJE.year if ano is None else ano),
    }
    if guia:
        dados["guia_arquivo"] = SimpleUploadedFile("darf.pdf", pdf_bytes(), content_type="application/pdf")
    if comprovante:
        dados["comprovante_arquivo"] = SimpleUploadedFile("comp.pdf", pdf_bytes(), content_type="application/pdf")
    return persona.post(reverse("retencoes:anexar_documentos_retencoes_action"), dados)


def _processo_agrupado(retencao):
    retencao.refresh_from_db()
    return retencao.processo_pagamento


@pytest.mark.fluxo_feliz
class TestFluxoFelizRetencoes:
    def test_painel_abre(self, fiscal):
        assert fiscal.get(reverse("retencoes:impostos_list")).status_code == 200

    @pytest.mark.parametrize("visao", ["individual", "nf", "processo"])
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
        assert status_de(processo) == ProcessoStatus.A_PAGAR_PENDENTE_AUTORIZACAO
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

    def test_anexar_documentos_mensais(self, fiscal, retencao_agrupada):
        r1 = retencao_agrupada()
        processo = _processo_agrupado(r1)
        resposta = _anexar(fiscal, [r1])
        assert resposta.status_code == 302
        assert set(processo.documentos.filter(ordem__in=[97, 98, 99]).values_list("ordem", flat=True)) == {97, 98, 99}

    @pytest.mark.known_bug("BUG-015")
    def test_processo_impostos_documentado_passa_no_turnpike_de_comprovantes(self, fiscal, retencao_agrupada):
        """retencoes.md §5 + §6: após a anexação mensal o processo deve poder avançar para PAGO - EM CONFERÊNCIA."""
        r1 = retencao_agrupada()
        _anexar(fiscal, [r1])
        processo = Processo.objects.get(pk=_processo_agrupado(r1).pk)
        erros = verificar_turnpike(processo, ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE, ProcessoStatus.PAGO_EM_CONFERENCIA)
        assert not [e for e in erros if "DocumentoPagamentoImposto" in e], erros


@pytest.mark.excecao
class TestExcecoesRetencoes:
    @pytest.mark.parametrize("rota", ["preparar_revisao_agrupamento_action", "agrupar_retencoes_action",
                                      "anexar_documentos_retencoes_action"])
    def test_selecao_vazia_volta_ao_painel(self, fiscal, rota):
        resposta = fiscal.post(reverse(f"retencoes:{rota}"), {})
        assert resposta.status_code == 302
        assert resposta.url == reverse("retencoes:impostos_list")

    def test_revisao_sem_elegiveis_volta_ao_painel(self, fiscal, nova_retencao, builder):
        ja_agrupada = nova_retencao(processo_pagamento=builder.criar(ProcessoStatus.A_PAGAR_PENDENTE_AUTORIZACAO))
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

    @pytest.mark.parametrize("ajuste", [{"guia": False}, {"comprovante": False}, {"mes": 13}, {"mes": "x"}])
    def test_anexacao_com_entrada_invalida_e_recusada(self, fiscal, retencao_agrupada, ajuste):
        r1 = retencao_agrupada()
        processo = _processo_agrupado(r1)
        resposta = _anexar(fiscal, [r1], **ajuste)
        assert resposta.status_code == 302
        assert not processo.documentos.filter(ordem__in=[97, 98, 99]).exists()

    def test_anexacao_exige_retencao_agrupada(self, fiscal, nova_retencao):
        r1 = nova_retencao()
        resposta = _anexar(fiscal, [r1])
        assert resposta.status_code == 302
        assert resposta.url == reverse("retencoes:impostos_list")

    def test_anexacao_em_outra_competencia_e_recusada(self, fiscal, retencao_agrupada):
        r1 = retencao_agrupada()
        processo = _processo_agrupado(r1)
        _anexar(fiscal, [r1], ano=HOJE.year - 5)
        assert not processo.documentos.filter(ordem__in=[97, 98, 99]).exists()

    def test_turnpike_bloqueia_processo_impostos_sem_documentacao(self, fiscal, retencao_agrupada):
        r1 = retencao_agrupada()
        processo = _processo_agrupado(r1)
        erros = verificar_turnpike(processo, ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE, ProcessoStatus.PAGO_EM_CONFERENCIA)
        assert any("DocumentoPagamentoImposto" in e for e in erros)

    def test_operador_de_contas_a_pagar_nao_agrupa_retencoes(self, personas, nova_retencao):
        """Segregação: agrupar retenções é do operador de retenções, não do contas a pagar."""
        r1 = nova_retencao()
        assert _agrupar(personas["operador"], r1).status_code == 403
        assert _processo_agrupado(r1) is None


# ---------------------------------------------------------------------------
# Defeitos do diagnóstico de 2026-12 (docs/qualidade/plano_correcao_retencoes.md)
# ---------------------------------------------------------------------------
@pytest.mark.known_bug("BUG-050")
def test_agrupamento_separa_por_codigo_de_imposto(fiscal, nova_retencao):
    """Regra: um processo de recolhimento por (código de imposto, competência)."""
    inss, irrf = nova_retencao(codigo="1162"), nova_retencao(codigo="1708")
    _agrupar(fiscal, inss, irrf)
    p_inss, p_irrf = _processo_agrupado(inss), _processo_agrupado(irrf)
    assert p_inss is not None and p_irrf is not None
    assert p_inss != p_irrf


@pytest.mark.known_bug("BUG-044")
def test_retencao_agrupada_muda_de_status(fiscal, nova_retencao):
    r1 = nova_retencao()
    _agrupar(fiscal, r1)
    r1.refresh_from_db()
    assert r1.processo_pagamento is not None
    assert r1.status is not None and r1.status.status_choice.upper() == "AGRUPADA"


@pytest.mark.known_bug("BUG-045")
def test_painel_marca_retencao_documentada(fiscal, retencao_agrupada):
    r1 = retencao_agrupada()
    _anexar(fiscal, [r1])
    resposta = fiscal.get(reverse("retencoes:impostos_list"), {"visao": "individual"})
    assert resposta.status_code == 200
    linha = next(r for r in resposta.context["retencoes"] if r.pk == r1.pk)
    assert linha.documentacao_completa


def _templates_que_referenciam(nome_url):
    from tests.integridade.rotas import referencias_de_url
    return {arq for arq in referencias_de_url().get(nome_url, set()) if arq.endswith(".html")}


@pytest.mark.known_bug("BUG-043")
def test_anexacao_tem_formulario_na_interface():
    assert _templates_que_referenciam("retencoes:anexar_documentos_retencoes_action")


@pytest.mark.known_bug("BUG-049")
def test_painel_reinf_esta_no_menu():
    assert "commons/templates/partials/sidebar.html" in _templates_que_referenciam("retencoes:reinf_list")
