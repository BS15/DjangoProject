"""Execução de transições: autorização, guardas, formulário, efeitos, lote, versionamento."""

from decimal import Decimal

import pytest

from commons.workflow import carregador
from commons.workflow.api import get_workflow
from commons.workflow.definicao import construir
from commons.workflow.excecoes import TransicaoBloqueada, WorkflowNaoEncontrado
from commons.workflow.models import TransicaoRegistro

from .conftest import EFEITOS_EXECUTADOS, definicao_bruta
from .modelos import ItemTeste, PedidoTeste

pytestmark = pytest.mark.django_db


def _bloqueio(fn, *args, **kwargs) -> list[str]:
    with pytest.raises(TransicaoBloqueada) as exc:
        fn(*args, **kwargs)
    return exc.value.erros


def _em_conferencia(novo_pedido, usuarios, **campos):
    pedido = novo_pedido(descricao="Compra", valor=Decimal(100), **campos)
    return get_workflow(pedido).executar(pedido, "enviar", usuarios["solicitante"])


def _conferido(novo_pedido, usuarios, **campos):
    pedido = _em_conferencia(novo_pedido, usuarios, **campos)
    ItemTeste.objects.create(pedido=pedido, nome="A", conferido=True)
    return get_workflow(pedido).executar(pedido, "conferir", usuarios["conferente"])


def test_iniciar_grava_estado_inicial_versao_e_registro(novo_pedido):
    pedido = novo_pedido(descricao="x")
    pedido.refresh_from_db()
    assert (pedido.estado, pedido.workflow_versao) == ("rascunho", "1")
    reg = TransicaoRegistro.do_objeto(pedido).get()
    assert (reg.transicao, reg.estado_origem, reg.estado_destino) == ("__inicio__", "", "rascunho")
    assert pedido.estado_def.rotulo == "Rascunho"


def test_iniciar_duas_vezes_e_recusado(novo_pedido):
    pedido = novo_pedido()
    assert "já iniciado" in _bloqueio(get_workflow(pedido).iniciar, pedido)[0]


def test_transicao_valida_muda_estado_e_registra(novo_pedido, usuarios):
    pedido = novo_pedido(descricao="Compra")
    wf = get_workflow(pedido)
    wf.executar(pedido, "enviar", usuarios["solicitante"])
    pedido.refresh_from_db()
    assert pedido.estado == "em_conferencia"
    reg = TransicaoRegistro.do_objeto(pedido).last()
    assert (reg.transicao, reg.estado_origem, reg.estado_destino, reg.papel, reg.usuario) == (
        "enviar", "rascunho", "em_conferencia", "solicitante", usuarios["solicitante"])


def test_origem_errada_e_recusada_mesmo_com_papel(novo_pedido, usuarios):
    pedido = novo_pedido(descricao="Compra")
    erros = _bloqueio(get_workflow(pedido).executar, pedido, "conferir", usuarios["admin"])
    assert 'está em "Rascunho"' in erros[0]
    pedido.refresh_from_db()
    assert pedido.estado == "rascunho"


@pytest.mark.parametrize("persona, permitido", [
    ("solicitante", True), ("admin", True), ("conferente", False), ("ninguem", False),
])
def test_papel_por_grupo_e_superusuario(novo_pedido, usuarios, persona, permitido):
    pedido = novo_pedido(descricao="Compra")
    wf = get_workflow(pedido)
    if permitido:
        wf.executar(pedido, "enviar", usuarios[persona])
        assert pedido.estado == "em_conferencia"
    else:
        assert "sem o papel 'solicitante'" in _bloqueio(wf.executar, pedido, "enviar", usuarios[persona])[0]


def test_papel_por_permissao(novo_pedido, usuarios):
    pedido = _conferido(novo_pedido, usuarios)
    get_workflow(pedido).executar(pedido, "aprovar", usuarios["aprovador_por_perm"], dados={"parecer": "ok"})
    assert pedido.estado == "aprovado"


