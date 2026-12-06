# Registro de Defeitos Conhecidos

!!! info "Arquivo gerado"
    Gerado por `pytest --known-bugs-report=docs/qualidade/bugs_conhecidos.md`.
    A fonte da verdade é `tests/known_bugs.py`; não edite este arquivo à mão.

Última geração: 2026-12-06 · Total de defeitos: 3

## Resumo por severidade

| Severidade | Significado | Qtd. |
|---|---|---|
| S1-CRÍTICA | Quebra o fluxo feliz documentado ou viola controle financeiro/segurança. | 1 |
| S2-ALTA | Exceção documentada não é tratada (erro 500, estado inconsistente). | 0 |
| S3-MÉDIA | Divergência funcional com contorno disponível. | 2 |
| S4-BAIXA | Divergência documentação × código sem impacto funcional direto. | 0 |

## Índice

| ID | Sev. | Área | Título | Status na última execução |
|---|---|---|---|---|
| [BUG-058](#bug-058) | S1-CRÍTICA | pagamentos / máquina de estados | Registro de empenho reabre processo em qualquer status | 🔴 reproduz |
| [BUG-027](#bug-027) | S3-MÉDIA | suprimentos / governança | Suprimento: hub barra o backoffice e grupo canônico não concede suprimento | 🔴 reproduz |
| [BUG-028](#bug-028) | S3-MÉDIA | suprimentos | Suprimento: despesa aceita após envio da prestação | 🔴 reproduz |

## Detalhamento

### BUG-058

**Registro de empenho reabre processo em qualquer status**

- **Severidade:** S1-CRÍTICA
- **Área:** pagamentos / máquina de estados
- **Comportamento documentado:** registrar_empenho só atua sobre processo em A EMPENHAR; fora da etapa a ação é recusada.
- **Comportamento observado:** A view não confere o status de origem e o turnpike só valida o par A EMPENHAR → AGUARDANDO LIQUIDAÇÃO; processo autorizado, pago ou ARQUIVADO volta para AGUARDANDO LIQUIDAÇÃO.
- **Referência na documentação:** docs/fluxos/pagamentos.md; docs/arquitetura/plano_reestruturacao_workflow.md (Fase 0)
- **Local provável no código:** apps/pagamentos/views/pre_payment/empenho/actions.py (registrar_empenho_action)
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_excecoes.py::TestMaquinaDeEstados::test_registro_de_empenho_ignora_processo_fora_da_etapa[A PAGAR - AUTORIZADO]`
    - `tests/fluxos/test_pagamentos_excecoes.py::TestMaquinaDeEstados::test_registro_de_empenho_ignora_processo_fora_da_etapa[ARQUIVADO]`
    - `tests/fluxos/test_pagamentos_excecoes.py::TestMaquinaDeEstados::test_registro_de_empenho_ignora_processo_fora_da_etapa[PAGO - A CONTABILIZAR]`

### BUG-027

**Suprimento: hub barra o backoffice e grupo canônico não concede suprimento**

- **Severidade:** S3-MÉDIA
- **Área:** suprimentos / governança
- **Comportamento documentado:** Backoffice com pode_gerenciar_concessao_suprimento acessa qualquer suprimento; FUNCIONARIO(A) CONTAS A PAGAR concede suprimentos.
- **Comportamento observado:** suprimento_detail exige pode_adicionar_despesas_suprimento (permissão do suprido) → 403 ao backoffice; o grupo canônico não recebe pode_gerenciar_concessao_suprimento.
- **Referência na documentação:** docs/arquitetura/controle_acesso_contextual.md §3.1; catalogo_permissoes_grupos.md
- **Local provável no código:** apps/suprimentos/views/prestacao_contas/panels.py:45; setup_headstart.py
- **Testes que reproduzem:**
    - `tests/fluxos/test_suprimentos.py::TestExcecoesSuprimento::test_backoffice_com_gestao_de_concessao_acessa_qualquer_suprimento`
    - `tests/fluxos/test_suprimentos.py::TestExcecoesSuprimento::test_operador_canonico_concede_suprimento`
    - `tests/fluxos/test_suprimentos.py::TestFluxoFelizSuprimento::test_hub_do_suprimento_abre`

### BUG-028

**Suprimento: despesa aceita após envio da prestação**

- **Severidade:** S3-MÉDIA
- **Área:** suprimentos
- **Comportamento documentado:** Despesas só com prestação ABERTA.
- **Comportamento observado:** Nova despesa é gravada com prestação ENVIADA.
- **Referência na documentação:** docs/fluxos/suprimento_fundos.md §3
- **Local provável no código:** apps/suprimentos/views/prestacao_contas/actions.py
- **Testes que reproduzem:**
    - `tests/fluxos/test_suprimentos.py::TestExcecoesSuprimento::test_despesa_bloqueada_apos_envio_da_prestacao`

