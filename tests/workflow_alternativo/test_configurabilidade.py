"""Configurabilidade do processo de pagamento contra workflows diferentes do CRECI-SC.

Seis cenários em ``definicoes/`` (ver ``docs/qualidade/configurabilidade_workflow_processo.md``):

* ``simplificado``: 3 etapas, sem empenho/liquidação, papéis só por grupo, formulário tipado,
  painéis sem tela própria (tela genérica);
* ``renomeado``: topologia do CRECI-SC com todos os códigos trocados, ligada às telas por ``url``
  (painel) e ``acao`` (transição);
* ``condicional_correcao``: desvios exclusivos por ``quando`` e devolução para correção (``"*"``);
* ``analise_paralela``: pareceres como auto-transições e conclusão com ``transicao_registrada``;
* ``versao2``: v1 e v2 coexistindo (v2 sem conselho fiscal);
* ``dupla_alcada_overlay``: overlay da instalação com parecer jurídico e segunda assinatura.

Cada teste cita a quebra do relatório que ele mantém corrigida (``CFG-xx``).
"""

from decimal import Decimal

import pytest
from django.core import checks
from django.urls import reverse

from apps.pagamentos import fluxo
from apps.pagamentos.domain_models import Processo
from apps.pagamentos.services.cancelamentos import _set_processo_cancelado
from commons.shared.processo_guards import is_processo_selado
from commons.workflow import carregador
from commons.workflow.api import get_workflow
from commons.workflow.checks import verificar_definicoes
from commons.workflow.excecoes import TransicaoBloqueada
from commons.workflow.models import TransicaoRegistro

from .cenarios import CENARIOS, montar

pytestmark = pytest.mark.django_db


# --------------------------------------------------------------------------- carga e validação
@pytest.mark.parametrize("cenario", CENARIOS)
def test_cenario_passa_na_validacao_do_motor(cenario):
    repo, falhas = montar(cenario)
    assert not falhas
    assert "processo_pagamento" in repo.definicoes


def test_versao2_coexiste_com_v1_e_v2_e_a_vigente():
    repo, _ = montar("versao2")
    assert {"1", "2"} <= set(repo.definicoes["processo_pagamento"])
    assert repo.vigentes["processo_pagamento"] == "2"


@pytest.mark.parametrize("cenario,avisos", [
    ("renomeado", set()),
    ("dupla_alcada_overlay", set()),
    ("simplificado", {"workflow.W001", "workflow.W002"}),
])
def test_check_avisa_acoes_e_telas_que_a_definicao_nao_tem(monkeypatch, cenario, avisos):
    """CFG-01/02: o que o código usa e a definição não tem vira aviso no check, não erro 500."""
    repo, _ = montar(cenario)
    monkeypatch.setattr(carregador, "carregar", lambda: (repo, []))
    ids = {m.id for m in verificar_definicoes() if m.level == checks.WARNING}
    assert {i for i in ids if i.startswith("workflow.W")} == avisos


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
    assert len(exc.value.erros) == 2
    p.transicionar("pagar", tesouraria, dados={"data_pagamento": "2026-12-07", "banco": "BB"})
    assert p.estado == "pago"
    assert TransicaoRegistro.do_objeto(p).last().dados == {"data_pagamento": "2026-12-07", "banco": "BB"}


def test_condicional_quando_filtra_transicoes(usar_cenario, novo_processo, superusuario):
    usar_cenario("condicional_correcao")
    extra = novo_processo("triagem", extraorcamentario=True)
    disponiveis = {t.codigo for t in get_workflow(extra).transicoes_disponiveis(extra, superusuario)}
    assert "encaminhar_extraorcamentario" in disponiveis
    assert "encaminhar_orcamentario" not in disponiveis


