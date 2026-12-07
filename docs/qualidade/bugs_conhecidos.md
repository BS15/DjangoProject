# Registro de Defeitos Conhecidos

!!! info "Arquivo gerado"
    Gerado por `pytest --known-bugs-report=docs/qualidade/bugs_conhecidos.md`.
    A fonte da verdade é `tests/known_bugs.py`; não edite este arquivo à mão.

Última geração: 2026-12-07 · Total de defeitos: 1

## Resumo por severidade

| Severidade | Significado | Qtd. |
|---|---|---|
| S1-CRÍTICA | Quebra o fluxo feliz documentado ou viola controle financeiro/segurança. | 0 |
| S2-ALTA | Exceção documentada não é tratada (erro 500, estado inconsistente). | 0 |
| S3-MÉDIA | Divergência funcional com contorno disponível. | 1 |
| S4-BAIXA | Divergência documentação × código sem impacto funcional direto. | 0 |

## Índice

| ID | Sev. | Área | Título | Status na última execução |
|---|---|---|---|---|
| [BUG-070](#bug-070) | S3-MÉDIA | suprimentos / navegação | Login de quem só é suprido (ou beneficiário) cai em HTTP 403 | 🔴 reproduz |

## Detalhamento

### BUG-070

**Login de quem só é suprido (ou beneficiário) cai em HTTP 403**

- **Severidade:** S3-MÉDIA
- **Área:** suprimentos / navegação
- **Comportamento documentado:** Depois do login, o servidor que só tem papel de suprido chega a uma tela que pode abrir (ex.: o painel com os seus suprimentos).
- **Comportamento observado:** LOGIN_REDIRECT_URL = '/' (home de processos) exige pagamentos.pode_visualizar_processos_pagamento: 403 logo após entrar. Mesma lacuna do beneficiário de diárias, sem grupo canônico de servidor.
- **Referência na documentação:** docs/arquitetura/controle_acesso_contextual.md §3.1
- **Local provável no código:** DjangoProject/settings.py (LOGIN_REDIRECT_URL); apps/pagamentos/views/support/core.py (home_page)
- **Testes que reproduzem:**
    - `tests/fluxos/test_suprimentos.py::TestQuemNaoPodeAgir::test_suprido_cai_numa_tela_que_pode_abrir_depois_do_login`

