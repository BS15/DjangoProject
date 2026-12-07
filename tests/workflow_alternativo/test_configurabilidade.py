"""Configurabilidade do processo de pagamento contra workflows diferentes do CRECI-SC.

Seis cenários em ``definicoes/`` (ver ``docs/qualidade/configurabilidade_workflow_processo.md``):

* ``simplificado``: 3 etapas, sem empenho/liquidação, papéis só por grupo, formulário tipado;
* ``renomeado``: topologia do CRECI-SC com todos os códigos trocados (detector de hardcode);
* ``condicional_correcao``: desvios por ``quando`` e devolução para correção de qualquer estado;
* ``analise_paralela``: pareceres como auto-transições (o motor só tem um estado por registro);
* ``versao2``: v1 e v2 coexistindo (v2 sem conselho fiscal);
* ``dupla_alcada_overlay``: overlay da instalação com parecer jurídico e segunda assinatura.

Os testes sem marcador descrevem o que já funciona. Os marcados com ``xfail(strict=True)``
reproduzem uma quebra do relatório (código ``CFG-xx``): quando a quebra for corrigida o teste
passa a XPASS e a suíte falha, lembrando de remover o marcador.
"""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso, Processo
from apps.pagamentos.services.cancelamentos import _set_processo_cancelado
from commons.shared.processo_guards import is_processo_selado
from commons.workflow.api import get_workflow
from commons.workflow.excecoes import TransicaoBloqueada, WorkflowNaoEncontrado
from commons.workflow.models import TransicaoRegistro

from .cenarios import CENARIOS, montar

pytestmark = pytest.mark.django_db


def quebra(codigo, motivo, **kwargs):
    return pytest.mark.xfail(strict=True, reason=f"{codigo}: {motivo}", **kwargs)


# --------------------------------------------------------------------------- carga e validação
@pytest.mark.parametrize("cenario", CENARIOS)
def test_cenario_passa_na_validacao_do_motor(cenario):
    """Todos os cenários sobem: o system check (workflow.E001) não acusa nada."""
    repo, falhas = montar(cenario)
    assert not falhas
    assert "processo_pagamento" in repo.definicoes


def test_versao2_coexiste_com_v1_e_v2_e_a_vigente():
    repo, _ = montar("versao2")
    assert set(repo.definicoes["processo_pagamento"]) == {"1", "2"}
    assert repo.vigentes["processo_pagamento"] == "2"


# --------------------------------------------------------------------------- motor
def test_simplificado_papeis_por_grupo_justificativa_e_formulario(usar_cenario, novo_processo, usuario_em_grupos):
    usar_cenario("simplificado")
    p = novo_processo("rascunho")
    solicitante = usuario_em_grupos()
    gestor = usuario_em_grupos("GESTOR(A) FINANCEIRO")
    tesouraria = usuario_em_grupos("TESOURARIA")

    assert [t.codigo for t in get_workflow(p).transicoes_disponiveis(p, solicitante)] == ["submeter"]
    p.transicionar("submeter", solicitante)
    with pytest.raises(TransicaoBloqueada, match="papel 'gestor_financeiro'"):
        p.transicionar("aprovar", tesouraria)
    p.transicionar("aprovar", gestor)
    with pytest.raises(TransicaoBloqueada, match="justificativa"):
        p.transicionar("devolver_para_correcao", gestor)
    with pytest.raises(TransicaoBloqueada) as exc:
        p.transicionar("pagar", tesouraria, dados={"data_pagamento": "07/12/2026", "banco": "ITAU"})
    assert len(exc.value.erros) == 2  # data em formato errado + opção fora da lista
    p.transicionar("pagar", tesouraria, dados={"data_pagamento": "2026-12-07", "banco": "BB"})
    assert p.estado == "pago"
    ultimo = TransicaoRegistro.do_objeto(p).last()
    assert ultimo.dados == {"data_pagamento": "2026-12-07", "banco": "BB"}


