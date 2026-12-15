# Fluxo: Suprimento de Fundos

Este documento descreve o workflow operacional vigente de [suprimentos](/negocio/glossario_conselho.md#suprimento-de-fundos), incluindo a etapa formal de [prestação de contas](/negocio/glossario_conselho.md#prestacao-de-contas) (`aberta → enviada → encerrada`) e a integração com o [Processo](/negocio/glossario_conselho.md#processo).

O suprimento e a prestação estão no motor de workflow (`commons/workflow`), como o processo e as
verbas. Estados, transições, papéis, guardas, efeitos e a fila de revisão vêm de
`workflows/suprimento_fundos.yaml` e `workflows/prestacao_suprimento.yaml`; os blocos de regra estão
em `apps/suprimentos/workflow_regras.py` e as consultas à definição em `apps/suprimentos/fluxo.py`.
O código chama as transições pela ação (`enviar`, `devolver_para_correcao`, `aprovar`, `cancelar`,
`encerrar`), agrupa estados por etiqueta (`aceita_despesas`, `libera_conferencia`) e acha a fila de
revisão pelo painel ligado à rota `suprimentos:revisar_prestacoes_list`. Por isso uma instalação pode
renomear estados ou acrescentar etapas no YAML sem mexer no código
(ver `tests/workflow_alternativo/test_configurabilidade_suprimento.py`).

---

## Visão integrada (suprimento, processo e prestação)

O suprimento é um adiantamento (Lei 4.320, art. 68): o processo é pago **antes** da aplicação dos
recursos, e a prestação de contas vem depois. A conferência do processo espera a prestação.

```mermaid
stateDiagram-v2
    [*] --> SUPRIMENTO_ABERTO : add_suprimento_action (operador)
    SUPRIMENTO_ABERTO --> PROCESSO_A_EMPENHAR : criar_processo_para_suprimento
    PROCESSO_A_EMPENHAR --> PROCESSO_PAGO_EM_CONFERENCIA : empenho, liquidação pela concessão, autorização, lançamento, comprovante
    PROCESSO_PAGO_EM_CONFERENCIA --> PRESTACAO_ABERTA : suprido lança despesas
    PRESTACAO_ABERTA --> PRESTACAO_ENVIADA : enviar_prestacao_suprimento_action (suprido)
    PRESTACAO_ENVIADA --> PRESTACAO_ABERTA : devolver_prestacao_suprimento_action (operador, com motivo)
    PRESTACAO_ENVIADA --> PRESTACAO_ENCERRADA : aprovar_prestacao_suprimento_action (operador, nunca o suprido)
    PRESTACAO_ENCERRADA --> SUPRIMENTO_ENCERRADO : efeito encerrar_suprimento (transição automática encerrar)
    SUPRIMENTO_ENCERRADO --> PROCESSO_PAGO_A_CONTABILIZAR : conferir (guarda prestacao_suprimento_encerrada)
    PROCESSO_PAGO_A_CONTABILIZAR --> [*]
```

### Quem faz cada etapa

| Etapa | Grupo / papel | Permissões |
|---|---|---|
| Concessão, cancelamento | `FUNCIONARIO(A)` / `SUPERVISOR(A) CONTAS A PAGAR` | `acesso_backoffice` + `pode_gerenciar_concessao_suprimento` |
| Empenho, liquidação, lançamento, comprovante, conferência | `FUNCIONARIO(A)` / `SUPERVISOR(A) CONTAS A PAGAR` | `pagamentos.operador_contas_a_pagar` |
| Autorização do pagamento | `ORDENADOR(A) DE DESPESA` | `pagamentos.pode_autorizar_pagamento` |
| Despesas, envio da prestação, relatório | o próprio suprido (credor PF vinculado ao usuário) | nenhuma: acesso pelo vínculo `credor.usuario`; a home leva o suprido ao seu painel |
| Revisão e aprovação da prestação | `FUNCIONARIO(A)` / `SUPERVISOR(A) CONTAS A PAGAR`, exceto o suprido e quem enviou | `pode_gerir_prestacao_contas_suprimento` |
| Contabilização | `CONTADOR(A)` | `pagamentos.pode_contabilizar` |

Ordenador, contador, conselheiro e operador de retenções não abrem nenhuma tela de suprimentos.
O suprido vê no painel apenas os próprios suprimentos.

---

## 1. Entidades e estados

### `SuprimentoDeFundos`

<!-- workflow-doc:diagrama suprimento_fundos -->
```mermaid
stateDiagram-v2
    state "ABERTO" as aberto
    state "ENCERRADO" as encerrado
    state "CANCELADO / ANULADO" as cancelado
    [*] --> aberto
    aberto --> encerrado : Encerrar (prestação aprovada) (automática)
    aberto --> cancelado : Cancelar suprimento
    encerrado --> cancelado : Cancelar suprimento
    cancelado --> [*]
    classDef selado fill:#fff3cd,stroke:#b58900
    classDef final fill:#e9ecef,stroke:#495057,stroke-width:2px
    classDef varias_origens fill:#ffffff,stroke:#6c757d,stroke-dasharray:4 3
    class cancelado final
```
<!-- /workflow-doc -->

- Workflow `suprimento_fundos` ([tabelas](workflows.md#suprimento_fundos)): `aberto` (inicial, etiqueta `aceita_despesas`) → `encerrado`
  (automática, pela aprovação da prestação) e `cancelado` (final). `encerrado` e `cancelado` têm a
  etiqueta `libera_conferencia`. O suprimento salvo pela primeira vez nasce no estado inicial.
- Mantém vínculo com [Processo](/negocio/glossario_conselho.md#processo) financeiro criado automaticamente.

### `PrestacaoContasSuprimento`

- Relacionamento `OneToOne` com `SuprimentoDeFundos`.
<!-- workflow-doc:diagrama prestacao_suprimento -->
```mermaid
stateDiagram-v2
    state "ABERTA" as aberta
    state "AGUARDANDO REVISÃO" as enviada
    state "ENCERRADA" as encerrada
    [*] --> aberta
    aberta --> enviada : Enviar prestação
    enviada --> aberta : Devolver para correção
    enviada --> encerrada : Aprovar e encerrar
    encerrada --> [*]
    classDef selado fill:#fff3cd,stroke:#b58900
    classDef final fill:#e9ecef,stroke:#495057,stroke-width:2px
    classDef varias_origens fill:#ffffff,stroke:#6c757d,stroke-dasharray:4 3
    class encerrada final
```
<!-- /workflow-doc -->

- Workflow `prestacao_suprimento` ([tabelas](workflows.md#prestacao_suprimento)):
  - `aberta` (etiqueta `aceita_despesas`: o suprido lança despesas e envia),
  - `enviada` ("AGUARDANDO REVISÃO", estado do painel da fila de revisão),
  - `encerrada` (final, aprovada).
- Não reusa `workflows/prestacao_contas.yaml` (diárias): o ciclo tem devolução para correção e os
  papéis são do backoffice de suprimentos.

### Selagem de domínio (immutability gate)

Quando o [Processo](/negocio/glossario_conselho.md#processo) vinculado está em estágios pagos ou posteriores, mutações sensíveis de `SuprimentoDeFundos` e `DespesaSuprimento` são bloqueadas (`save/delete` e operações em massa).

---

## 2. Concessão do suprimento

**GET:** `add_suprimento_view`  
**POST:** `add_suprimento_action`  
**Permissão:** `suprimentos.acesso_backoffice` + `suprimentos.pode_gerenciar_concessao_suprimento`

Na criação:

1. O suprimento nasce como `ABERTO`.
2. É criado um [Processo](/negocio/glossario_conselho.md#processo) com:
   - tipo: `SUPRIMENTO DE FUNDOS`,
   - forma de pagamento: `CARTÃO PRÉ-PAGO` (o suprimento é creditado no cartão do suprido; a
     taxa de saque cobre a retirada em espécie),
   - credor: o suprido,
   - status inicial: `A EMPENHAR`,
   - `valor_bruto = valor_liquido + taxa_saque` e `valor_liquido = valor_liquido` do suprimento.

   Tipo e forma de pagamento são reaproveitados do catálogo (`setup_headstart`) e criados só se
   ausentes. Suprimento e processo são gravados na mesma transação: se o processo falhar, o
   suprimento não é criado. A forma de pagamento pode ser ajustada na capa do processo.
3. O [Processo](/negocio/glossario_conselho.md#processo) é vinculado ao suprimento.
4. O processo segue a esteira normal até o pagamento. Na liquidação (`avancar_para_pagamento`) a
   guarda `notas_fiscais_aptas` não vale para suprimento: o adiantamento liquida-se pela concessão,
   e as notas das despesas chegam na prestação de contas. No comprovante, a soma não precisa bater
   com o valor líquido (a taxa de saque compõe o valor bruto).

---

## 3. Execução e lançamento de despesas

**Hub:** `gerenciar_suprimento_view` (somente leitura com comandos)  
**Spoke de inclusão:** `adicionar_despesa_view` / `adicionar_despesa_action`
**Acesso:** o suprido, pelo vínculo `credor.usuario` (sem permissão); o backoffice só acompanha

Regras operacionais:

- Inclusão de despesas só ocorre enquanto:
  - suprimento não estiver encerrado nem cancelado, e
  - prestação estiver `ABERTA`.
- O processo já está pago quando as despesas são lançadas: enquanto o suprimento está `ABERTO`, o
  selo pós-pagamento do processo não alcança as despesas. Encerrado ou cancelado o suprimento, o
  selo volta a valer.
- O backoffice abre o hub para acompanhar, cancelar e chegar à revisão; lançar despesa e enviar a
  prestação são só do suprido, pelo vínculo do credor com o usuário (sem permissão).
- Cada despesa registra dados fiscais/financeiros e arquivo comprobatório.

---

## 4. Envio da prestação (suprido)

**POST:** `enviar_prestacao_suprimento_action`  
**Service:** `enviar_prestacao_suprimento`
**Acesso:** só o suprido, pelo vínculo `credor.usuario` (o termo de fidedignidade é pessoal)

Transição: `ABERTA → ENVIADA`.

Validações:

- Se `saldo_remanescente > 0`, comprovante de devolução é obrigatório.
- Exige confirmação do termo de fidedignidade no formulário.

Efeitos:

- marca `submetido_em`, `submetido_por`,
- grava comprovante/data de devolução (quando informados),
- envia para fila de revisão operacional.

---

## 5. Revisão e aprovação (operador)

**Fila:** `revisar_prestacoes_suprimento_view`  
**Tela de revisão:** `revisar_prestacao_suprimento_view`  
**POST de aprovação:** `aprovar_prestacao_suprimento_action`  
**Service:** `encerrar_prestacao_suprimento`
**Permissão:** `suprimentos.pode_gerir_prestacao_contas_suprimento`

Transição: `ENVIADA → ENCERRADA`.

Recusas:

- processo ainda não pago (antes do crédito não há o que prestar contas);
- segregação de funções: o suprido e quem enviou a prestação não a aprovam (HTTP 403; o botão nem aparece).

Na aprovação:

1. Se houver saldo remanescente, cria `Devolucao` automaticamente no `Processo` com base no comprovante da prestação.
2. O efeito `encerrar_suprimento` executa a transição automática `encerrar`: o suprimento vai para `encerrado`.
3. Fecha a prestação (`encerrado_em`, `encerrado_por`).
4. A conferência do processo (`conferir`), até então barrada pela guarda `prestacao_suprimento_encerrada`, fica liberada.

A fila de revisão tem link no menu lateral e no painel de suprimentos.

### Devolução para correção

**POST:** `devolver_prestacao_suprimento_action` · **Service:** `devolver_prestacao_suprimento`
**Permissão:** `suprimentos.pode_gerir_prestacao_contas_suprimento` (nunca o suprido nem quem enviou)

Transição: `ENVIADA → ABERTA`, com motivo obrigatório. O suprido vê o motivo em destaque no hub,
volta a lançar despesas e reenvia a prestação (aceitando de novo o termo de fidedignidade). No
reenvio, o comprovante de devolução já anexado continua valendo; anexar outro o substitui.

---

## 6. Cancelamento

**Spoke (GET):** `cancelar_suprimento_spoke_view`  
**Action (POST):** `cancelar_suprimento_action`  
**Permissão:** `suprimentos.acesso_backoffice` + `suprimentos.pode_gerenciar_concessao_suprimento`  
**Serviço:** `cancelar_suprimento` (`apps/pagamentos/services/cancelamentos.py`)

- Justificativa é sempre obrigatória.
- **Quando o processo já foi pago** (o que vale para todo suprimento `encerrado`) (numerário creditado), o formulário exige os dados de devolução correspondente (valor, data e comprovante). A `DevolucaoProcessual` é criada atomicamente na mesma transação.
- A transação atômica:
  1. Cria `DevolucaoProcessual` no processo vinculado (se encerrado).
  2. Executa a transição `cancelar` do suprimento (com a justificativa; o motor confere a origem e o papel `concessor_suprimento`).
  3. Executa `cancelar_por_vinculo` no processo (`CANCELADO / ANULADO`).
  4. Grava `CancelamentoProcessual` (tipo `SUPRIMENTO`).

Consulte o [Fluxo de Cancelamento](cancelamento.md) para a especificação completa.

---

## 7. Fechamento direto (removido)

A rota legada `fechar_suprimento_action` foi removida em 2026-12 (BUG-056): encerrava o suprimento
sem prestação enviada nem devolução do saldo, e não tinha botão na interface. O encerramento é
feito apenas pela aprovação da prestação (seção 5). A permissão `suprimentos.pode_encerrar_suprimento`
continua no catálogo, sem uso.

---

## 8. Referências de código

| Componente | Localização |
|-----------|------------|
| Modelos de suprimento/prestação | `apps/suprimentos/models.py` |
| Cadastro (GET/POST) | `apps/suprimentos/views/cadastro/panels.py` / `apps/suprimentos/views/cadastro/actions.py` |
| Painéis de prestação (GET) | `apps/suprimentos/views/prestacao_contas/panels.py` |
| Ações de prestação (POST) | `apps/suprimentos/views/prestacao_contas/actions.py` |
| Serviços de prestação | `apps/suprimentos/services/prestacao.py` |
| Atualização de status após fechamento | `apps/suprimentos/views/helpers.py` |
| Integração com processo | `apps/suprimentos/services/processo_integration.py` |
| **Serviço de cancelamento** | **`apps/pagamentos/services/cancelamentos.py`** |
