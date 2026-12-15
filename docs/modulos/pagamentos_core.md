# Pagamentos Core

O módulo `pagamentos` é o núcleo da gestão dos [processos de pagamento](/negocio/glossario_conselho.md#processo) no GeCap.

## Papel no sistema
- Orquestrar o ciclo de vida do processo administrativo-financeiro.
- Controlar etapas, documentos obrigatórios e prontidão para avanço.
- Expor o Hub principal de acompanhamento do processo.

## Máquina de estados
O ciclo de vida do processo é o workflow `processo_pagamento` (`workflows/processo_pagamento.yaml`),
executado pelo [motor de workflow](../desenvolvedor/motor_workflow.md). O estado gravado em
`Processo.estado` é o código do estado e só muda por transição do motor, que confere papel, guardas
e registra a trilha (`TransicaoRegistro`). Diagrama e tabelas:
[Workflows configurados](../fluxos/workflows.md#processo_pagamento); operação por tela:
[Pagamentos](../fluxos/pagamentos.md).

Caminhos laterais:

- **Recusa e revogação** (autorização, contabilização, Conselho Fiscal): transições de volta a uma
  etapa anterior, com justificativa e pendência registrada.
- **[Cancelamento](/negocio/glossario_conselho.md#cancelamento)**: transição para `CANCELADO / ANULADO`
  a partir de qualquer estado não final, com justificativa. Depois do pagamento exige a devolução,
  registrada como valor a receber já recebido. Grava `CancelamentoProcessual` como trilha formal
  (ver [Fluxo de Cancelamento](../fluxos/cancelamento.md)).
- **[Contingência](/negocio/glossario_conselho.md#contingencia)**: retificação de dados com
  aprovação multinível, sem mudar o estado do processo; único caminho para alterar dados financeiros
  em estado selado. Ainda fora do motor (Fase 5 em andamento).

## Guardas ([turnpikes](/negocio/glossario_conselho.md#turnpike))
Cada transição é bloqueada até que os requisitos da etapa estejam completos (documentos, validações fiscais, autorizações e consistência cadastral). As guardas são declaradas por transição no YAML e implementadas em `apps/pagamentos/workflow_regras.py`.