def test_condicional_quando_filtra_transicoes(usar_cenario, novo_processo, superusuario):
    usar_cenario("condicional_correcao")
    extra = novo_processo("triagem", extraorcamentario=True)
    disponiveis = {t.codigo for t in get_workflow(extra).transicoes_disponiveis(extra, superusuario)}
    assert "encaminhar_extraorcamentario" in disponiveis
    assert "encaminhar_orcamentario" not in disponiveis


@quebra("CFG-09", "não há 'senão'/negação em 'quando': valor alto oferece o desvio e o caminho comum juntos")
def test_condicional_desvio_por_valor_e_exclusivo(usar_cenario, novo_processo, superusuario):
    usar_cenario("condicional_correcao")
    alto = novo_processo("triagem", valor="90000")
    disponiveis = {t.codigo for t in get_workflow(alto).transicoes_disponiveis(alto, superusuario)}
    assert "encaminhar_controle_interno" in disponiveis
    assert "encaminhar_orcamentario" not in disponiveis


@quebra("CFG-08", "'de: \"*\"' não é validado contra estados finais: o processo sai de PAGO")
@pytest.mark.parametrize("estado_final", ["pago", "indeferido"])
def test_curinga_nao_reabre_estado_final(usar_cenario, novo_processo, usuario_em_grupos, estado_final):
    usar_cenario("condicional_correcao")
    p = novo_processo(estado_final)
    with pytest.raises(TransicaoBloqueada):
        p.transicionar("solicitar_correcao", usuario_em_grupos("CONTROLE INTERNO"), justificativa="x")


def test_paralela_auto_transicao_registra_parecer(usar_cenario, novo_processo, superusuario):
    usar_cenario("analise_paralela")
    p = novo_processo("em_analise")
    p.transicionar("parecer_juridico", superusuario, dados={"parecer": "ok", "favoravel": "on"})
    assert p.estado == "em_analise"
    assert TransicaoRegistro.do_objeto(p).last().dados == {"parecer": "ok", "favoravel": True}


@quebra("CFG-10", "não há guarda sobre a trilha: conclui a análise sem nenhum parecer")
def test_paralela_conclusao_exige_os_dois_pareceres(usar_cenario, novo_processo, superusuario):
    usar_cenario("analise_paralela")
    p = novo_processo("em_analise")
    with pytest.raises(TransicaoBloqueada):
        p.transicionar("concluir_analise", superusuario)


def test_versao2_processo_antigo_segue_a_v1(usar_cenario, novo_processo, superusuario):
    usar_cenario(None)
    antigo = novo_processo("contabilizado_conselho")
    usar_cenario("versao2")
    antigo = Processo.objects.get(pk=antigo.pk)
    assert antigo.workflow_versao == "1"
    antigo.transicionar("aprovar_conselho", superusuario)
    assert antigo.estado == "aprovado_pendente_arquivamento"
    assert novo_processo("a_empenhar").workflow_versao == "2"


def test_overlay_cadeia_nova_pelo_motor(usar_cenario, novo_processo, superusuario, usuario_em_grupos, cliente):
    usar_cenario("dupla_alcada_overlay")
    p = novo_processo("a_pagar_pendente_autorizacao")
    c = cliente(superusuario)
    c.post(reverse("pagamentos:enviar_para_autorizacao_action"), {"processos_selecionados": [p.pk]})
    p.refresh_from_db()
    assert p.estado == "em_parecer_juridico"  # a tela usa o código da transição, que o overlay manteve
    p.transicionar("emitir_parecer", usuario_em_grupos("ASSESSORIA JURÍDICA"), dados={"parecer": "ok"})
    c.post(reverse("pagamentos:autorizar_pagamento_action"), {"processos_selecionados": [p.pk]})
    p.refresh_from_db()
    assert p.estado == "aguardando_segunda_assinatura"
    p.transicionar("assinar_presidente", usuario_em_grupos("PRESIDENTE"))
    assert p.estado == "a_pagar_autorizado"


