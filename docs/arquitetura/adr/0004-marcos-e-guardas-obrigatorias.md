# ADR-0004: Marcos legais e guardas obrigatórias não configuráveis

**Status:** Proposto · **Data:** 2026-12-06

## Contexto

Tornar o fluxo configurável não pode permitir que uma instalação desative controles legais ou
financeiros. A caracterização da Fase 0 mostrou que hoje o modelo só protege 4 pares de status e
que a origem de cada transição é conferida apenas nas views (ex.: BUG-058).

## Decisão

1. **Marcos.** Estados podem declarar `marco:` com significado legal fixo: `empenhado`,
   `liquidado`, `autorizado_pagamento`, `pago`, `contabilizado`, `arquivado`, `cancelado`.
   O código (selagem, Reinf, propagação para verbas, telas) referencia **marcos**, nunca nomes de
   estado.
2. **Validação de grafo no startup:** todo estado alcançável a partir do inicial; marcos
   obrigatórios presentes; nenhum caminho alcança `autorizado_pagamento` ou `pago` sem passar por
   `liquidado`, nem `liquidado` sem `empenhado` (Lei 4.320/64, arts. 60, 62 e 63), salvo workflows
   declarados extraorçamentários.
3. **Guardas obrigatórias** declaradas em código pelo domínio e aplicadas pelo motor
   independentemente da definição; overlays não podem removê-las:

    | Momento | Guarda |
    |---|---|
    | Entrada em estado com marco `empenhado` | documento orçamentário com validade material |
    | Entrada em estado com marco `pago` | comprovante anexado; soma dos comprovantes = valor líquido (exceto tipos que dispensam) |
    | Entrada em estado `selado` | recolhimentos de retenções completos |
    | Qualquer estado `selado` | imutabilidade de `CAMPOS_SELADOS` |

4. **Origem sempre conferida pelo motor**, nunca pela view.

## Consequências

- Classes inteiras de defeito (como o BUG-058) deixam de ser possíveis: a view não decide origem.
- Órgãos podem adicionar etapas, papéis e guardas, mas não enfraquecer o controle.
- Workflows extraorçamentários (cauções) precisam de declaração explícita para dispensar os marcos
  orçamentários.