def test_usuario_anonimo_nao_tem_papel(novo_pedido):
    from django.contrib.auth.models import AnonymousUser
    pedido = novo_pedido(descricao="x")
    assert "sem o papel" in _bloqueio(get_workflow(pedido).executar, pedido, "enviar", AnonymousUser())[0]


def test_guardas_configuradas_bloqueiam_com_mensagens(novo_pedido, usuarios):
    pedido = _em_conferencia(novo_pedido, usuarios)
    wf = get_workflow(pedido)
    assert "ao menos 1 item(ns) em 'itens'" in _bloqueio(wf.executar, pedido, "conferir", usuarios["conferente"])[0]
    ItemTeste.objects.create(pedido=pedido, nome="NF-1", conferido=True)
    ItemTeste.objects.create(pedido=pedido, nome="NF-2", conferido=False)
    assert wf.verificar(pedido, "conferir") == ["Itens de 'itens' sem 'conferido': NF-2."]
    ItemTeste.objects.filter(nome="NF-2").update(conferido=True)
    wf.executar(pedido, "conferir", usuarios["conferente"])
    assert pedido.estado == "conferido"


def test_guarda_obrigatoria_aplicada_sempre(novo_pedido, usuarios):
    pedido = _conferido(novo_pedido, usuarios)
    PedidoTeste.objects.filter(pk=pedido.pk).update(valor=0)
    erros = _bloqueio(get_workflow(pedido).executar, pedido, "aprovar", usuarios["aprovador"], dados={"parecer": "ok"})
    assert erros == ["[obrigatória] valor deve ser positivo para aprovar."]


def test_exceto_se_dispensa_guarda(usuarios, db):
    dados = definicao_bruta()
    dados["transicoes"]["enviar"]["guardas"] = [
        {"campo_preenchido": {"campo": "descricao"}, "exceto_se": [{"campo_igual": {"campo": "urgente", "valor": True}}]}
    ]
    r = carregador.Repositorio()
    r.adicionar(construir(dados))
    carregador.definir_repositorio(r)
    try:
        wf = get_workflow(PedidoTeste)
        normal = wf.iniciar(PedidoTeste())
        urgente = wf.iniciar(PedidoTeste(urgente=True))
        assert wf.verificar(normal, "enviar") == ["Preencha 'descricao'."]
        assert wf.verificar(urgente, "enviar") == []
    finally:
        carregador.definir_repositorio(None)


def test_condicao_quando_oculta_e_bloqueia(novo_pedido, usuarios):
    normal = _em_conferencia(novo_pedido, usuarios)
    urgente = _em_conferencia(novo_pedido, usuarios, urgente=True)
    wf = get_workflow(normal)
    assert "aprovar_urgente" not in [t.codigo for t in wf.transicoes_disponiveis(normal, usuarios["aprovador"])]
    assert "aprovar_urgente" in [t.codigo for t in wf.transicoes_disponiveis(urgente, usuarios["aprovador"])]
    assert "não se aplica" in _bloqueio(wf.executar, normal, "aprovar_urgente", usuarios["aprovador"])[0]
    wf.executar(urgente, "aprovar_urgente", usuarios["aprovador"])
    assert urgente.estado == "conferido"


def test_transicoes_disponiveis_filtra_por_papel(novo_pedido, usuarios):
    pedido = _em_conferencia(novo_pedido, usuarios)
    wf = get_workflow(pedido)
    assert {t.codigo for t in wf.transicoes_disponiveis(pedido, usuarios["conferente"])} == {"conferir", "devolver"}
    assert {t.codigo for t in wf.transicoes_disponiveis(pedido, usuarios["solicitante"])} == {"cancelar"}
    assert wf.transicoes_disponiveis(pedido, usuarios["ninguem"]) == []


def test_justificativa_exigida_e_gravada(novo_pedido, usuarios):
    pedido = _em_conferencia(novo_pedido, usuarios)
    wf = get_workflow(pedido)
    assert _bloqueio(wf.executar, pedido, "devolver", usuarios["conferente"], justificativa="  ") == ["Informe a justificativa."]
    wf.executar(pedido, "devolver", usuarios["conferente"], justificativa="Falta NF")
    assert TransicaoRegistro.do_objeto(pedido).last().justificativa == "Falta NF"
    assert pedido.estado == "rascunho"