@quebra("CFG-03", "o overlay troca a versão '1' por '1+processo_pagamento.1' e órfã os processos existentes",
        raises=WorkflowNaoEncontrado)
def test_overlay_preserva_processos_existentes(usar_cenario, novo_processo, superusuario, cliente):
    usar_cenario(None)
    novo_processo("a_pagar_pendente_autorizacao")
    usar_cenario("dupla_alcada_overlay")
    assert cliente(superusuario).get(reverse("pagamentos:contas_a_pagar_list")).status_code == 200


# --------------------------------------------------------------------------- código que fixa nomes
@quebra("CFG-04", "is_processo_selado usa ESTADOS_PROCESSO_PAGOS_E_POSTERIORES, não Estado.selado do YAML")
def test_selado_vem_da_definicao(usar_cenario, novo_processo):
    usar_cenario("simplificado")
    p = novo_processo("pago")
    assert p.estado_def.selado
    assert is_processo_selado(p)


@quebra("CFG-02", "a tela chama transicionar('autorizar'); com o código renomeado vira KeyError/500", raises=KeyError)
def test_renomeado_acao_de_tela_nao_quebra(usar_cenario, novo_processo, superusuario, cliente):
    usar_cenario("renomeado")
    p = novo_processo("st04_autorizacao")
    r = cliente(superusuario).post(reverse("pagamentos:autorizar_pagamento_action"), {"processos_selecionados": [p.pk]})
    assert r.status_code == 302
    p.refresh_from_db()
    assert p.estado == "st05_autorizado"


@quebra("CFG-02", "cancelamento chama a transição 'cancelar' pelo nome", raises=TransicaoBloqueada)
def test_renomeado_cancelamento(usar_cenario, novo_processo, superusuario):
    usar_cenario("renomeado")
    p = novo_processo("st03_preparo")
    _set_processo_cancelado(p, superusuario, "teste")


@quebra("CFG-05", "o Hub decide o botão 'avançar para pagamento' por EstadoProcesso.AGUARDANDO_LIQUIDACAO")
def test_renomeado_hub_oferece_avancar(usar_cenario, novo_processo, superusuario, cliente):
    usar_cenario("renomeado")
    p = novo_processo("st02_liquidacao")
    html = cliente(superusuario).get(reverse("pagamentos:process_detail", kwargs={"pk": p.pk})).content.decode()
    assert reverse("pagamentos:avancar_para_pagamento_action", kwargs={"pk": p.pk}) in html


@quebra("CFG-05", "cadastro sem empenho nasce em EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO fixo",
        raises=TransicaoBloqueada)
def test_simplificado_cadastro_sem_empenho(usar_cenario, novo_processo):
    usar_cenario("simplificado")
    modelo = novo_processo("rascunho")
    Processo.objects.create(
        estado=EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, credor=modelo.credor, valor_bruto=Decimal(1),
        valor_liquido=Decimal(1), forma_pagamento=modelo.forma_pagamento, tipo_pagamento=modelo.tipo_pagamento,
    )


@quebra("CFG-06", "telas exigem permissões Django fixas; papel declarado só por grupo recebe 403")
def test_papel_por_grupo_abre_o_processo(usar_cenario, novo_processo, usuario_em_grupos, cliente):
    usar_cenario("simplificado")
    p = novo_processo("aguardando_aprovacao")
    gestor = usuario_em_grupos("GESTOR(A) FINANCEIRO")
    assert cliente(gestor).get(reverse("pagamentos:process_detail", kwargs={"pk": p.pk})).status_code == 200


