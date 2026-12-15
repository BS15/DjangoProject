# Fluxo: Pagamentos

Este documento descreve a esteira completa de um [processo de pagamento](/negocio/glossario_conselho.md#processo) no GeCap, da criação até o arquivamento: filas operacionais, transições de estado e pontos de controle ([guardas](../arquitetura/glossario_workflow.md#guarda), antes chamadas *turnpikes*).

!!! tip "Atalho para operação diária"
    Se você atua como **Operador de Contas a Pagar**, use primeiro o guia de interface orientado por tela e ação: [Pagamentos (Operador Contas a Pagar)](pagamentos_operador_contas_pagar.md).

---

## 1. Estados e transições

Os estados, as transições, quem executa cada uma e as regras que bloqueiam o avanço estão em
`workflows/processo_pagamento.yaml`, executado pelo [motor de workflow](../desenvolvedor/motor_workflow.md).
O diagrama abaixo é gerado desse arquivo; as tabelas completas (guardas, efeitos, papéis e painéis)
estão em [Workflows configurados](workflows.md#processo_pagamento). Em Python, `EstadoProcesso`
(`apps/pagamentos/domain_models/processos.py`) é só o catálogo tipado dos códigos, mantido igual ao
YAML por `tests/integridade/test_workflow_processo.py`; nenhuma regra depende dele.

<!-- workflow-doc:diagrama processo_pagamento -->
```mermaid
stateDiagram-v2
    state "A EMPENHAR" as a_empenhar
    state "AGUARDANDO LIQUIDAÇÃO" as aguardando_liquidacao
    state "A PAGAR - PENDENTE AUTORIZAÇÃO" as a_pagar_pendente_autorizacao
    state "A PAGAR - ENVIADO PARA AUTORIZAÇÃO" as a_pagar_enviado_autorizacao
    state "A PAGAR - AUTORIZADO" as a_pagar_autorizado
    state "LANÇADO - AGUARDANDO COMPROVANTE" as lancado_aguardando_comprovante
    state "PAGO - EM CONFERÊNCIA" as pago_em_conferencia
    state "PAGO - A CONTABILIZAR" as pago_a_contabilizar
    state "CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL" as contabilizado_conselho
    state "APROVADO - PENDENTE ARQUIVAMENTO" as aprovado_pendente_arquivamento
    state "ARQUIVADO" as arquivado
    state "CANCELADO / ANULADO" as cancelado_anulado
    [*] --> a_empenhar
    [*] --> a_pagar_pendente_autorizacao : entrada direta
    a_empenhar --> aguardando_liquidacao : Empenhar
    a_empenhar --> a_pagar_pendente_autorizacao : Converter em extraorçamentário
    aguardando_liquidacao --> a_pagar_pendente_autorizacao : Avançar para pagamento
    a_pagar_pendente_autorizacao --> a_pagar_enviado_autorizacao : Enviar para autorização
    a_pagar_enviado_autorizacao --> a_pagar_autorizado : Autorizar
    a_pagar_enviado_autorizacao --> a_pagar_pendente_autorizacao : Recusar autorização
    a_pagar_autorizado --> a_pagar_pendente_autorizacao : Revogar envio (nova autorização)
    a_pagar_autorizado --> lancado_aguardando_comprovante : Lançar
    lancado_aguardando_comprovante --> a_pagar_autorizado : Desfazer lançamento
    lancado_aguardando_comprovante --> pago_em_conferencia : Registrar comprovante
    pago_em_conferencia --> pago_a_contabilizar : Conferir
    pago_a_contabilizar --> contabilizado_conselho : Contabilizar
    pago_a_contabilizar --> pago_em_conferencia : Recusar contabilização
    contabilizado_conselho --> aprovado_pendente_arquivamento : Aprovar (Conselho Fiscal)
    contabilizado_conselho --> pago_a_contabilizar : Recusar (Conselho Fiscal)
    aprovado_pendente_arquivamento --> arquivado : Arquivar
    state "Qualquer estado não final" as origens_cancelar
    origens_cancelar --> cancelado_anulado : Cancelar
    state "Qualquer estado não final" as origens_cancelar_por_vinculo
    origens_cancelar_por_vinculo --> cancelado_anulado : Cancelar (verba ou suprimento cancelado)
    arquivado --> [*]
    cancelado_anulado --> [*]
    classDef selado fill:#fff3cd,stroke:#b58900
    classDef final fill:#e9ecef,stroke:#495057,stroke-width:2px
    classDef varias_origens fill:#ffffff,stroke:#6c757d,stroke-dasharray:4 3
    class pago_em_conferencia,pago_a_contabilizar,contabilizado_conselho,aprovado_pendente_arquivamento selado
    class arquivado,cancelado_anulado final
    class origens_cancelar,origens_cancelar_por_vinculo varias_origens
```
<!-- /workflow-doc -->

Caminho principal: `A EMPENHAR → AGUARDANDO LIQUIDAÇÃO → A PAGAR - PENDENTE AUTORIZAÇÃO → A PAGAR -
ENVIADO PARA AUTORIZAÇÃO → A PAGAR - AUTORIZADO → LANÇADO - AGUARDANDO COMPROVANTE → PAGO - EM
CONFERÊNCIA → PAGO - A CONTABILIZAR → CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL →
APROVADO - PENDENTE ARQUIVAMENTO → ARQUIVADO`. Processo sem empenho (extraorçamentário, agrupamento
de verbas, recolhimento de impostos) nasce em `A PAGAR - PENDENTE AUTORIZAÇÃO`.

### Autorização conjunta (CRECI-SC)

Na instalação CRECI-SC (`WORKFLOW_OVERLAY_DIR=workflows/instalacoes/creci_sc`), o pagamento é
autorizado por dois ordenadores distintos (Presidente e Diretor(a) Tesoureiro(a), em qualquer
ordem). A primeira assinatura leva a `A PAGAR - AGUARDANDO 2ª ASSINATURA`; a segunda, por outra
pessoa, conclui a autorização e regenera o termo com as duas assinaturas.

<!-- workflow-doc:diagrama processo_pagamento@creci_sc -->
```mermaid
stateDiagram-v2
    state "A EMPENHAR" as a_empenhar
    state "AGUARDANDO LIQUIDAÇÃO" as aguardando_liquidacao
    state "A PAGAR - PENDENTE AUTORIZAÇÃO" as a_pagar_pendente_autorizacao
    state "A PAGAR - ENVIADO PARA AUTORIZAÇÃO" as a_pagar_enviado_autorizacao
    state "A PAGAR - AUTORIZADO" as a_pagar_autorizado
    state "LANÇADO - AGUARDANDO COMPROVANTE" as lancado_aguardando_comprovante
    state "PAGO - EM CONFERÊNCIA" as pago_em_conferencia
    state "PAGO - A CONTABILIZAR" as pago_a_contabilizar
    state "CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL" as contabilizado_conselho
    state "APROVADO - PENDENTE ARQUIVAMENTO" as aprovado_pendente_arquivamento
    state "ARQUIVADO" as arquivado
    state "CANCELADO / ANULADO" as cancelado_anulado
    state "A PAGAR - AGUARDANDO 2ª ASSINATURA" as a_pagar_aguardando_segunda_assinatura
    [*] --> a_empenhar
    [*] --> a_pagar_pendente_autorizacao : entrada direta
    a_empenhar --> aguardando_liquidacao : Empenhar
    a_empenhar --> a_pagar_pendente_autorizacao : Converter em extraorçamentário
    aguardando_liquidacao --> a_pagar_pendente_autorizacao : Avançar para pagamento
    a_pagar_pendente_autorizacao --> a_pagar_enviado_autorizacao : Enviar para autorização
    a_pagar_enviado_autorizacao --> a_pagar_aguardando_segunda_assinatura : Autorizar
    a_pagar_enviado_autorizacao --> a_pagar_pendente_autorizacao : Recusar autorização
    a_pagar_autorizado --> a_pagar_pendente_autorizacao : Revogar envio (nova autorização)
    a_pagar_autorizado --> lancado_aguardando_comprovante : Lançar
    lancado_aguardando_comprovante --> a_pagar_autorizado : Desfazer lançamento
    lancado_aguardando_comprovante --> pago_em_conferencia : Registrar comprovante
    pago_em_conferencia --> pago_a_contabilizar : Conferir
    pago_a_contabilizar --> contabilizado_conselho : Contabilizar
    pago_a_contabilizar --> pago_em_conferencia : Recusar contabilização
    contabilizado_conselho --> aprovado_pendente_arquivamento : Aprovar (Conselho Fiscal)
    contabilizado_conselho --> pago_a_contabilizar : Recusar (Conselho Fiscal)
    aprovado_pendente_arquivamento --> arquivado : Arquivar
    a_pagar_aguardando_segunda_assinatura --> a_pagar_autorizado : Autorizar (2ª assinatura)
    a_pagar_aguardando_segunda_assinatura --> a_pagar_pendente_autorizacao : Recusar autorização
    state "Qualquer estado não final" as origens_cancelar
    origens_cancelar --> cancelado_anulado : Cancelar
    state "Qualquer estado não final" as origens_cancelar_por_vinculo
    origens_cancelar_por_vinculo --> cancelado_anulado : Cancelar (verba ou suprimento cancelado)
    arquivado --> [*]
    cancelado_anulado --> [*]
    classDef selado fill:#fff3cd,stroke:#b58900
    classDef final fill:#e9ecef,stroke:#495057,stroke-width:2px
    classDef varias_origens fill:#ffffff,stroke:#6c757d,stroke-dasharray:4 3
    class pago_em_conferencia,pago_a_contabilizar,contabilizado_conselho,aprovado_pendente_arquivamento selado
    class arquivado,cancelado_anulado final
    class origens_cancelar,origens_cancelar_por_vinculo varias_origens
```
<!-- /workflow-doc -->

---

## 2. Retornos de etapa

Desvios que devolvem o processo a uma etapa anterior, sem cancelamento:

| Transição | De → Para | Quem |
|---|---|---|
| Recusar autorização | `A PAGAR - ENVIADO PARA AUTORIZAÇÃO` → `A PAGAR - PENDENTE AUTORIZAÇÃO` | Ordenador, com justificativa (pendência registrada) |
| Recusar autorização (CRECI-SC) | `A PAGAR - AGUARDANDO 2ª ASSINATURA` → `A PAGAR - PENDENTE AUTORIZAÇÃO` | Segundo ordenador, com justificativa |
| Revogar envio (nova autorização) | `A PAGAR - AUTORIZADO` → `A PAGAR - PENDENTE AUTORIZAÇÃO` | Contas a pagar, com justificativa: autorizar é permissão para pagar, não obrigação |
| Desfazer lançamento | `LANÇADO - AGUARDANDO COMPROVANTE` → `A PAGAR - AUTORIZADO` | Contas a pagar |
| Recusar contabilização | `PAGO - A CONTABILIZAR` → `PAGO - EM CONFERÊNCIA` | Contador, com justificativa |
| Recusar (Conselho Fiscal) | `CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL` → `PAGO - A CONTABILIZAR` | Conselho Fiscal, com justificativa |

---

## 3. [Cancelamento](/negocio/glossario_conselho.md#cancelamento)

Transição `cancelar`, do operador, com justificativa, a partir de qualquer estado não final. A
transição `cancelar_por_vinculo` faz o mesmo quando o cancelamento da última verba (ou do
suprimento) deixa o processo sem itens. Especificação completa: [Fluxo de Cancelamento](cancelamento.md).

---

## 4. [Devolução](/negocio/glossario_conselho.md#devolucao) no cancelamento após o pagamento

Com o processo em estado selado (pago ou posterior), o cancelamento exige os dados da devolução
(valor, data e comprovante). Na mesma transação, a devolução é registrada como
[valor a receber](workflows.md#valor_a_receber) já recebido (acerto regular), com o comprovante
como recebimento (`DevolucaoProcessual`).

---

## 5. [Contingência](/negocio/glossario_conselho.md#contingencia)

Correção formal de um registro fora do fluxo normal (dados do processo, de uma diária, de um valor a
receber), com justificativa, trilha e aprovações. Definição: `workflows/contingencia.yaml`; código:
`apps/pagamentos/contingencias.py`. O registro corrigido (`alvo`) permanece no seu estado enquanto a
contingência tramita.

**Cadeia de aprovação.** A correção passa de novo por todas as instâncias que o registro já passou, na
mesma ordem do fluxo dele, até a mais alta alcançada. A supervisão aprova sempre; as demais entram
conforme a etiqueta do estado do registro (ou do processo dele):

| Etiqueta alcançada | Etapa | Permissão |
|--------------------|-------|-----------|
| (sempre) | Supervisão | `pode_aprovar_contingencia_supervisor` |
| `autorizado` | Ordenador de despesa | `pode_aprovar_contingencia_ordenador` |
| `contabilizado` | Contador | `pode_revisar_contingencia_contadora` |
| `aprovado_conselho` | Conselho fiscal | `pode_aprovar_contingencia_conselho` |

```mermaid
stateDiagram-v2
    direction TB
    [*] --> em_analise : aberta (contas a pagar)
    em_analise --> em_analise : aprovar_* (etapa da vez, com parecer)
    em_analise --> rejeitada : rejeitar (aprovador da etapa da vez, com parecer)
    em_analise --> aprovada : concluir (automática, cadeia completa; aplica os dados)
    em_analise --> em_correcao : concluir_liberando_edicao (automática; aplica e libera o processo)
    em_correcao --> aprovada : encerrar_correcao (sela de novo)
    aprovada --> [*]
    rejeitada --> [*]
```

- A ordem das etapas é imposta (guarda `etapa_da_vez`); cada aprovação fica na trilha do motor com
  usuário, data e parecer. A cadeia é reavaliada a cada aprovação: se o registro avançar enquanto a
  contingência tramita, a nova instância entra.
- A conclusão (aplicação dos `dados_propostos`) roda na mesma transação da última aprovação: se a
  aplicação for recusada (ex.: valor líquido ≠ soma dos comprovantes), nada é gravado e a etapa continua
  pendente.
- **Liberação de edição**: a contingência pode pedir que o processo seja liberado para correção nas
  telas normais (notas, retenções, documentos). O processo só fica editável depois da cadeia completa
  (`em_correcao`) e volta a ser selado quando a correção é encerrada. Enquanto a contingência tramita,
  nada fica liberado.
- **Segregação** (configurável): com `CONTINGENCIA_APROVADOR_DIFERENTE_DO_SOLICITANTE=True`, quem abriu a
  contingência não a aprova em nenhuma etapa. CRECI-SC: ligada.
- Alvos corrigíveis: processo (`apps/pagamentos/views/helpers/contingencias.py`) e diária
  (`apps/verbas_indenizatorias/services/contingencia.py`). Outro tipo entra com
  `contingencias.registrar_aplicador`.
- Valores monetários e datas propostos são gravados como texto em `dados_propostos` (JSON), com os
  valores da abertura em `dados_anteriores`, e convertidos de volta na aplicação.

---

## 6. Criação do processo

**View:** `add_process_view` / **Action:** `add_process_action`  
**Permissão:** `pagamentos.operador_contas_a_pagar`

- O operador preenche a capa: credor, tipo e forma de pagamento, vencimento, dados de empenho.
- Os tipos **VERBAS INDENIZATÓRIAS** e **SUPRIMENTO DE FUNDOS** são reservados: só os módulos de origem
  (agrupamento de verbas, suprimentos) criam processos desses tipos. A capa não os oferece, salvo ao próprio
  processo que já é daquele tipo, então um processo de contas não pode ser convertido em processo de verbas.
- Valores bruto/líquido **não** são campos da capa: derivam dos documentos fiscais e retenções
  (gestão fiscal) e são exibidos como "—" enquanto não apurados. A data de pagamento é definida
  ao vincular o comprovante (`vincular_comprovantes_action`).
- `A PAGAR - PENDENTE AUTORIZAÇÃO` → `A PAGAR - ENVIADO PARA AUTORIZAÇÃO` exige valor líquido > 0.
- O campo `trigger_a_empenhar` define o estado em que o processo nasce:
  - Com trigger ✓ → `A EMPENHAR`
  - Sem trigger → `A PAGAR - PENDENTE AUTORIZAÇÃO`
- Processo criado via `_salvar_processo_completo` dentro de transação atômica.

---

## 7. Hub do processo

**View:** `process_detail_view` (GET) — rota `pagamentos:process_detail`  
**Template:** `pagamentos/process_detail.html`  
**Permissão:** `pagamentos.pode_visualizar_processos_pagamento`

O Hub é o **Command Center somente-leitura** único do processo. Consolida indicadores
(documentos, notas fiscais não atestadas, pendências abertas) e tabelas paginadas de
documentos, pendências, notas fiscais/liquidações e retenções.

Os cartões de spoke são exibidos conforme a permissão do usuário e o `bloqueio` do estado do processo
(regras em `regras_edicao_processo`):

| Spoke | Exige | Oculto quando |
| --- | --- | --- |
| Capa, Pendências, Liquidações e retenções | `pode_editar_processos_pagamento` | estado com bloqueio `total` ou `somente_documentos`, ou processo de Verbas |
| Documentos | `pode_editar_processos_pagamento` | estado com bloqueio `total` ou processo de Verbas |
| Editar no módulo de Verbas | `pode_editar_processos_pagamento` | processo não é de Verbas Indenizatórias |
| Informar Contingência | `operador_contas_a_pagar` | — |
| Cancelar Processo | `operador_contas_a_pagar` | processo já cancelado/anulado |

A rota legada `pagamentos:processo_edit_detail` (`processo/<pk>/editar/`) apenas redireciona
para o Hub, mantendo a exigência de `pode_editar_processos_pagamento`.

---

## 8. Etapa de empenho

**View:** `a_empenhar_view`  
**Permissão:** `pagamentos.operador_contas_a_pagar`

- Lista os processos dos estados do painel `a_empenhar` (`A EMPENHAR`) com filtros e ordenação.
- O operador registra o empenho (número, data, valor) via importação de PDF SISCAC ou manualmente.
- Turnpike de saída: exige **Documento Orçamentário** (exceto extra-orçamentários).
- Transição: `A EMPENHAR → AGUARDANDO LIQUIDAÇÃO`.

---

## 9. Liquidação e ateste

**View:** `painel_liquidacoes_view`  
**Permissão:** acesso contextual — backoffice (`pagamentos.operador_contas_a_pagar`) vê e atesta todas as NFs; o Fiscal de Contrato designado na liquidação vê e atesta somente as suas.

- O Fiscal de Contrato visualiza somente suas NFs; o backoffice vê todas.
- Spoke `documentos_fiscais_view`: associa documento à nota fiscal, informa dados da NF e registra retenções.
- `alternar_ateste_nota_action` (POST `/liquidacoes/atestar/<pk>/`, botão "Atestar"/"Revogar ateste" no painel): alterna `nota.atestada`; abre a pendência de ateste de liquidação ou dá baixa automática nela quando todas as notas estão atestadas. Bloqueado após o pagamento; nota sem fiscal designado só é atestada pelo backoffice.
- Transição: `AGUARDANDO LIQUIDAÇÃO → A PAGAR - PENDENTE AUTORIZAÇÃO` (botão "Avançar para pagamento" no hub `process_detail`, para o backoffice → `avancar_para_pagamento_action`; o turnpike recusa se houver nota não atestada).
- Turnpike: todas as NFs do processo devem estar atestadas e valores devem ser consistentes.

---

## 10. Contas a pagar e envio para autorização

**View:** `contas_a_pagar`  
**Permissão:** `pagamentos.operador_contas_a_pagar`

- Fila com filtros facetados (data, forma de pagamento, status, conta).
- Colunas anotadas: `has_pendencias`, `has_retencoes`.
- Ação de envio em lote: `A PAGAR - PENDENTE AUTORIZAÇÃO → A PAGAR - ENVIADO PARA AUTORIZAÇÃO`.

---

## 11. Autorização

**View:** `painel_autorizacao_view`  
**Permissão:** `pagamentos.pode_autorizar_pagamento`

Duas filas simultâneas: pendentes de autorização e já autorizados.

- **Autorizar em lote** (caixas de seleção + "Autorizar selecionados" → `autorizar_pagamento_action`): `A PAGAR - ENVIADO PARA AUTORIZAÇÃO → A PAGAR - AUTORIZADO`.
- **Recusar** (botão por processo, modal com tipo e descrição da pendência → `recusar_autorizacao_action`): devolve para `A PAGAR - PENDENTE AUTORIZAÇÃO` com pendência registrada.
- Autorizar congela o destino do pagamento (PIX, conta, código de barras); o lançamento recusa
  destino diferente do autorizado. O contas a pagar pode revogar a autorização (`revogar_autorizacao`)
  e reenviar o processo.
- CRECI-SC: a tela de autorização registra a primeira assinatura; a segunda, por outro ordenador,
  fica no painel "Autorização - 2ª Assinatura" (tela genérica de painel). Ver §1.

---

## 12. Lançamento bancário

**Views:** `lancamento_bancario` / `marcar_como_lancado_action`  
**Permissão:** `pagamentos.operador_contas_a_pagar`

1. Operador seleciona processos autorizados → IDs armazenados em **sessão** (`processos_lancamento`).
2. Painel exibe dois grupos: *a pagar* e *já lançados*, com totais consolidados por forma de pagamento.
3. Cada processo exibe instruções de pagamento conforme forma (código de barras, PIX, TED, remessa).
   Para boletos, o botão **Extrair código de barras** (`extrair_codigos_barras_lancamento_action`)
   lê a linha digitável de todos os documentos BOLETO BANCÁRIO do processo; vale só para processos
   da rodada em `A PAGAR - AUTORIZADO`. A extração não fica mais na tela de documentos do processo.
4. Marcar como lançado: `A PAGAR - AUTORIZADO → LANÇADO - AGUARDANDO COMPROVANTE`.
5. Desfazer lançamento retorna para `A PAGAR - AUTORIZADO`.

---

## 13. Upload de comprovantes

**View:** `painel_comprovantes_view` / **Action:** `vincular_comprovantes_action` (JSON API)  
**Permissão:** `pagamentos.operador_contas_a_pagar`

1. Operador faz upload dos arquivos de comprovante (via interface interativa).
2. Para cada comprovante, sistema cria:
   - `DocumentoProcesso` (tipo "Comprovante de Pagamento", ordem 99).
   - `ComprovanteDePagamento` com metadados (credor, valor pago, data, número).
3. Processo avança para `PAGO - EM CONFERÊNCIA`.
4. `data_pagamento` do processo é atualizado.
5. Retenções com `codigo.regra_competencia == "pagamento"` têm sua competência recalculada.

> Detalhes técnicos do fatiamento do PDF, extração de dados, sugestão de credor e critérios de vinculação: [Processamento de Comprovantes de Pagamento](../desenvolvedor/processamento_comprovantes_pagamento.md).

---

## 14. Conferência

**Views:** `painel_conferencia_view` / `conferencia_processo_view`  
**Permissão:** `pagamentos.operador_contas_a_pagar`

- Fila de processos `PAGO - EM CONFERÊNCIA` com filtros: com pendência, com retenção, ambos, sem pendências.
- Revisão detalhada em fila de sessão (`conferencia_queue`).
- Aprovação ("Confirmar e Avançar" → `aprovar_conferencia_action`): `PAGO - EM CONFERÊNCIA → PAGO - A CONTABILIZAR`.

!!! note "Telas de revisão (conferência, contabilização, conselho)"
    A tela de revisão só navega pela fila (anterior, próximo, sair). Os botões de decisão postam nas
    actions da etapa (`aprovar_*_action`/`recusar_*_action`), que conferem a etapa do processo sob
    lock; com `fila=1` a action abre o próximo processo da fila ou, no fim, volta ao painel. A recusa
    abre um modal com o tipo e a descrição da pendência. Ajustes de documentos são feitos no hub do
    processo (spoke de documentos), não na tela de revisão.

---

## 15. Contabilização

**Views:** `painel_contabilizacao_view` / `contabilizacao_processo_view`  
**Permissão:** `pagamentos.pode_contabilizar`

- Revisão em fila de sessão (`contabilizacao_queue`).
- Aprovação (`aprovar_contabilizacao_action`): `PAGO - A CONTABILIZAR → CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL`.
- Recusa (`recusar_contabilizacao_action`, com pendência): devolve para `PAGO - EM CONFERÊNCIA`.

---

## 16. Conselho fiscal

**Views:** `painel_conselho_view` / `analise_reuniao_view` / `conselho_processo_view`  
**Permissão:** `pagamentos.pode_auditar_conselho`

1. Criação de `ReuniaoConselho` (número, trimestre, data).
2. Montagem de pauta (`montar_pauta_reuniao_detail` → `montar_pauta_reuniao_action`): associar processos `CONTABILIZADO...` à reunião.
3. Iniciar análise coloca reunião em status `EM_ANALISE` e abre fila de sessão (`conselho_queue`).
4. Aprovação (`aprovar_conselho_action`): `CONTABILIZADO... → APROVADO - PENDENTE ARQUIVAMENTO`.
5. Recusa (`recusar_conselho_action`, com pendência): devolve para `PAGO - A CONTABILIZAR`. Ao fim da fila volta à análise da reunião.
6. Processo somente aceito se vinculado a reunião ativa.
7. Vários conselheiros (membros com mandato, pauta do período, distribuição com impedimento, análise por relator, regra dos 100%): ver [Conselho Fiscal](conselho_fiscal.md).

---

## 17. Arquivamento

**Views:** `painel_arquivamento_view` / `arquivar_processo_view` (ficha) / `arquivar_processo_action` (botão "Arquivar Definitivamente" da ficha)  
**Permissão:** `pagamentos.pode_arquivar`

- Exibe pendentes (`APROVADO - PENDENTE ARQUIVAMENTO`) e histórico com filtro.
- Arquivamento definitivo: `_executar_arquivamento_definitivo` → `ARQUIVADO`.
- Guard: processo sem documentos gera `ArquivamentoSemDocumentosError`.

---

## 18. Cancelamento e devolução

**View (spoke):** `cancelar_processo_spoke_view`  
**Action:** `cancelar_processo_action`  
**Permissão:** `pagamentos.operador_contas_a_pagar`  
**Serviço:** `registrar_cancelamento_processo` (`apps/pagamentos/services/cancelamentos.py`)

- O botão "Cancelar Processo" é exibido no hub `process_detail` para processos que ainda não estão cancelados.
- Justificativa é sempre obrigatória.
- **Quando o processo está em estado selado (pago ou posterior)**, o operador deve também informar os dados da devolução (valor, data e comprovante). A devolução é registrada como valor a receber já recebido, na mesma transação do cancelamento.
- Estado final: `CANCELADO / ANULADO`. O `CancelamentoProcessual` é gravado como trilha formal.

Consulte o [Fluxo de Cancelamento](cancelamento.md) para a especificação completa.

---

## Pendências

Definição `workflows/pendencia.yaml`; código `apps/pagamentos/pendencias.py`. A pendência informa e não
bloqueia nenhuma etapa. Nasce `A RESOLVER` (aberta à mão, por uma recusa ou pelo sistema) e termina
`RESOLVIDA` ou `DISPENSADA` (com justificativa). Não é apagada: a trilha mostra quem abriu, resolveu ou
dispensou. A pendência de ateste de liquidação recebe baixa automática quando todas as notas do processo
estão atestadas.

## Cancelamentos (registro)

`CancelamentoProcessual` aponta para o objeto cancelado por vínculo genérico (`alvo`: processo, verba,
suprimento) e guarda o processo afetado. A transição `cancelar` do workflow do alvo fica na trilha do motor.

## 19. Contingência

Ver §5. Definição `workflows/contingencia.yaml`; serviço `apps/pagamentos/contingencias.py`; painel único
`pagamentos:contingencias_list` para processos e diárias.

---

## Referências de código

| Área | Localização |
|-------|------------|
| Criação / hub | `apps/pagamentos/views/pre_payment/cadastro/` |
| Empenho | `apps/pagamentos/views/pre_payment/empenho/` |
| Liquidação | `apps/pagamentos/views/pre_payment/liquidacoes/` |
| Contas a pagar / autorização | `apps/pagamentos/views/payment/` |
| Comprovantes | `apps/pagamentos/views/payment/comprovantes/` |
| Conferência | `apps/pagamentos/views/post_payment/conferencia/` |
| Contabilização | `apps/pagamentos/views/post_payment/contabilizacao/` |
| Conselho | `apps/pagamentos/views/post_payment/conselho/` e `reunioes/` |
| Arquivamento | `apps/pagamentos/views/post_payment/arquivamento/` |
| **Cancelamento** | **`apps/pagamentos/views/support/cancelamento/`** |
| **Serviço de cancelamento** | **`apps/pagamentos/services/cancelamentos.py`** |
| Helpers de lote / fila | `apps/pagamentos/views/helpers/payment_builders.py` |
| Fluxo (estados, transições, regras) | `workflows/processo_pagamento.yaml`, `apps/pagamentos/workflow_regras.py`, `apps/pagamentos/fluxo.py` |
| Domínio | `apps/pagamentos/domain_models/processos.py` |