@pytest.mark.parametrize("dados, trecho", [
    ({}, "Preencha o campo 'parecer'"),
    ({"parecer": "ok", "valor_aprovado": "abc"}, "deve ser um valor numérico"),
    ({"parecer": "ok", "modalidade": "expressa"}, "opção inválida 'expressa'"),
    ({"parecer": "ok", "extra": "1"}, "Campos não declarados no formulário: extra"),
])
def test_formulario_validado(novo_pedido, usuarios, dados, trecho):
    pedido = _conferido(novo_pedido, usuarios)
    erros = _bloqueio(get_workflow(pedido).executar, pedido, "aprovar", usuarios["aprovador"], dados=dados)
    assert any(trecho in e for e in erros), erros


def test_formulario_grava_dados_limpos(novo_pedido, usuarios):
    pedido = _conferido(novo_pedido, usuarios)
    get_workflow(pedido).executar(pedido, "aprovar", usuarios["aprovador"],
                                  dados={"parecer": "Regular", "valor_aprovado": "1500.50", "modalidade": "urgente"})
    assert TransicaoRegistro.do_objeto(pedido).last().dados == {
        "parecer": "Regular", "valor_aprovado": "1500.50", "modalidade": "urgente"}


def test_efeito_recebe_contexto(novo_pedido, usuarios):
    pedido = _conferido(novo_pedido, usuarios)
    assert EFEITOS_EXECUTADOS == [(pedido.pk, "conferir", "em_conferencia", "conferido", "conferido")]


def test_falha_em_efeito_desfaz_estado_e_registro(usuarios, db):
    dados = definicao_bruta()
    dados["transicoes"]["enviar"]["efeitos"] = [{"falhar_teste": {}}]
    r = carregador.Repositorio()
    r.adicionar(construir(dados))
    carregador.definir_repositorio(r)
    try:
        wf = get_workflow(PedidoTeste)
        pedido = wf.iniciar(PedidoTeste(descricao="x"))
        antes = TransicaoRegistro.do_objeto(pedido).count()
        with pytest.raises(RuntimeError):
            wf.executar(pedido, "enviar", usuarios["solicitante"])
        pedido.refresh_from_db()
        assert pedido.estado == "rascunho"
        assert TransicaoRegistro.do_objeto(pedido).count() == antes
    finally:
        carregador.definir_repositorio(None)


def test_lote_parcial_relata_recusas(novo_pedido, usuarios):
    ok1, sem_descricao, ok2 = novo_pedido(descricao="a"), novo_pedido(), novo_pedido(descricao="b")
    resultado = get_workflow(PedidoTeste).executar_lote([ok1, sem_descricao, ok2], "enviar", usuarios["solicitante"])
    assert [p.pk for p in resultado.executados] == [ok1.pk, ok2.pk]
    assert resultado.recusados == {sem_descricao.pk: ["Preencha 'descricao'."]}


def test_lote_recusado_quando_transicao_nao_permite(novo_pedido, usuarios):
    pedido = _em_conferencia(novo_pedido, usuarios)
    resultado = get_workflow(pedido).executar_lote([pedido], "devolver", usuarios["conferente"])
    assert resultado.executados == [] and "não pode ser executada em lote" in resultado.recusados[pedido.pk][0]


def test_transicao_inexistente(novo_pedido, usuarios):
    pedido = novo_pedido()
    assert "não está configurada" in _bloqueio(get_workflow(pedido).executar, pedido, "voar", usuarios["admin"])[0]


