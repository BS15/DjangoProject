# ADR-0001: Motor de workflow próprio

**Status:** Proposto · **Data:** 2026-12-06

## Contexto

O GeCap tem 9 mecanismos de status para ~14 entidades, com transições e guardas espalhadas em
views, serviços e validadores. O plano de reestruturação exige: estados e transições declarados
como dados, guardas parametrizáveis registradas por nome, papéis por transição, condições
(`quando:`), efeitos transacionais, bloqueio/selagem por estado, versionamento de definições,
overlays por instalação e validação estrutural no startup (marcos, alcançabilidade, contratos de
tela).

## Decisão

Implementar um motor próprio em `commons/workflow`, sem dependência de biblioteca de workflow.

## Alternativas consideradas

- **django-fsm / django-fsm-2:** transições declaradas como decorators em métodos do modelo. Bom
  para máquinas fixas em código; não atende ao requisito central (definição como dado, overlays).
- **django-viewflow:** cobre BPMN, tarefas e UI própria. Escopo muito maior que o necessário,
  modelo de UI opinativo e conflitante com Manager-Worker/Hub-and-Spoke; licenciamento precisa
  ser avaliado antes de qualquer adoção.
- **Motor BPMN externo (Camunda, etc.):** infraestrutura adicional desproporcional a uma
  instalação por órgão.

## Consequências

- O núcleo estimado é de 400–600 linhas mais testes; o projeto passa a mantê-lo.
- Controle total sobre semântica de selagem, marcos legais e integração com os helpers existentes
  (`FilaRevisao`, `_processar_acao_lote`, `render_filtered_list`).
- Escopo fechado (seção 4 do plano): sem editor visual, sem linguagem de expressões, sem
  paralelismo/joins BPMN. Pedidos que exijam isso reabrem esta decisão.
