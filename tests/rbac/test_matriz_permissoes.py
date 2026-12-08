"""Matriz de permissões por perfil canônico — segregação de funções.

Fontes: docs/governanca/matriz_permissoes.md, docs/governanca/catalogo_permissoes_grupos.md,
docs/fluxos/pagamentos.md (permissão citada em cada etapa).

Para cada operação documentada declaramos quais perfis canônicos (grupos do
``setup_headstart``) DEVEM conseguir executá-la. Os demais perfis DEVEM receber
403. "Conseguir" aqui significa apenas passar pelo RBAC (resposta ≠ 403); o
resultado funcional é verificado nas suítes de fluxo.
"""

import pytest
from django.urls import reverse

from tests.conftest import GRUPOS_CANONICOS

pytestmark = [pytest.mark.excecao, pytest.mark.django_db]

TODOS = set(GRUPOS_CANONICOS)
BACKOFFICE = {"operador", "supervisor"}

# (rota, método, kwargs, perfis autorizados, referência na documentação)
MATRIZ = [
    ("pagamentos:processo_create", "get", {}, BACKOFFICE, "pagamentos.md §6 / guia 3.1"),
    ("pagamentos:add_process_action", "post", {}, BACKOFFICE, "pagamentos.md §6 / guia 3.1"),
    ("pagamentos:processo_edit_detail", "get", {"pk": 1}, BACKOFFICE, "pagamentos.md §7 / guia 3.2"),
    # Hub de edição e spokes do pré-pagamento: pagamentos.pode_editar_processos_pagamento
    # (matriz_permissoes.md: "Operador Financeiro Backoffice"). Ids inexistentes além de ``pk``:
    # o autorizado recebe 404/redirect, o não autorizado 403.
    ("pagamentos:processo_capa_detail", "get", {"pk": 1}, BACKOFFICE, "pagamentos.md §7"),
    ("pagamentos:editar_processo_capa_action", "post", {"pk": 1}, BACKOFFICE, "pagamentos.md §7"),
    ("pagamentos:processo_documentos_detail", "get", {"pk": 1}, BACKOFFICE, "pagamentos.md §7"),
    ("pagamentos:editar_processo_documentos_action", "post", {"pk": 1}, BACKOFFICE, "pagamentos.md §7"),
    ("pagamentos:processo_pendencias_detail", "get", {"pk": 1}, BACKOFFICE, "pagamentos.md §7"),
    ("pagamentos:editar_processo_pendencias_action", "post", {"pk": 1}, BACKOFFICE, "pagamentos.md §7"),
    ("pagamentos:api_documentos_pagamento", "get", {}, BACKOFFICE, "pagamentos.md §6"),
    ("pagamentos:api_extrair_codigos_barras_upload", "post", {}, BACKOFFICE, "pagamentos.md §7"),
    ("pagamentos:processo_fiscais_detail", "get", {"pk": 1}, BACKOFFICE, "retencoes.md §1"),
    ("pagamentos:toggle_documento_fiscal_action", "post", {"processo_pk": 999999, "documento_pk": 999999},
     BACKOFFICE, "retencoes.md §1"),
    ("pagamentos:salvar_nota_fiscal_action", "post", {"processo_pk": 999999, "nota_pk": 999999},
     BACKOFFICE, "retencoes.md §1"),
    ("pagamentos:a_empenhar_list", "get", {}, BACKOFFICE, "pagamentos.md §8"),
    ("pagamentos:registrar_empenho_action", "post", {}, BACKOFFICE, "pagamentos.md §8"),
    ("pagamentos:avancar_para_pagamento_action", "post", {"pk": 1}, BACKOFFICE, "pagamentos.md §9"),
    ("pagamentos:contas_a_pagar_list", "get", {}, BACKOFFICE, "pagamentos.md §10"),
    ("pagamentos:enviar_para_autorizacao_action", "post", {}, BACKOFFICE, "pagamentos.md §10"),
    ("pagamentos:painel_autorizacao", "get", {}, {"ordenador"}, "pagamentos.md §11"),
    ("pagamentos:autorizar_pagamento_action", "post", {}, {"ordenador"}, "pagamentos.md §11"),
    ("pagamentos:recusar_autorizacao_action", "post", {"pk": 1}, {"ordenador"}, "pagamentos.md §11"),
    ("pagamentos:lancamento_bancario_list", "get", {}, BACKOFFICE, "pagamentos.md §12"),
    ("pagamentos:marcar_como_lancado_action", "post", {}, BACKOFFICE, "pagamentos.md §12"),
    ("pagamentos:extrair_codigos_barras_lancamento_action", "post", {}, BACKOFFICE, "pagamentos.md §12"),
    ("pagamentos:conferencia_list", "get", {}, BACKOFFICE, "pagamentos.md §14"),
    ("pagamentos:iniciar_conferencia_action", "post", {}, BACKOFFICE, "pagamentos.md §14"),
    ("pagamentos:contabilizacao_list", "get", {}, {"contador"}, "pagamentos.md §15"),
    ("pagamentos:aprovar_contabilizacao_action", "post", {"pk": 1}, {"contador"}, "pagamentos.md §15"),
    ("pagamentos:recusar_contabilizacao_action", "post", {"pk": 1}, {"contador"}, "pagamentos.md §15"),
    ("pagamentos:conselho_list", "get", {}, {"conselheiro"}, "pagamentos.md §16"),
    ("pagamentos:gerenciar_reunioes_action", "post", {}, {"conselheiro"}, "pagamentos.md §16"),
    ("pagamentos:aprovar_conselho_action", "post", {"pk": 1}, {"conselheiro"}, "pagamentos.md §16"),
    ("pagamentos:arquivamento_list", "get", {}, BACKOFFICE, "pagamentos.md §17 + catálogo de grupos"),
    ("pagamentos:arquivar_processo_action", "post", {"pk": 1}, BACKOFFICE, "pagamentos.md §17 + catálogo"),
    ("pagamentos:cancelar_processo_action", "post", {"pk": 1}, BACKOFFICE, "cancelamento.md §1"),
    ("pagamentos:auditoria_list", "get", {}, {"conselheiro"}, "matriz: painel consolidado de auditoria"),
    # Contingência: cada aprovador canônico precisa alcançar a ação de análise da sua etapa.
    ("pagamentos:analisar_contingencia_action", "post", {"pk": 1},
     # operador passa pelo RBAC; a guarda de etapa (mensagem + redirect) é testada em test_pagamentos_excecoes.
     TODOS - {"operador_retencoes"}, "pagamentos.md §5 (tabela de permissões por etapa)"),
    ("pagamentos:contingencias_list", "get", {}, TODOS - {"operador_retencoes"},
     "pagamentos.md §5 (aprovadores acessam o painel onde analisam)"),
    ("cadastros:credores_list", "get", {}, BACKOFFICE, "matriz: domínio credores"),
    # Domínio de retenções: permissões por ação (catalogo_permissoes_grupos.md, seção Fiscal).
    ("retencoes:impostos_list", "get", {}, {"operador_retencoes", "supervisor", "contador", "conselheiro"},
     "retencoes.md §2"),
    ("retencoes:preparar_revisao_agrupamento_action", "post", {}, {"operador_retencoes"}, "retencoes.md §3.1"),
    ("retencoes:revisar_agrupamento_detail", "get", {}, {"operador_retencoes"}, "retencoes.md §3.2"),
    ("retencoes:agrupar_retencoes_action", "post", {}, {"operador_retencoes"}, "retencoes.md §4"),
    ("retencoes:confirmar_recolhimento_action", "post", {}, {"operador_retencoes"}, "retencoes.md §5"),
    ("retencoes:anexar_guia_recolhimento_action", "post", {}, {"operador_retencoes"}, "retencoes.md §5"),
    # A contadora transmite (D9): abre o painel para isso, sem o botão de gerar.
    ("retencoes:reinf_list", "get", {}, {"operador_retencoes", "contador"}, "dicionarios_operacionais.md (Reinf)"),
    ("retencoes:gerar_lote_reinf_action", "post", {}, {"operador_retencoes"}, "dicionarios_operacionais.md (Reinf)"),
    ("retencoes:transmitir_lote_reinf_action", "post", {}, {"contador"}, "dicionarios_operacionais.md (Reinf)"),
]