def test_condicional_desvio_por_valor_e_exclusivo(usar_cenario, novo_processo, superusuario):
    """CFG-09: campo_menor_ou_igual complementa campo_maior_que."""
    usar_cenario("condicional_correcao")
    alto = novo_processo("triagem", valor="90000")
    disponiveis = {t.codigo for t in get_workflow(alto).transicoes_disponiveis(alto, superusuario)}
    assert "encaminhar_controle_interno" in disponiveis
    assert "encaminhar_orcamentario" not in disponiveis
    baixo = novo_processo("triagem", valor="100")
    disponiveis = {t.codigo for t in get_workflow(baixo).transicoes_disponiveis(baixo, superusuario)}
    assert "encaminhar_orcamentario" in disponiveis
    assert "encaminhar_controle_interno" not in disponiveis


@pytest.mark.parametrize("estado_final", ["pago", "indeferido"])
def test_curinga_nao_reabre_estado_final(usar_cenario, novo_processo, usuario_em_grupos, estado_final):
    """CFG-08: ``de: "*"`` vale só para estados não finais."""
    usar_cenario("condicional_correcao")
    p = novo_processo(estado_final)
    with pytest.raises(TransicaoBloqueada):
        p.transicionar("solicitar_correcao", usuario_em_grupos("CONTROLE INTERNO"), justificativa="x")


def test_curinga_vale_nos_estados_nao_finais(usar_cenario, novo_processo, usuario_em_grupos):
    usar_cenario("condicional_correcao")
    p = novo_processo("autorizado")
    p.transicionar("solicitar_correcao", usuario_em_grupos("CONTROLE INTERNO"), justificativa="x")
    assert p.estado == "em_correcao"


def test_paralela_auto_transicao_registra_parecer(usar_cenario, novo_processo, superusuario):
    usar_cenario("analise_paralela")
    p = novo_processo("em_analise")
    p.transicionar("parecer_juridico", superusuario, dados={"parecer": "ok", "favoravel": "on"})
    assert p.estado == "em_analise"
    assert TransicaoRegistro.do_objeto(p).last().dados == {"parecer": "ok", "favoravel": True}


def test_paralela_conclusao_exige_os_dois_pareceres(usar_cenario, novo_processo, superusuario):
    """CFG-10: guarda ``transicao_registrada`` consulta a trilha desde a entrada no estado."""
    usar_cenario("analise_paralela")
    p = novo_processo("em_analise")
    with pytest.raises(TransicaoBloqueada, match="pareceres"):
        p.transicionar("concluir_analise", superusuario)
    p.transicionar("parecer_juridico", superusuario, dados={"parecer": "ok"})
    with pytest.raises(TransicaoBloqueada):
        p.transicionar("concluir_analise", superusuario)
    p.transicionar("parecer_contabil", superusuario, dados={"parecer": "ok"})
    p.transicionar("concluir_analise", superusuario)
    assert p.estado == "analisado"


def test_versao2_processo_antigo_segue_a_v1(usar_cenario, novo_processo, superusuario):
    usar_cenario(None)
    antigo = novo_processo("contabilizado_conselho")
    usar_cenario("versao2")
    antigo = Processo.objects.get(pk=antigo.pk)
    assert antigo.workflow_versao == "1"
    antigo.transicionar("aprovar_conselho", superusuario)
    assert antigo.estado == "aprovado_pendente_arquivamento"
    assert novo_processo("a_empenhar").workflow_versao == "2"


def test_versao2_tela_do_conselho_mostra_v1_e_v2(usar_cenario, novo_processo, superusuario, cliente):
    """CFG-11: a tela junta os estados que cada versão liga a ela (v1: conselho; v2: auditoria)."""
    usar_cenario(None)
    antigo = novo_processo("contabilizado_conselho")
    usar_cenario("versao2")
    novo = novo_processo("em_auditoria_externa")
    html = cliente(superusuario).get(reverse("pagamentos:conselho_list")).content.decode()
    assert f"#{antigo.pk}<" in html
    assert f"#{novo.pk}<" in html


