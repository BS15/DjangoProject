# Fluxo: Cancelamento

Este documento descreve o fluxo formal de [cancelamento](/negocio/glossario_conselho.md#cancelamento) no GeCap — aplicável a [processos de pagamento](/negocio/glossario_conselho.md#processo), [verbas indenizatórias](/negocio/glossario_conselho.md#auxilios) ([diárias](/negocio/glossario_conselho.md#diaria), [reembolsos](/negocio/glossario_conselho.md#reembolso), [jetons](/negocio/glossario_conselho.md#jeton), [auxílios](/negocio/glossario_conselho.md#auxilio)) e [suprimentos de fundos](/negocio/glossario_conselho.md#suprimento-de-fundos) — incluindo a regra de **[devolução](/negocio/glossario_conselho.md#devolucao) obrigatória** quando a entidade já está paga.

!!! note "Fase 5"
    A migração do registro de cancelamento (`CancelamentoProcessual`) para o motor de workflow faz
    parte da Fase 5 do [Plano de Reestruturação](../arquitetura/plano_reestruturacao_workflow.md),
    em andamento. Este documento descreve o funcionamento atual.

---

## Regra central

Qualquer entidade pode ser cancelada a qualquer momento mediante justificativa obrigatória. Há, porém, uma restrição adicional para entidades já pagas:

!!! warning "Entidade paga → devolução obrigatória"
    Quando o [cancelamento](/negocio/glossario_conselho.md#cancelamento) ocorre sobre uma entidade já paga, o operador deve informar, no mesmo formulário, os dados da [devolução](/negocio/glossario_conselho.md#devolucao) correspondente. A devolução é registrada na mesma transação do cancelamento.

| Entidade | Condição de "pago" |
|----------|-------------------|
| Processo | Estado selado (`selado: true` em `workflows/processo_pagamento.yaml`): `PAGO - EM CONFERÊNCIA` em diante |
| Verba indenizatória (diária, reembolso, jeton, auxílio) | `estado == "paga"` (ou contida em processo já pago) |
| Suprimento de fundos | Processo do suprimento em estado selado (o numerário já foi creditado ao suprido) |

---

## Fluxo da operação

A mudança de estado é a transição `cancelar` de cada workflow ([processo](workflows.md#processo_pagamento),
[verbas](workflows.md#verba_indenizatoria), [suprimento](workflows.md#suprimento_fundos)), que parte de
qualquer estado não final e exige justificativa. O diagrama abaixo mostra a operação do serviço em
torno da transição.

```mermaid
stateDiagram-v2
    [*] --> QUALQUER_STATUS

    QUALQUER_STATUS --> CANCELAMENTO_SPOKE : Operador acessa spoke de cancelamento

    CANCELAMENTO_SPOKE --> VALIDACAO : POST com justificativa (+ dados de devolução se pago)

    VALIDACAO --> ERRO : Justificativa vazia OU entidade paga sem devolução
    ERRO --> CANCELAMENTO_SPOKE : Redirect com mensagem de erro

    VALIDACAO --> TRANSACAO_ATOMICA : Dados válidos

    TRANSACAO_ATOMICA --> DEVOLUCAO_CRIADA : se entidade paga
    DEVOLUCAO_CRIADA --> ENTIDADE_CANCELADA
    TRANSACAO_ATOMICA --> ENTIDADE_CANCELADA : se não paga
    ENTIDADE_CANCELADA --> CANCELAMENTO_REGISTRADO : CancelamentoProcessual criado
    CANCELAMENTO_REGISTRADO --> [*]
```

---

## Fluxo por entidade

### 1. Cancelamento de Processo

**GET (spoke):** `cancelar_processo_spoke_view`  
**POST (ação):** `cancelar_processo_action`  
**Permissão:** `pagamentos.operador_contas_a_pagar`  
**Serviço:** `registrar_cancelamento_processo` (`apps/pagamentos/services/cancelamentos.py`)

O botão "Cancelar Processo" aparece no hub `process_detail` para processos que ainda não estão cancelados.

Passos:

1. Operador acessa a spoke de cancelamento (`/processo/<pk>/cancelar/`).
2. O painel detecta se o processo está em estado selado (pago ou posterior) e sinaliza `processo_pago=True` no contexto.
3. Se `processo_pago`, o formulário exibe o card de devolução obrigatória com campos:
   - `valor_devolvido`
   - `data_devolucao`
   - `comprovante_devolucao` (arquivo PDF/JPG/PNG)
   - `motivo_devolucao` (opcional; gerado automaticamente se vazio)
4. O operador preenche a justificativa (obrigatória) e os dados de devolução (quando aplicável).
5. Na ação POST:
   - Valida justificativa.
   - Valida dados de devolução (se processo pago).
   - Em transação atômica:
     - Registra a devolução como valor a receber já recebido (se processo pago).
     - Executa a transição `cancelar` do processo (destino `CANCELADO / ANULADO`).
     - Cria `CancelamentoProcessual` (tipo `PROCESSO`).
6. Redirect para `process_detail`.

---

### 2. Cancelamento de Verba Indenizatória

**Serviço:** `cancelar_verba` (`apps/pagamentos/services/cancelamentos.py`)  
**Entidades suportadas:** `Diaria`, `ReembolsoCombustivel`, `Jeton`, `AuxilioRepresentacao`

| Verba | GET spoke | POST action | Permissão |
|-------|-----------|-------------|-----------|
| Diária | `cancelar_diaria_spoke_view` | `cancelar_diaria_action` | `verbas_indenizatorias.pode_gerenciar_diarias` |
| Reembolso | `cancelar_reembolso_spoke_view` | `cancelar_reembolso_action` | `verbas_indenizatorias.pode_gerenciar_reembolsos` |
| Jeton | `cancelar_jeton_spoke_view` | `cancelar_jeton_action` | `verbas_indenizatorias.pode_gerenciar_jetons` |
| Auxílio | `cancelar_auxilio_spoke_view` | `cancelar_auxilio_action` | `verbas_indenizatorias.pode_gerenciar_auxilios` |

**O processo não é anulado** ao cancelar uma verba — a regra é a mesma para os quatro tipos
(detalhes e tabela em [Fluxo: Diárias §9](diarias.md#9-cancelamento)). "Paga" significa verba `PAGA`
ou contida em processo já baixado (`verba_esta_paga`).

| Situação | Verba | Processo | Devolução |
|---|---|---|---|
| Sem processo | `CANCELADO / ANULADO`, `autorizada=False` (quando houver) | — | — |
| Em processo **pré-autorização** | Cancelada e **desvinculada** | Totais recalculados; segue o fluxo. Cancelado só se ficar sem verbas. | — |
| Em processo **autorizado e não pago** | **Recusado** — a verba não sai do processo nessa etapa | Inalterado | — |
| **Paga** | Cancelada, **permanece no processo** | Estado e totais inalterados (o total mostra o valor debitado) | Obrigatória → valor a receber já recebido, com o recebimento no processo |

Regras comuns:

1. Spoke renderiza o formulário; quando `verba_esta_paga`, passa `entidade_paga=True` e o template inclui
   o partial `_cancelamento_devolucao.html` com os campos de devolução.
2. Verba já cancelada ou `REJEITADA` não pode ser cancelada: o cancelamento é a transição `cancelar` de `workflows/verba_indenizatoria.yaml`, que registra a justificativa na trilha.
3. Em transação atômica, `cancelar_verba` aplica a linha da tabela e grava `CancelamentoProcessual`
   (tipo da verba, FK para o objeto e, quando houver, para o processo — o cancelamento consta no processo).
4. Nas transições seguintes do processo que levam as verbas a `PAGA` (efeito `pagar_verbas_vinculadas`), verbas canceladas após o pagamento não voltam a `PAGA`.
5. O hub do processo de verbas exibe o card **Cancelamentos e Devoluções** e o total devolvido ao caixa.

---

### 3. Cancelamento de Suprimento

**GET (spoke):** `cancelar_suprimento_spoke_view`  
**POST (ação):** `cancelar_suprimento_action`  
**Permissão:** `suprimentos.acesso_backoffice`  
**Serviço:** `cancelar_suprimento` (`apps/pagamentos/services/cancelamentos.py`)

Condição de pago: o processo do suprimento está em estado selado (`suprimento_pago`): o numerário
já foi creditado ao suprido, o que acontece antes da prestação de contas.

Passos:

1. Spoke detecta `suprimento_pago` e passa `entidade_paga=True`.
2. Formulário exibe campos de devolução quando aplicável.
3. Na ação POST:
   - Valida justificativa e dados de devolução (se pago).
   - Em transação atômica:
     - Registra a devolução como valor a receber já recebido (se pago).
     - Executa a transição `cancelar` do suprimento (`ABERTO` ou `ENCERRADO` → `CANCELADO / ANULADO`).
     - Cancela o processo vinculado (transição `cancelar_por_vinculo`).
     - Cria `CancelamentoProcessual` (tipo `SUPRIMENTO`).

---

## Modelo de dados

### `CancelamentoProcessual`

Registro formal de cancelamento vinculado ao processo e opcionalmente à entidade cancelada.

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `processo` | FK `Processo` | Processo financeiro afetado |
| `tipo` | choice | `PROCESSO`, `DIARIA`, `REEMBOLSO`, `JETON`, `AUXILIO`, `SUPRIMENTO` |
| `justificativa` | TextField | Motivo obrigatório |
| `registrado_por` | FK User | Quem executou o cancelamento |
| `diaria` / `reembolso` / `jeton` / `auxilio` / `suprimento` | FK nullable | Referência à entidade cancelada |

### Devolução (quando pago)

A devolução é registrada como [valor a receber](workflows.md#valor_a_receber) já recebido (acerto
regular, motivo "cancelamento após o pagamento"), na mesma transação do cancelamento: o
`ValorAReceber` nasce quitado e o comprovante vira o recebimento (`DevolucaoProcessual`), que fica
também no processo de origem.

Campos informados no formulário:

| Campo | Descrição |
|-------|-----------|
| `valor_devolvido` | Valor efetivamente devolvido |
| `data_devolucao` | Data da devolução |
| `motivo_devolucao` | Motivo (gerado automaticamente se não informado) |
| `comprovante_devolucao` | GRU, depósito ou outro comprovante |

Histórico em `django-simple-history` em ambos os modelos.

---

## Infraestrutura compartilhada

### Serviço central

`apps/pagamentos/services/cancelamentos.py` concentra toda a lógica de negócio do cancelamento. As views são roteadoras; nenhuma lógica de mutação fica nas actions.

```python
# API pública do serviço
registrar_cancelamento_processo(processo, justificativa, usuario, dados_devolucao=None)
cancelar_verba(verba, justificativa, usuario, dados_devolucao=None)
cancelar_suprimento(suprimento, justificativa, usuario, dados_devolucao=None)

# Helper de extração de dados do POST
extrair_dados_devolucao_do_post(request) -> dict | None
```

### Partial de devolução

`commons/templates/commons/partials/_cancelamento_devolucao.html`

Incluído por todos os templates de spoke de cancelamento. Renderiza o card de devolução obrigatória apenas quando `entidade_paga` é `True` no contexto.

### Formulário com `multipart/form-data`

Todos os templates de cancelamento usam `enctype="multipart/form-data"` para suportar o upload do comprovante de devolução.

---

## Referências de código

| Componente | Localização |
|-----------|------------|
| Serviço central | `apps/pagamentos/services/cancelamentos.py` |
| Spoke/action de processo | `apps/pagamentos/views/support/cancelamento/` |
| Spokes/actions de verbas | `apps/verbas_indenizatorias/views/{diarias,reembolsos,jetons,auxilios}/` |
| Spoke/action de suprimento | `apps/suprimentos/views/prestacao_contas/panels.py` e `actions.py` |
| Partial de devolução | `commons/templates/commons/partials/_cancelamento_devolucao.html` |
| Modelos (`CancelamentoProcessual`, `DevolucaoProcessual`) | `apps/pagamentos/domain_models/suporte.py` |
| Template spoke processo | `pagamentos/templates/pagamentos/cancelar_processo_spoke.html` |
