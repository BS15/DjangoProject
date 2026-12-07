"""Registro único de defeitos conhecidos (fonte da verdade do bug register).

Cada entrada é referenciada por testes via ``@pytest.mark.known_bug("BUG-XXX")``.
O relatório Markdown em ``docs/qualidade/bugs_conhecidos.md`` é gerado a partir
deste arquivo com ``pytest --known-bugs-report=docs/qualidade/bugs_conhecidos.md``.

Ao corrigir um defeito:
  1. o teste marcado passa a dar XPASS(strict) e a suíte falha;
  2. remova o marcador ``known_bug`` do(s) teste(s);
  3. remova a entrada daqui e regenere o relatório.
"""

SEVERIDADES = {
    "S1-CRÍTICA": "Quebra o fluxo feliz documentado ou viola controle financeiro/segurança.",
    "S2-ALTA": "Exceção documentada não é tratada (erro 500, estado inconsistente).",
    "S3-MÉDIA": "Divergência funcional com contorno disponível.",
    "S4-BAIXA": "Divergência documentação × código sem impacto funcional direto.",
}

BUGS: dict[str, dict] = {
    # ------------------------------------------------------------------ S1
    # ------------------------------------------------------------------ S2
    # ------------------------------------------------------------------ S3
    "BUG-064": {
        "titulo": "Diárias: nenhum grupo canônico cobre cadastro, autorização pelo proponente e agrupamento",
        "severidade": "S3-MÉDIA", "area": "verbas / governança",
        "esperado": "Os grupos do setup_headstart permitem tramitar a diária: cadastrar e solicitar "
                    "(pode_criar_diarias, pode_gerenciar_diarias), autorizar como proponente e agrupar "
                    "em processo (pode_agrupar_verbas).",
        "observado": "Nenhum grupo canônico recebe pode_criar_diarias, pode_gerenciar_diarias nem "
                     "pode_agrupar_verbas: só o superusuário ou permissões avulsas tramitam diárias. A "
                     "permissão pode_autorizar_diarias existe e não é usada (autorizar exige "
                     "pode_gerenciar_diarias, que também cancela e vincula).",
        "doc": "docs/governanca/catalogo_permissoes_grupos.md; docs/fluxos/diarias.md",
        "local": "commons/management/commands/setup_headstart.py (GRUPOS_PERMISSOES)",
    },
    "BUG-065": {
        "titulo": "Diárias: beneficiário precisa de permissão que abre todas as verbas para prestar contas",
        "severidade": "S3-MÉDIA", "area": "verbas / governança",
        "esperado": "O credor vinculado ao usuário acessa a própria prestação (minhas prestações, "
                    "comprovantes, encerrar) sem acesso às listas de verbas de outros.",
        "observado": "As telas e ações da prestação exigem pode_visualizar_verbas no decorator (403 sem "
                     "ela), e essa permissão também abre as listas de diárias, reembolsos, jetons e "
                     "auxílios de todos. Nenhum grupo canônico atende o beneficiário.",
        "doc": "docs/arquitetura/controle_acesso_contextual.md §1.1",
        "local": "apps/verbas_indenizatorias/views/diarias/panels.py (minha_prestacao_list_view, "
                 "gerenciar_prestacao_view); actions.py (registrar_comprovante_action, encerrar_prestacao_action)",
    },
    "BUG-027": {
        "titulo": "Suprimento: hub barra o backoffice e grupo canônico não concede suprimento",
        "severidade": "S3-MÉDIA", "area": "suprimentos / governança",
        "esperado": "Backoffice com pode_gerenciar_concessao_suprimento acessa qualquer suprimento; FUNCIONARIO(A) "
                 "CONTAS A PAGAR concede suprimentos.",
        "observado": "suprimento_detail exige pode_adicionar_despesas_suprimento (permissão do suprido) → 403 ao "
                  "backoffice; o grupo canônico não recebe pode_gerenciar_concessao_suprimento.",
        "doc": "docs/arquitetura/controle_acesso_contextual.md §3.1; catalogo_permissoes_grupos.md",
        "local": "apps/suprimentos/views/prestacao_contas/panels.py:45; setup_headstart.py",
    },
    "BUG-028": {
        "titulo": "Suprimento: despesa aceita após envio da prestação",
        "severidade": "S3-MÉDIA", "area": "suprimentos",
        "esperado": "Despesas só com prestação ABERTA.",
        "observado": "Nova despesa é gravada com prestação ENVIADA.",
        "doc": "docs/fluxos/suprimento_fundos.md §3",
        "local": "apps/suprimentos/views/prestacao_contas/actions.py",
    },
    # ------------------------------------------------------------------ S4
}