def test_overlay_cadeia_nova_pelo_motor(usar_cenario, novo_processo, superusuario, usuario_em_grupos, cliente):
    usar_cenario("dupla_alcada_overlay")
    p = novo_processo("a_pagar_pendente_autorizacao")
    c = cliente(superusuario)
    c.post(reverse("pagamentos:enviar_para_autorizacao_action"), {"processos_selecionados": [p.pk]})
    p.refresh_from_db()
    assert p.estado == "em_parecer_juridico"
    p.transicionar("emitir_parecer", usuario_em_grupos("ASSESSORIA JURÍDICA"), dados={"parecer": "ok"})
    c.post(reverse("pagamentos:autorizar_pagamento_action"), {"processos_selecionados": [p.pk]})
    p.refresh_from_db()
    assert p.estado == "aguardando_segunda_assinatura"
    p.transicionar("assinar_presidente", usuario_em_grupos("PRESIDENTE"))
    assert p.estado == "a_pagar_autorizado"


def test_overlay_preserva_processos_existentes(usar_cenario, novo_processo, superusuario, cliente):
    """CFG-03: a versão base vira apelido da base com overlay; processos antigos continuam."""
    usar_cenario(None)
    antigo = novo_processo("a_pagar_pendente_autorizacao")
    usar_cenario("dupla_alcada_overlay")
    antigo = Processo.objects.get(pk=antigo.pk)
    assert antigo.workflow_versao == "1"
    c = cliente(superusuario)
    assert c.get(reverse("pagamentos:contas_a_pagar_list")).status_code == 200
    assert c.get(reverse("pagamentos:process_detail", kwargs={"pk": antigo.pk})).status_code == 200
    antigo.transicionar("enviar_para_autorizacao", superusuario)
    assert antigo.estado == "em_parecer_juridico"  # já segue o overlay


# --------------------------------------------------------------------------- código sem nomes fixos
def test_selado_vem_da_definicao(usar_cenario, novo_processo):
    """CFG-04."""
    usar_cenario("simplificado")
    assert is_processo_selado(novo_processo("pago"))
    assert not is_processo_selado(novo_processo("aprovado_para_pagamento"))


def test_renomeado_acao_de_tela_funciona_pela_acao(usar_cenario, novo_processo, superusuario, cliente):
    """CFG-02: ``acao: autorizar`` liga a transição renomeada à tela de autorização."""
    usar_cenario("renomeado")
    p = novo_processo("st04_autorizacao")
    r = cliente(superusuario).post(reverse("pagamentos:autorizar_pagamento_action"), {"processos_selecionados": [p.pk]})
    assert r.status_code == 302
    p.refresh_from_db()
    assert p.estado == "st05_autorizado"


def test_renomeado_cancelamento(usar_cenario, novo_processo, superusuario):
    usar_cenario("renomeado")
    p = novo_processo("st03_preparo")
    _set_processo_cancelado(p, superusuario, "teste")
    p.refresh_from_db()
    assert p.estado == "st99_cancelado"


def test_renomeado_hub_oferece_avancar(usar_cenario, novo_processo, superusuario, cliente):
    """CFG-05."""
    usar_cenario("renomeado")
    p = novo_processo("st02_liquidacao")
    html = cliente(superusuario).get(reverse("pagamentos:process_detail", kwargs={"pk": p.pk})).content.decode()
    assert reverse("pagamentos:avancar_para_pagamento_action", kwargs={"pk": p.pk}) in html


def test_acao_ausente_na_definicao_volta_com_mensagem(usar_cenario, novo_processo, superusuario, cliente):
    """CFG-02: sem a ação, a tela não dá 500: volta com mensagem."""
    usar_cenario("simplificado")
    p = novo_processo("aguardando_aprovacao")
    r = cliente(superusuario).post(
        reverse("pagamentos:autorizar_pagamento_action"), {"processos_selecionados": [p.pk]}, follow=True,
    )
    assert r.status_code == 200
    assert "não está configurada" in r.content.decode()


def test_simplificado_cadastro_sem_empenho_nasce_no_inicial(usar_cenario, novo_processo):
    """CFG-05: sem estado etiquetado ``entrada_pagamento``, o processo nasce no estado inicial."""
    usar_cenario("simplificado")
    modelo = novo_processo("rascunho")
    p = Processo.objects.create(
        estado=fluxo.estado_de_entrada(), credor=modelo.credor, valor_bruto=Decimal(1),
        valor_liquido=Decimal(1), forma_pagamento=modelo.forma_pagamento, tipo_pagamento=modelo.tipo_pagamento,
    )
    assert p.estado == "rascunho"


