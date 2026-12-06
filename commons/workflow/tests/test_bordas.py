"""Casos de borda: parsing tolerante, repositório da instalação, tipos de formulário, API."""

import io

import pytest
import yaml
from django.core.management import call_command

from commons.workflow import carregador
from commons.workflow.api import get_workflow
from commons.workflow.carregador import carregar, repositorio
from commons.workflow.definicao import aplicar_overlay, construir, ler_yaml
from commons.workflow.excecoes import DefinicaoInvalida, TransicaoBloqueada
from commons.workflow.models import TransicaoRegistro
from commons.workflow.registro import registrar_marcos

from .conftest import definicao_bruta
from .modelos import ItemTeste, PedidoTeste


def _erros(dados):
    with pytest.raises(DefinicaoInvalida) as exc:
        construir(dados)
    return exc.value.erros


def test_guarda_sem_parametros_pode_ser_string():
    dados = definicao_bruta()
    dados["transicoes"]["enviar"]["guardas"] = ["campo_preenchido"]
    assert any("parâmetro obrigatório 'campo'" in e for e in _erros(dados))


@pytest.mark.parametrize("guardas, trecho", [
    ([42], "item inválido 42"),
    ([{"campo_preenchido": "descricao"}], "devem ser um mapeamento"),
])
def test_itens_malformados(guardas, trecho):
    dados = definicao_bruta()
    dados["transicoes"]["enviar"]["guardas"] = guardas
    assert any(trecho in e for e in _erros(dados))


@pytest.mark.parametrize("formulario, trecho", [
    (["parecer"], "campo inválido"),
    ([{"tipo": "texto"}], "campo sem 'campo'"),
])
def test_formulario_malformado(formulario, trecho):
    dados = definicao_bruta()
    dados["transicoes"]["aprovar"]["formulario"] = formulario
    assert any(trecho in e for e in _erros(dados))


def test_cabecalho_obrigatorio_e_origem_obrigatoria():
    dados = definicao_bruta(workflow="", versao="")
    dados["transicoes"]["enviar"].pop("de")
    erros = _erros(dados)
    assert "campo 'workflow' ausente" in erros and "campo 'versao' ausente" in erros
    assert any("'de' ausente" in e for e in erros)


def test_fila_true_e_anexo_no_formulario():
    dados = definicao_bruta()
    dados["estados"]["em_conferencia"]["fila"] = True
    dados["transicoes"]["aprovar"]["formulario"].append({"anexo": "PARECER JURÍDICO", "obrigatorio": True})
    d = construir(dados)
    assert d.estados["em_conferencia"].fila == {}
    anexo = d.transicoes["aprovar"].formulario[-1]
    assert (anexo.tipo, anexo.tipo_documento, anexo.obrigatorio) == ("anexo", "PARECER JURÍDICO", True)


def test_overlay_adicionar_e_remover_transicao_inexistente():
    with pytest.raises(DefinicaoInvalida) as exc:
        aplicar_overlay(definicao_bruta(), {"adicionar_transicoes": {"enviar": {}}, "remover_transicoes": ["xpto"]})
    assert any("'enviar' já existe" in e for e in exc.value.erros)
    assert any("transição 'xpto' não existe" in e for e in exc.value.erros)


def test_marco_inicial_e_marco_sem_estado_nao_quebram_precedencia():
    registrar_marcos("pedido_inicial", precedencia={"conferido": ["origem"], "nunca_usado": ["conferido"]})
    dados = definicao_bruta(workflow="pedido_inicial")
    dados["estados"]["rascunho"]["marco"] = "origem"
    assert construir(dados).nome == "pedido_inicial"


def test_yaml_que_nao_e_mapeamento(tmp_path):
    arq = tmp_path / "lista.yaml"
    arq.write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(DefinicaoInvalida, match="mapeamento YAML"):
        ler_yaml(arq)


def test_carregar_ignora_override_na_base_e_reporta_arquivos_ruins(tmp_path):
    base = tmp_path / "wf"
    base.mkdir()
    (base / "x.override.yaml").write_text("base: a@1\n", encoding="utf-8")
    (base / "lista.yaml").write_text("- a\n", encoding="utf-8")
    (base / "sem_nome.yaml").write_text(yaml.safe_dump({"versao": 1}), encoding="utf-8")
    repo, falhas = carregar([base], None)
    assert repo.definicoes == {} and len(falhas) == 2


def test_repositorio_da_instalacao_carrega_uma_vez_e_levanta_falhas(settings, tmp_path):
    base = tmp_path / "wf"
    base.mkdir()
    (base / "ok.yaml").write_text(yaml.safe_dump(definicao_bruta(), allow_unicode=True), encoding="utf-8")
    settings.WORKFLOW_DEFINICOES_DIRS = [base]
    carregador.definir_repositorio(None)
    try:
        r = repositorio()
        assert repositorio() is r and r.vigentes == {"pedido_teste": "1"}
        (base / "ruim.yaml").write_text(yaml.safe_dump(definicao_bruta(workflow="ruim", estados={})), encoding="utf-8")
        carregador.definir_repositorio(None)
        with pytest.raises(DefinicaoInvalida):
            repositorio()
    finally:
        carregador.definir_repositorio(None)


@pytest.mark.django_db
def test_formulario_data_booleano_anexo(usuarios):
    dados = definicao_bruta()
    dados["transicoes"]["enviar"]["formulario"] = [
        {"campo": "prazo", "tipo": "data"}, {"campo": "conforme", "tipo": "booleano"},
        {"anexo": "PARECER", "campo": "documento_id"}, {"campo": "nota", "tipo": "texto"},
    ]
    r = carregador.Repositorio()
    r.adicionar(construir(dados))
    carregador.definir_repositorio(r)
    try:
        wf = get_workflow(PedidoTeste)
        pedido = wf.iniciar(PedidoTeste(descricao="x"))
        with pytest.raises(TransicaoBloqueada, match="deve ser uma data"):
            wf.executar(pedido, "enviar", usuarios["solicitante"], dados={"prazo": "31/12/2026"})
        wf.executar(pedido, "enviar", usuarios["solicitante"],
                    dados={"prazo": "2026-12-31", "conforme": "on", "documento_id": 7, "nota": 5})
        assert TransicaoRegistro.do_objeto(pedido).last().dados == {
            "prazo": "2026-12-31", "conforme": True, "documento_id": "7", "nota": "5"}
    finally:
        carregador.definir_repositorio(None)


@pytest.mark.django_db
def test_estado_desconhecido_e_api(novo_pedido, usuarios):
    pedido = novo_pedido(descricao="x")
    PedidoTeste.objects.filter(pk=pedido.pk)  # estado inválido só em memória:
    pedido.estado = "fantasma"
    with pytest.raises(TransicaoBloqueada, match="'fantasma' não existe"):
        get_workflow(pedido).estado(pedido)
    with pytest.raises(TypeError, match="não declara WORKFLOW"):
        get_workflow(ItemTeste)
    assert get_workflow(PedidoTeste).definicao.versao == "1"
    assert get_workflow("pedido_teste", "1").nome == "pedido_teste"
    reg = TransicaoRegistro.do_objeto(PedidoTeste.objects.get(pk=pedido.pk)).first()
    assert str(reg).startswith("pedido_teste:__inicio__")


def test_comando_diagrama(repo, settings):
    saida = io.StringIO()
    call_command("workflow_diagrama", "pedido_teste", stdout=saida)
    assert "rascunho --> em_conferencia : Enviar [solicitante]" in saida.getvalue()
