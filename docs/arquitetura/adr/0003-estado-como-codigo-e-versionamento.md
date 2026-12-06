# ADR-0003: Estado como código, versão gravada no objeto e trilha única de transições

**Status:** Proposto · **Data:** 2026-12-06

## Contexto

Hoje o status de `Processo`, verbas, suprimentos e retenções é uma FK para tabelas de catálogo
(`StatusOpcoesProcesso`, `StatusChoices*`) preenchidas por `get_or_create` a partir de strings
(~85 ocorrências). Editar a tabela não muda o comportamento: o código recria os nomes. Rótulos,
semântica e comparação por string ficam acoplados.

## Decisão

- O estado passa a ser `estado = CharField` com o **código** do estado (`"autorizado"`); rótulos e
  propriedades vêm da definição.
- Cada objeto grava `workflow_versao` (ex.: `"3"` ou `"3+orgao.1"`). Objetos em andamento
  continuam resolvidos pela versão com que começaram; migração entre versões é explícita.
- Toda transição gera um `TransicaoRegistro` (workflow, versão, transição, origem, destino,
  usuário, papel, justificativa, dados do formulário). Complementa o django-simple-history, que
  continua registrando alterações de campos.
- As tabelas de catálogo de status são removidas ao fim de cada fase de migração.

## Consequências

- Na fase Pré-V1 (Clean Slate Protocol) a troca não exige migração de dados; após a V1 exigiria.
  Por isso as Fases 0–3 do plano devem anteceder a V1.
- Consultas passam a filtrar `estado__in=[...]` derivado de propriedades da definição, não de
  tuplas fixas (`STATUS_PROCESSO_*`).
- Relatórios e auditoria ganham uma fonte única e consultável de "quem moveu o quê, quando, com
  que papel".