def test_objeto_resolvido_pela_versao_gravada(novo_pedido, usuarios, repo):
    antigo = novo_pedido(descricao="antigo")
    v2 = definicao_bruta(versao=2)
    v2["transicoes"]["enviar"]["guardas"] = [{"valor_positivo": {"campo": "valor"}}]
    repo.adicionar(construir(v2), vigente=True)

    novo = get_workflow(PedidoTeste).iniciar(PedidoTeste(descricao="novo"))
    assert (antigo.workflow_versao, novo.workflow_versao) == ("1", "2")
    assert get_workflow(antigo).verificar(antigo, "enviar") == []  # regra da v1
    assert get_workflow(novo).verificar(novo, "enviar") == ["'valor' precisa ser maior que zero."]  # regra da v2


def test_versao_desconhecida_falha_explicitamente(novo_pedido):
    pedido = novo_pedido()
    PedidoTeste.objects.filter(pk=pedido.pk)  # sem update de versão (bloqueado); simula objeto legado:
    pedido.workflow_versao = "7"
    with pytest.raises(WorkflowNaoEncontrado):
        get_workflow(pedido)


def _com_entrada(estado="em_conferencia", **extra):
    dados = definicao_bruta()
    dados["estados"][estado].update(entrada=True, **extra)
    r = carregador.Repositorio()
    r.adicionar(construir(dados))
    carregador.definir_repositorio(r)


def test_iniciar_em_estado_de_entrada(usuarios, db):
    _com_entrada()
    try:
        wf = get_workflow(PedidoTeste)
        pedido = wf.iniciar(PedidoTeste(descricao="x"), usuarios["solicitante"], estado="em_conferencia")
        pedido.refresh_from_db()
        assert pedido.estado == "em_conferencia"
        reg = TransicaoRegistro.do_objeto(pedido).get()
        assert (reg.transicao, reg.estado_destino, reg.usuario) == ("__inicio__", "em_conferencia", usuarios["solicitante"])
        assert "não é estado de entrada" in _bloqueio(wf.iniciar, PedidoTeste(), estado="conferido")[0]
    finally:
        carregador.definir_repositorio(None)


def test_estado_final_nao_pode_ser_entrada():
    from commons.workflow.excecoes import DefinicaoInvalida

    dados = definicao_bruta()
    dados["estados"]["cancelado"]["entrada"] = True
    with pytest.raises(DefinicaoInvalida) as exc:
        construir(dados)
    assert any("não pode ser de entrada" in e for e in exc.value.erros)


# ---------------------------------------------------------------------------
# Transições automáticas (executadas pelo sistema, em efeito de outro fluxo)
# ---------------------------------------------------------------------------
def _com_transicao_automatica():
    dados = definicao_bruta()
    dados["transicoes"]["arquivar_auto"] = {"de": "rascunho", "para": "em_conferencia", "automatica": True}
    r = carregador.Repositorio()
    r.adicionar(construir(dados))
    carregador.definir_repositorio(r)


def test_transicao_automatica_dispensa_papel_e_registra_quem_disparou(usuarios, db):
    _com_transicao_automatica()
    try:
        wf = get_workflow(PedidoTeste)
        pedido = wf.iniciar(PedidoTeste(descricao="x"))
        wf.executar(pedido, "arquivar_auto", usuarios["solicitante"], automatica=True)
        pedido.refresh_from_db()
        assert pedido.estado == "em_conferencia"
        reg = TransicaoRegistro.do_objeto(pedido).last()
        assert (reg.transicao, reg.papel, reg.usuario) == ("arquivar_auto", "__automatica__", usuarios["solicitante"])
    finally:
        carregador.definir_repositorio(None)


def test_transicao_automatica_nao_e_acionada_por_usuario(usuarios, db):
    _com_transicao_automatica()
    try:
        wf = get_workflow(PedidoTeste)
        pedido = wf.iniciar(PedidoTeste(descricao="x"))
        erros = _bloqueio(wf.executar, pedido, "arquivar_auto", usuarios["admin"])
        assert "só o sistema a executa" in erros[0]
        assert "arquivar_auto" not in [t.codigo for t in wf.transicoes_disponiveis(pedido, usuarios["admin"])]
    finally:
        carregador.definir_repositorio(None)


