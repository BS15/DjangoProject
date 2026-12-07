"""Overlays por instalação, papéis da instalação e carregamento a partir de arquivos."""

import pytest
import yaml

from commons.workflow.carregador import carregar
from commons.workflow.definicao import aplicar_overlay, aplicar_papeis, construir
from commons.workflow.excecoes import DefinicaoInvalida, WorkflowNaoEncontrado

from .conftest import definicao_bruta

OVERLAY_JURIDICO = {
    "base": "pedido_teste@1",
    "versao": 2,
    "adicionar_estados": {"em_analise_juridica": {"rotulo": "Em Análise Jurídica", "fila": {"titulo": "Pareceres"}}},
    "adicionar_transicoes": {
        "emitir_parecer": {"de": "em_analise_juridica", "para": "conferido", "papel": "assessor",
                           "formulario": [{"campo": "parecer", "tipo": "texto_longo", "obrigatorio": True}]},
    },
    "alterar_transicoes": {"conferir": {"para": "em_analise_juridica"}},
    "adicionar_guardas": {"enviar": [{"valor_positivo": {"campo": "valor"}}]},
    "papeis": {"assessor": {"grupos": ["JURIDICO"]}, "aprovador": {"cargo_assinatura": "Tesoureiro"}},
}


def test_overlay_insere_etapa_altera_papel_e_adiciona_guarda():
    d = construir(aplicar_overlay(definicao_bruta(), OVERLAY_JURIDICO, origem="deploy/x/pedido.override.yaml"))
    assert d.versao == "1+pedido.2"
    assert d.transicoes["conferir"].destino == "em_analise_juridica"
    assert [g.nome for g in d.transicoes["enviar"].guardas] == ["campo_preenchido", "valor_positivo"]
    assert d.papeis["aprovador"].cargo_assinatura == "Tesoureiro"
    assert d.papeis["aprovador"].grupos == ("APROVADORES",)  # mapeamento original preservado
    assert "em_analise_juridica" in [e.codigo for e in d.caminho_principal()]


def test_overlay_remove_etapa():
    overlay = {"remover_transicoes": ["aprovar_urgente"]}
    d = construir(aplicar_overlay(definicao_bruta(), overlay))
    assert "aprovar_urgente" not in d.transicoes


@pytest.mark.parametrize("overlay, trecho", [
    ({"remover_estados": ["rascunho"]}, "estado inicial e não pode ser removido"),
    ({"remover_estados": ["xpto"]}, "estado 'xpto' não existe"),
    ({"alterar_transicoes": {"xpto": {"para": "aprovado"}}}, "transição 'xpto' não existe"),
    ({"adicionar_estados": {"rascunho": {}}}, "'rascunho' já existe"),
    ({"adicionar_guardas": {"xpto": [{"valor_positivo": {"campo": "valor"}}]}}, "transição 'xpto' não existe"),
])
def test_overlay_invalido(overlay, trecho):
    with pytest.raises(DefinicaoInvalida) as exc:
        aplicar_overlay(definicao_bruta(), overlay)
    assert any(trecho in e for e in exc.value.erros)


def test_overlay_que_quebra_marco_e_recusado_na_construcao():
    overlay = {"remover_transicoes": ["conferir", "aprovar_urgente"],
               "remover_estados": ["conferido"],
               "alterar_transicoes": {"aprovar": {"de": "em_conferencia"},
                                      "cancelar": {"de": ["rascunho", "em_conferencia"]}}}
    with pytest.raises(DefinicaoInvalida) as exc:
        construir(aplicar_overlay(definicao_bruta(), overlay))
    assert any("marcos obrigatórios ausentes: conferido" in e for e in exc.value.erros)


def test_papeis_da_instalacao_substituem_mapeamento_sem_criar_papel_novo():
    dados = aplicar_papeis(definicao_bruta(), {"aprovador": {"grupos": ["DIRETORIA"]}, "inexistente": {"grupos": ["X"]}})
    d = construir(dados)
    assert d.papeis["aprovador"].grupos == ("DIRETORIA",)
    assert "inexistente" not in d.papeis


def _gravar(caminho, dados):
    caminho.write_text(yaml.safe_dump(dados, allow_unicode=True), encoding="utf-8")


def test_carregar_de_arquivos_com_versoes_overlay_e_papeis(tmp_path):
    base, inst = tmp_path / "workflows", tmp_path / "deploy"
    base.mkdir()
    inst.mkdir()
    _gravar(base / "pedido_v1.yaml", definicao_bruta())
    _gravar(base / "pedido_v2.yaml", definicao_bruta(versao=2))
    _gravar(inst / "pedido.override.yaml", {**OVERLAY_JURIDICO, "base": "pedido_teste@2", "versao": 1})
    _gravar(inst / "papeis.yaml", {"solicitante": {"grupos": ["TODOS"]}})

    repo, falhas = carregar([base], inst)
    assert falhas == []
    # "2" fica como apelido da base com o overlay: registros gravados antes do overlay continuam.
    assert set(repo.definicoes["pedido_teste"]) == {"1", "2", "2+pedido.1"}
    assert repo.vigentes["pedido_teste"] == "2+pedido.1"
    assert repo.obter("pedido_teste", "2") is repo.obter("pedido_teste")
    assert repo.obter("pedido_teste", "2+pedido.0") is repo.obter("pedido_teste")  # overlay anterior
    assert repo.obter("pedido_teste").transicoes["conferir"].destino == "em_analise_juridica"
    v1 = repo.obter("pedido_teste", "1")
    assert v1.transicoes["conferir"].destino == "conferido"  # versão antiga intacta
    assert v1.papeis["solicitante"].grupos == ("TODOS",)  # papéis da instalação valem para todas
    with pytest.raises(WorkflowNaoEncontrado):
        repo.obter("pedido_teste", "9")


def test_carregar_reporta_falhas_sem_levantar(tmp_path):
    base, inst = tmp_path / "workflows", tmp_path / "deploy"
    base.mkdir()
    inst.mkdir()
    _gravar(base / "ruim.yaml", definicao_bruta(workflow="ruim", estados={}))
    _gravar(inst / "orfao.override.yaml", {"base": "nao_existe@1"})
    _gravar(inst / "sem_base.override.yaml", {"versao": 1})
    repo, falhas = carregar([base], inst)
    textos = " | ".join(str(f) for f in falhas)
    assert "nenhum estado declarado" in textos
    assert "nao_existe@1" in textos
    assert "'<workflow>@<versao>'" in textos
    assert repo.definicoes == {}
