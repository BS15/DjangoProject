# Verbas Indenizatórias

O módulo `verbas_indenizatorias` cobre processos como [diárias](/negocio/glossario_conselho.md#diaria), [jetons](/negocio/glossario_conselho.md#jeton) e [auxílios](/negocio/glossario_conselho.md#auxilio) conforme normativos internos.

## Escopo funcional
- Solicitação, análise e autorização de verbas.
- Cálculo e validação de elegibilidade.
- Integração com a esteira de pagamento para execução financeira.

## Ciclo de vida
Diária, reembolso de combustível, jeton e auxílio representação compartilham o workflow
`verba_indenizatoria` (`workflows/verba_indenizatoria.yaml`): rascunho, solicitação, autorização,
revisão operacional, vínculo a processo de pagamento e pagamento (automático, pela baixa do
processo). A prestação de contas da diária tem workflow próprio (`prestacao_contas`). Diagramas e
tabelas: [Workflows configurados](../fluxos/workflows.md#verba_indenizatoria); operação:
[Diárias](../fluxos/diarias.md).

## Controles
- Rastreabilidade de quem aprovou e quando.
- Bloqueio de avanço quando [pré-requisitos](/negocio/glossario_conselho.md#turnpike) não forem atendidos.