def test_transicao_comum_nao_roda_como_automatica(novo_pedido, usuarios):
    pedido = novo_pedido(descricao="x")
    erros = _bloqueio(get_workflow(pedido).executar, pedido, "enviar", usuarios["solicitante"], automatica=True)
    assert "não é automática" in erros[0]


def test_transicao_automatica_nao_aceita_justificativa_nem_lote():
    dados = definicao_bruta()
    dados["transicoes"]["auto"] = {"de": "rascunho", "para": "em_conferencia", "automatica": True, "em_lote": True}
    with pytest.raises(Exception, match="transição automática não tem"):
        construir(dados)


def test_modelo_pode_ser_lista_de_modelos():
    dados = definicao_bruta(modelo=["app.A", "app.B"])
    assert construir(dados).modelo == "app.A, app.B"


# --------------------------------------------------------------------------------------------------
# Bordas apontadas pelo teste de mutação (docs/qualidade/avaliacao_estrutura_testes.md §5.1)
# --------------------------------------------------------------------------------------------------
def test_papel_nao_declarado_nao_e_concedido(novo_pedido, usuarios):
    pedido = novo_pedido(descricao="x")
    wf = get_workflow(pedido)
    assert wf.usuario_tem_papel(usuarios["solicitante"], "papel_inexistente") is False
    assert wf.usuario_tem_papel(usuarios["admin"], "papel_inexistente") is True  # superusuário tem todos
    assert wf.usuario_tem_papel(None, "solicitante") is False


def test_acao_renomeada_fora_da_origem_explica_o_estado(usuarios, db):
    """Com ``acao:`` diferente do código, chamar a ação fora da origem cai no fallback por ação."""
    transicoes = definicao_bruta()["transicoes"]
    transicoes["enviar"]["acao"] = "submeter"
    repo = carregador.Repositorio()
    repo.adicionar(construir(definicao_bruta(transicoes=transicoes)))
    carregador.definir_repositorio(repo)
    try:
        pedido = PedidoTeste(descricao="Compra", valor=Decimal(100))
        get_workflow(PedidoTeste).iniciar(pedido)
        wf = get_workflow(pedido)
        wf.executar(pedido, "submeter", usuarios["solicitante"])
        assert pedido.estado == "em_conferencia"
        erros = _bloqueio(wf.executar, pedido, "submeter", usuarios["solicitante"])
        assert 'está em "Em Conferência"' in erros[0]
        assert "não está configurada" not in erros[0]
    finally:
        carregador.definir_repositorio(None)


@pytest.mark.parametrize("bruto, esperado", [
    ("on", True), ("true", True), ("1", True), (1, True), (True, True),
    ("0", False), ("false", False), ("nao", False),
])
def test_formulario_booleano_normaliza_valores(usuarios, db, bruto, esperado):
    transicoes = definicao_bruta()["transicoes"]
    transicoes["arquivar"]["formulario"] = [{"campo": "com_ressalva", "tipo": "booleano"}]
    repo = carregador.Repositorio()
    repo.adicionar(construir(definicao_bruta(transicoes=transicoes)))
    carregador.definir_repositorio(repo)
    try:
        wf = get_workflow(PedidoTeste)
        limpos, erros = wf._validar_formulario(wf.definicao.transicoes["arquivar"].formulario, {"com_ressalva": bruto})
        assert erros == [] and limpos == {"com_ressalva": esperado}
    finally:
        carregador.definir_repositorio(None)


def test_iniciar_registra_autoria_para_o_historico(repo, usuarios):
    pedido = PedidoTeste(descricao="x")
    get_workflow(PedidoTeste).iniciar(pedido, usuarios["solicitante"])
    assert pedido._history_user == usuarios["solicitante"]
    assert TransicaoRegistro.do_objeto(pedido).get().usuario == usuarios["solicitante"]
    sem_autor = PedidoTeste(descricao="y")
    get_workflow(PedidoTeste).iniciar(sem_autor)
    assert not hasattr(sem_autor, "_history_user")
