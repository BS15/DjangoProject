# Suprimento de Fundos

O módulo `suprimentos` trata concessão, execução e [prestação de contas](/negocio/glossario_conselho.md#prestacao-de-contas) de adiantamentos.

## Pontos de controle
- Concessão vinculada a justificativa e finalidade.
- Registro de despesas com documentação comprobatória.
- Prestação de contas obrigatória em prazo e formato definidos.

## Complexidade operacional
- Múltiplas validações por etapa.
- Possibilidade de contingência/devolução em caso de inconsistência.
- Necessidade de trilha íntegra para auditoria e órgãos de controle.

## Ciclo de vida
Dois workflows: `suprimento_fundos` (aberto, encerrado, cancelado) e `prestacao_suprimento` (aberta,
aguardando revisão, encerrada). Diagramas e tabelas:
[Workflows configurados](../fluxos/workflows.md#suprimento_fundos); operação:
[Suprimento de Fundos](../fluxos/suprimento_fundos.md).