def test_papel_por_grupo_abre_o_processo_e_o_painel(usar_cenario, novo_processo, usuario_em_grupos, cliente):
    """CFG-06: papel de painel por grupo abre o Hub e a fila do painel; outro painel não."""
    usar_cenario("simplificado")
    p = novo_processo("aguardando_aprovacao")
    c = cliente(usuario_em_grupos("GESTOR(A) FINANCEIRO"), levantar=False)
    assert c.get(reverse("pagamentos:process_detail", kwargs={"pk": p.pk})).status_code == 200
    html = c.get(reverse("pagamentos:painel_fluxo", kwargs={"codigo": "aprovacao"})).content.decode()
    assert f"/processo/{p.pk}/" in html
    assert c.get(reverse("pagamentos:painel_fluxo", kwargs={"codigo": "tesouraria"})).status_code == 403


def test_usuario_sem_papel_nao_ve_processos(usar_cenario, novo_processo, usuario_em_grupos, cliente):
    usar_cenario("simplificado")
    p = novo_processo("aguardando_aprovacao")
    c = cliente(usuario_em_grupos("OUTRO GRUPO"), levantar=False)
    assert c.get(reverse("pagamentos:process_detail", kwargs={"pk": p.pk})).status_code == 403


def test_overlay_painel_novo_lista_seus_processos(usar_cenario, novo_processo, superusuario, cliente):
    """CFG-07: painel sem url abre na tela genérica, com link no menu lateral."""
    usar_cenario("dupla_alcada_overlay")
    p = novo_processo("aguardando_segunda_assinatura")
    c = cliente(superusuario)
    url = reverse("pagamentos:painel_fluxo", kwargs={"codigo": "segunda_assinatura"})
    assert url in c.get(reverse("pagamentos:home_detail")).content.decode()
    assert f"/processo/{p.pk}/" in c.get(url).content.decode()


def test_painel_generico_executa_lote(usar_cenario, novo_processo, usuario_em_grupos, cliente):
    usar_cenario("dupla_alcada_overlay")
    p = novo_processo("aguardando_segunda_assinatura")
    c = cliente(usuario_em_grupos("PRESIDENTE"))
    url = reverse("pagamentos:painel_fluxo", kwargs={"codigo": "segunda_assinatura"})
    assert 'value="assinar_presidente"' in c.get(url).content.decode()
    c.post(reverse("pagamentos:executar_lote_fluxo_action", kwargs={"codigo": "segunda_assinatura"}),
           {"transicao": "assinar_presidente", "processos_selecionados": [p.pk]})
    p.refresh_from_db()
    assert p.estado == "a_pagar_autorizado"


def test_hub_mostra_e_executa_transicao_com_formulario(usar_cenario, novo_processo, usuario_em_grupos, cliente):
    """CFG-07: o Hub lista as transições sem tela própria, com os campos de ``formulario:``."""
    usar_cenario("simplificado")
    p = novo_processo("aprovado_para_pagamento")
    c = cliente(usuario_em_grupos("TESOURARIA"))
    html = c.get(reverse("pagamentos:process_detail", kwargs={"pk": p.pk})).content.decode()
    assert 'data-transicao="pagar"' in html and 'name="banco"' in html
    acao = reverse("pagamentos:executar_transicao_action", kwargs={"pk": p.pk, "transicao": "pagar"})
    c.post(acao, {"data_pagamento": "2026-12-07", "banco": "XYZ"})
    p.refresh_from_db()
    assert p.estado == "aprovado_para_pagamento"  # opção inválida: o motor recusa
    c.post(acao, {"data_pagamento": "2026-12-07", "banco": "BB"})
    p.refresh_from_db()
    assert p.estado == "pago"