@quebra("CFG-07", "não existe tela genérica de painel: o painel novo aponta para uma tela que filtra outro painel")
def test_overlay_painel_novo_lista_seus_processos(usar_cenario, novo_processo, superusuario, cliente):
    usar_cenario("dupla_alcada_overlay")
    p = novo_processo("aguardando_segunda_assinatura")
    html = cliente(superusuario).get(reverse("pagamentos:painel_autorizacao")).content.decode()
    assert f"/processo/{p.pk}/" in html


# --------------------------------------------------------------------------- telas (test client, superusuário)
TELAS_LISTA = [
    "home_detail", "processo_create", "a_empenhar_list", "liquidacoes_list", "contas_a_pagar_list",
    "painel_autorizacao", "lancamento_bancario_list", "painel_comprovantes", "conferencia_list",
    "contabilizacao_list", "conselho_list", "reunioes_list", "arquivamento_list", "pendencias_list",
    "contingencias_list", "auditoria_list",
]
TELAS_PROCESSO = [
    "process_detail", "processo_edit_detail", "processo_capa_detail", "processo_documentos_detail",
    "processo_fiscais_detail", "conferencia_processo_detail", "contabilizacao_processo_detail",
    "conselho_processo_detail", "arquivar_processo_detail", "cancelar_processo_spoke_detail",
]
# Telas de painel que chamam filtro_painel(PROCESSO_PAGAMENTO, "<código fixo>"): LookupError → 500.
_PAINEIS_FIXOS = {"a_empenhar_list", "contas_a_pagar_list", "painel_autorizacao", "painel_comprovantes",
                  "conferencia_list", "contabilizacao_list", "conselho_list", "arquivamento_list"}
QUEBRAS_LISTA = {
    "simplificado": _PAINEIS_FIXOS,
    "renomeado": _PAINEIS_FIXOS,
    "analise_paralela": _PAINEIS_FIXOS,
    "condicional_correcao": _PAINEIS_FIXOS - {"painel_autorizacao"},
    "versao2": {"conselho_list"},
    "dupla_alcada_overlay": set(),
}


def _casos_lista():
    for cenario in CENARIOS:
        for tela in TELAS_LISTA:
            marcas = []
            if tela in QUEBRAS_LISTA[cenario]:
                marcas = [quebra("CFG-01", f"tela procura o painel de código fixo; {cenario} não o tem",
                                 raises=LookupError)]
            yield pytest.param(cenario, tela, marks=marcas, id=f"{cenario}-{tela}")


@pytest.mark.parametrize("cenario,tela", list(_casos_lista()))
def test_tela_de_lista_renderiza(usar_cenario, novo_processo, superusuario, cliente, cenario, tela):
    defn = usar_cenario(cenario).obter("processo_pagamento")
    for estado in defn.estados:
        novo_processo(estado)
    r = cliente(superusuario).get(reverse(f"pagamentos:{tela}"))
    assert r.status_code in (200, 302)


@pytest.mark.parametrize("cenario", CENARIOS)
def test_telas_do_processo_renderizam_em_todo_estado(usar_cenario, novo_processo, superusuario, cliente, cenario):
    """Hub e spokes toleram qualquer estado: só redirecionam (bloqueio) ou mostram 200."""
    defn = usar_cenario(cenario).obter("processo_pagamento")
    c = cliente(superusuario)
    for estado in defn.estados:
        p = novo_processo(estado)
        for tela in TELAS_PROCESSO:
            r = c.get(reverse(f"pagamentos:{tela}", kwargs={"pk": p.pk}))
            assert r.status_code in (200, 302), (estado, tela, r.status_code)


@pytest.mark.parametrize("cenario", ["simplificado", "condicional_correcao", "dupla_alcada_overlay"])
def test_menu_lateral_mostra_os_paineis_do_yaml(usar_cenario, superusuario, cliente, cenario):
    defn = usar_cenario(cenario).obter("processo_pagamento")
    html = cliente(superusuario).get(reverse("pagamentos:home_detail")).content.decode()
    for painel in defn.paineis.values():
        if painel.menu:
            assert painel.titulo in html
