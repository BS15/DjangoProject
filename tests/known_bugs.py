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
    "BUG-070": {
        "titulo": "Login de quem só é suprido (ou beneficiário) cai em HTTP 403",
        "severidade": "S3-MÉDIA", "area": "suprimentos / navegação",
        "esperado": "Depois do login, o servidor que só tem papel de suprido chega a uma tela que pode abrir "
                    "(ex.: o painel com os seus suprimentos).",
        "observado": "LOGIN_REDIRECT_URL = '/' (home de processos) exige pagamentos.pode_visualizar_processos_pagamento: "
                     "403 logo após entrar. Mesma lacuna do beneficiário de diárias, sem grupo canônico de servidor.",
        "doc": "docs/arquitetura/controle_acesso_contextual.md §3.1",
        "local": "DjangoProject/settings.py (LOGIN_REDIRECT_URL); apps/pagamentos/views/support/core.py (home_page)",
    },
    # ------------------------------------------------------------------ S4
}