def test_hub_exige_justificativa(usar_cenario, novo_processo, usuario_em_grupos, cliente):
    usar_cenario("simplificado")
    p = novo_processo("aguardando_aprovacao")
    c = cliente(usuario_em_grupos("GESTOR(A) FINANCEIRO"))
    acao = reverse("pagamentos:executar_transicao_action", kwargs={"pk": p.pk, "transicao": "rejeitar"})
    c.post(acao, {})
    p.refresh_from_db()
    assert p.estado == "aguardando_aprovacao"
    c.post(acao, {"justificativa": "duplicado"})
    p.refresh_from_db()
    assert p.estado == "rejeitado"


def test_transicao_com_tela_especializada_nao_roda_pela_rota_generica(novo_processo, superusuario, cliente):
    """Ações com tela própria (empenho, conselho...) não são executadas pela rota genérica."""
    p = novo_processo("a_pagar_enviado_autorizacao")
    acao = reverse("pagamentos:executar_transicao_action", kwargs={"pk": p.pk, "transicao": "autorizar"})
    cliente(superusuario).post(acao, {})
    p.refresh_from_db()
    assert p.estado == "a_pagar_enviado_autorizacao"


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


@pytest.mark.parametrize("cenario", CENARIOS)
@pytest.mark.parametrize("tela", TELAS_LISTA)
def test_tela_de_lista_nunca_da_500(usar_cenario, novo_processo, superusuario, cliente, cenario, tela):
    """CFG-01: tela sem painel na definição responde 'não configurada' (404), nunca 500."""
    defn = usar_cenario(cenario).obter("processo_pagamento")
    for estado in defn.estados:
        novo_processo(estado)
    r = cliente(superusuario).get(reverse(f"pagamentos:{tela}"))
    assert r.status_code in (200, 302, 404)
    if r.status_code == 404:
        assert "não configurada" in r.content.decode()


@pytest.mark.parametrize("cenario", ["renomeado", "dupla_alcada_overlay", "versao2"])
def test_telas_especializadas_funcionam_com_nomes_diferentes(usar_cenario, novo_processo, superusuario, cliente, cenario):
    """Cenários que ligam os painéis às telas por ``url``: nenhuma fica 'não configurada'."""
    defn = usar_cenario(cenario).obter("processo_pagamento")
    for estado in defn.estados:
        novo_processo(estado)
    c = cliente(superusuario)
    for painel in defn.paineis.values():
        if painel.url and painel.url != "pagamentos:lancamento_bancario_list":  # exige seleção na sessão
            assert c.get(reverse(painel.url)).status_code == 200, painel.url


@pytest.mark.parametrize("cenario", CENARIOS)
def test_paineis_genericos_renderizam(usar_cenario, novo_processo, superusuario, cliente, cenario):
    defn = usar_cenario(cenario).obter("processo_pagamento")
    for estado in defn.estados:
        novo_processo(estado)
    c = cliente(superusuario)
    for codigo in defn.paineis:
        assert c.get(reverse("pagamentos:painel_fluxo", kwargs={"codigo": codigo})).status_code == 200


@pytest.mark.parametrize("cenario", CENARIOS)
def test_telas_do_processo_renderizam_em_todo_estado(usar_cenario, novo_processo, superusuario, cliente, cenario):
    defn = usar_cenario(cenario).obter("processo_pagamento")
    c = cliente(superusuario)
    for estado in defn.estados:
        p = novo_processo(estado)
        for tela in TELAS_PROCESSO:
            r = c.get(reverse(f"pagamentos:{tela}", kwargs={"pk": p.pk}))
            assert r.status_code in (200, 302, 404), (estado, tela, r.status_code)


@pytest.mark.parametrize("cenario", CENARIOS)
def test_menu_lateral_mostra_todos_os_paineis_do_yaml(usar_cenario, superusuario, cliente, cenario):
    defn = usar_cenario(cenario).obter("processo_pagamento")
    html = cliente(superusuario).get(reverse("pagamentos:home_detail")).content.decode()
    for painel in defn.paineis.values():
        if painel.menu:
            assert painel.titulo in html, painel.codigo
