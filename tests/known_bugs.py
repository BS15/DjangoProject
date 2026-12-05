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
    "BUG-029": {
        "titulo": "Painel fiscal (visão NF): filtro Emitente/Credor sempre responde 500",
        "severidade": "S3-MÉDIA", "area": "retenções / listagens",
        "esperado": "Busca parcial pelo nome do emitente filtra as notas fiscais.",
        "observado": "RetencaoNotaFilter.emitente aplica icontains sobre a FK nome_emitente → FieldError "
                  "(Unsupported lookup) para qualquer valor digitado.",
        "doc": "tests/integridade/test_filtros_listagem.py",
        "local": "apps/retencoes/filters.py (RetencaoNotaFilter.emitente)",
    },
    "BUG-030": {
        "titulo": "Painel fiscal (visão individual): filtro Emitente/Credor responde 500 com nome",
        "severidade": "S3-MÉDIA", "area": "retenções / listagens",
        "esperado": "Busca pelo nome do emitente filtra as retenções.",
        "observado": "RetencaoIndividualFilter.emitente compara texto exato com a FK "
                  "nota_fiscal__nome_emitente → ValueError (Field 'id' expected a number).",
        "doc": "tests/integridade/test_filtros_listagem.py",
        "local": "apps/retencoes/filters.py (RetencaoIndividualFilter.emitente)",
    },
    "BUG-031": {
        "titulo": "Painel fiscal: Nº do Processo não numérico responde 500",
        "severidade": "S3-MÉDIA", "area": "retenções / listagens",
        "esperado": "Valor não numérico vira erro de formulário (ou lista vazia).",
        "observado": "Os filtros processo/processo_lancamento são CharFilter sobre campo inteiro → "
                  "ValueError (Field 'id' expected a number) com entrada como '12a'.",
        "doc": "tests/integridade/test_filtros_listagem.py",
        "local": "apps/retencoes/filters.py (RetencaoNota/Processo/IndividualFilter)",
    },
    # ------------------------------------------------------------------ S4
}