# (rota, perfil) -> BUG-ID (preenchido na triagem)
DIVERGENCIAS_CONHECIDAS: dict[tuple[str, str], str] = {}


def _casos():
    for rota, metodo, kwargs, autorizados, ref in MATRIZ:
        for perfil in sorted(TODOS):
            esperado = "permite" if perfil in autorizados else "nega"
            bug = DIVERGENCIAS_CONHECIDAS.get((rota, perfil))
            yield pytest.param(
                rota, metodo, kwargs, perfil, esperado, ref,
                id=f"{rota.split(':')[1]}-{perfil}-{esperado}",
                marks=[pytest.mark.known_bug(bug)] if bug else [],
            )


@pytest.mark.parametrize("rota,metodo,kwargs,perfil,esperado,ref", list(_casos()))
def test_matriz_de_permissoes(personas, builder, rota, metodo, kwargs, perfil, esperado, ref):
    if "pk" in kwargs:
        kwargs = {**kwargs, "pk": builder.em_status("a_empenhar", com_lastro=False).pk}
    persona = personas[perfil]
    resposta = getattr(persona, metodo)(reverse(rota, kwargs=kwargs))
    if esperado == "permite":
        assert resposta.status_code != 403, f"{perfil} deveria acessar {rota} ({ref})"
    else:
        assert resposta.status_code == 403, f"{perfil} NÃO deveria acessar {rota} ({ref}); HTTP {resposta.status_code}"
