# Workflows configurados

Referência de todos os fluxos de estado executados pelo motor de workflow (`commons/workflow`):
para que serve cada um, como se liga aos demais e, gerados a partir dos arquivos YAML, o diagrama
de estados e as tabelas de estados, transições, papéis e painéis.

Funcionamento do motor e formato dos arquivos: [Motor de Workflow](../desenvolvedor/motor_workflow.md).
Termos: [Glossário do Workflow Configurável](../arquitetura/glossario_workflow.md).

!!! info "Trechos gerados"
    Os diagramas e as tabelas entre `<!-- workflow-doc:... -->` e `<!-- /workflow-doc -->` são
    gerados por `python manage.py workflow_documentar` a partir de `workflows/*.yaml` e dos overlays
    em `workflows/instalacoes/`. Não edite esses trechos à mão: altere o YAML e rode o comando. O
    teste `commons/workflow/tests/test_documentacao.py` falha se algum trecho ficar desatualizado
    ou se um workflow carregado não tiver referência aqui.

## Como ler os diagramas

- Cada caixa é um estado, pelo rótulo exibido nas telas. O código do estado está na tabela.
- `[*] →` aponta o estado inicial; "entrada direta" marca estados declarados com `entrada: true`,
  em que um registro pode nascer sem passar pelo inicial.
- Estados **selados** (pós-pagamento: dados financeiros só mudam por contingência) aparecem em
  amarelo; estados **finais**, com borda grossa e seta para `[*]`.
- Transição com mais de três origens parte de uma caixa tracejada ("Qualquer estado não final" ou
  "N estados"); a lista completa está na tabela de transições.
- O rótulo da seta é o rótulo da transição. "(automática)" indica transição que só o sistema
  executa, em geral disparada por um efeito de outro fluxo.

Nas tabelas, **Quem** é o papel exigido (resolvido para permissões e grupos na tabela de papéis);
**Condições e guardas** lista as condições `quando` (decidem se a transição aparece) e as guardas
(bloqueiam com mensagem). "Ligada por `X`" indica regra que só vale com a configuração `X` ativa na
instalação.

## Visão geral

<!-- workflow-doc:indice -->
| Workflow | Modelo(s) | Arquivo | Estados | Transições | Overlays |
|---|---|---|---|---|---|
| [`contingencia`](#contingencia) | `pagamentos.ContingenciaProcessual` | `workflows/contingencia.yaml` | 4 | 8 | — |
| [`demanda_entrada`](#demanda_entrada) | `demandas.Demanda` | `workflows/demanda_entrada.yaml` | 6 | 6 | — |
| [`pendencia`](#pendencia) | `pagamentos.PendenciaProcessual` | `workflows/pendencia.yaml` | 3 | 3 | — |
| [`prestacao_contas`](#prestacao_contas) | `verbas_indenizatorias.PrestacaoContasDiaria` | `workflows/prestacao_contas.yaml` | 3 | 3 | — |
| [`prestacao_suprimento`](#prestacao_suprimento) | `suprimentos.PrestacaoContasSuprimento` | `workflows/prestacao_suprimento.yaml` | 3 | 3 | — |
| [`processo_pagamento`](#processo_pagamento) | `pagamentos.Processo` | `workflows/processo_pagamento.yaml` | 12 | 18 | `creci_sc` |
| [`retencao_imposto`](#retencao_imposto) | `retencoes.RetencaoImposto` | `workflows/retencao_imposto.yaml` | 3 | 2 | — |
| [`suprimento_fundos`](#suprimento_fundos) | `suprimentos.SuprimentoDeFundos` | `workflows/suprimento_fundos.yaml` | 3 | 2 | — |
| [`valor_a_receber`](#valor_a_receber) | `valores_receber.ValorAReceber` | `workflows/valor_a_receber.yaml` | 6 | 8 | — |
| [`verba_indenizatoria`](#verba_indenizatoria) | `verbas_indenizatorias.Diaria`, `verbas_indenizatorias.ReembolsoCombustivel`, `verbas_indenizatorias.Jeton`, `verbas_indenizatorias.AuxilioRepresentacao` | `workflows/verba_indenizatoria.yaml` | 8 | 9 | — |
<!-- /workflow-doc -->

Ligações entre os fluxos:

```mermaid
flowchart TB
    DEM["demanda_entrada"] -->|aceita| PROC
    VERBA["verba_indenizatoria"] -->|agrupada ou vinculada| PROC
    SUP["suprimento_fundos"] -->|concessão| PROC
    RET["retencao_imposto"] -->|agrupada no recolhimento| PROC
    PROC["processo_pagamento"] -->|comprovante: verba PAGA| VERBA
    PROC -->|cancelado após pagamento| VAR["valor_a_receber"]
    PSUP["prestacao_suprimento"] -->|aprovada: encerra| SUP
    PSUP -->|saldo e glosas| VAR
    PCD["prestacao_contas"] -.->|aceita libera conferência| PROC
    SUP -.->|encerrado libera conferência| PROC
    RET -.->|recolhida libera conferência| PROC
    CONT["contingencia"] -->|aplicada: altera dados| PROC
    CONT -->|aplicada: altera dados| VERBA
    PEND["pendencia"] -.->|anotada no| PROC
```

Setas cheias: um fluxo cria registros ou dispara transições em outro. Setas tracejadas: uma
guarda de um fluxo espera o estado de outro.

---

<a id="processo_pagamento"></a>

## Processo de pagamento (`processo_pagamento`)

Esteira de todo pagamento, do cadastro ao arquivamento: empenho, liquidação (ateste das notas),
autorização do ordenador, lançamento bancário, baixa do comprovante, conferência, contabilização,
apreciação do Conselho Fiscal e arquivamento. Guia operacional por tela: [Pagamentos](pagamentos.md).

- **Entrada.** O processo nasce em `A EMPENHAR` ou, sem empenho prévio (extraorçamentário,
  agrupamento de verbas, recolhimento de impostos), direto em `A PAGAR - PENDENTE AUTORIZAÇÃO`
  (etiqueta `entrada_pagamento`).
- **Antes do pagamento.** Recusas e revogações voltam o processo para `A PAGAR - PENDENTE
  AUTORIZAÇÃO`; desfazer o lançamento volta para `A PAGAR - AUTORIZADO`. Autorizar congela o destino
  do pagamento (PIX, conta, código de barras), e o lançamento recusa destino diferente.
- **Pagamento.** `lancar` e `registrar_comprovante` recusam pagamento depois do vencimento e
  empenho posterior ao pagamento. A baixa leva as verbas vinculadas a `PAGA` e o comprovante ao
  recolhimento de impostos.
- **Depois do pagamento.** Os estados selados não aceitam mudança de dados financeiros fora de
  contingência. A conferência espera a prestação de contas do suprimento e das diárias e a
  confirmação do recolhimento de impostos. A contabilização gera os termos e registra o processo
  no sistema de processos (1Doc, quando configurado).
- **Cancelamento.** `cancelar` (operador) e `cancelar_por_vinculo` (cancelamento da última verba ou
  do suprimento) partem de qualquer estado não final. Depois do pagamento, o cancelamento exige a
  devolução, registrada como valor a receber já recebido ([Cancelamento](cancelamento.md)).
- **Etiquetas usadas pelo código:** `pre_autorizacao` (aceita vincular e desvincular verbas),
  `aceita_retencao_tardia`, `entrada_pagamento`; `autorizado`, `contabilizado` e `aprovado_conselho`
  definem as etapas que a contingência repassa (ordenador, contador, conselho).
- **CRECI-SC.** O overlay acrescenta a autorização conjunta: `autorizar` é a primeira assinatura e
  leva a `A PAGAR - AGUARDANDO 2ª ASSINATURA`; a segunda, por outro ordenador, conclui a
  autorização e regenera o termo com as duas assinaturas.

<!-- workflow-doc:referencia processo_pagamento -->
Arquivo `workflows/processo_pagamento.yaml` · versão 1 · modelo(s) `pagamentos.Processo`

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

**Estados**

| Estado (código) | Rótulo | Propriedades | Etiquetas | Painéis |
|---|---|---|---|---|
| `a_empenhar` | A EMPENHAR | inicial | `pre_autorizacao`, `aceita_retencao_tardia` | `a_empenhar` |
| `aguardando_liquidacao` | AGUARDANDO LIQUIDAÇÃO | — | `pre_autorizacao`, `aceita_retencao_tardia` | `liquidacoes` |
| `a_pagar_pendente_autorizacao` | A PAGAR - PENDENTE AUTORIZAÇÃO | entrada | `pre_autorizacao`, `aceita_retencao_tardia`, `entrada_pagamento` | `contas_a_pagar` |
| `a_pagar_enviado_autorizacao` | A PAGAR - ENVIADO PARA AUTORIZAÇÃO | bloqueio: somente_documentos | `pre_autorizacao` | `contas_a_pagar`, `autorizacao` |
| `a_pagar_autorizado` | A PAGAR - AUTORIZADO | bloqueio: somente_documentos | `autorizado` | `contas_a_pagar`, `lancamento_bancario` |
| `lancado_aguardando_comprovante` | LANÇADO - AGUARDANDO COMPROVANTE | bloqueio: somente_documentos | `autorizado` | `contas_a_pagar`, `lancamento_bancario`, `comprovantes` |
| `pago_em_conferencia` | PAGO - EM CONFERÊNCIA | selado, bloqueio: somente_documentos | `autorizado` | `conferencia` |
| `pago_a_contabilizar` | PAGO - A CONTABILIZAR | selado, bloqueio: formulario | `autorizado` | `contabilizacao` |
| `contabilizado_conselho` | CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL | selado, bloqueio: total | `autorizado`, `contabilizado` | `conselho` |
| `aprovado_pendente_arquivamento` | APROVADO - PENDENTE ARQUIVAMENTO | selado, bloqueio: total | `aprovado_conselho`, `autorizado`, `contabilizado` | `arquivamento` |
| `arquivado` | ARQUIVADO | final, selado, bloqueio: total | `aprovado_conselho`, `autorizado`, `contabilizado` | — |
| `cancelado_anulado` | CANCELADO / ANULADO | final, bloqueio: total | — | — |

**Transições**

| Transição (ação) | De → Para | Quem | Condições e guardas | Efeitos | Opções |
|---|---|---|---|---|---|
| `empenhar`<br>Empenhar | A EMPENHAR → AGUARDANDO LIQUIDAÇÃO | `operador_contas_a_pagar` | `documento_orcamentario_valido` | — | — |
| `converter_extraorcamentario`<br>Converter em extraorçamentário | A EMPENHAR → A PAGAR - PENDENTE AUTORIZAÇÃO | `operador_contas_a_pagar` | — | — | — |
| `avancar_para_pagamento`<br>Avançar para pagamento | AGUARDANDO LIQUIDAÇÃO → A PAGAR - PENDENTE AUTORIZAÇÃO | `operador_contas_a_pagar` | `notas_fiscais_aptas`, exceto se `campo_contem` (campo: tipo_pagamento.tipo_pagamento, texto: SUPRIMENTO) | — | — |
| `enviar_para_autorizacao`<br>Enviar para autorização | A PAGAR - PENDENTE AUTORIZAÇÃO → A PAGAR - ENVIADO PARA AUTORIZAÇÃO | `operador_contas_a_pagar` | `recolhimento_com_guia`<br>`valor_positivo` (campo: valor_liquido) | — | em lote |
| `autorizar`<br>Autorizar | A PAGAR - ENVIADO PARA AUTORIZAÇÃO → A PAGAR - AUTORIZADO | `ordenador_despesa` | `nao_alterou_o_registro`, ligada por `PAGAMENTOS_AUTORIZADOR_NAO_EDITOU_PROCESSO` | `congelar_destino_pagamento`<br>`gerar_termo_processo` (modelo: autorizacao, arquivo: Termo_Autorizacao_Proc_{id}.pdf, tipo_documento: TERMO DE AUTORIZAÇÃO DE PAGAMENTO) | em lote |
| `recusar_autorizacao`<br>Recusar autorização | A PAGAR - ENVIADO PARA AUTORIZAÇÃO → A PAGAR - PENDENTE AUTORIZAÇÃO | `ordenador_despesa` | — | — | justificativa |
| `revogar_autorizacao`<br>Revogar envio (nova autorização) | A PAGAR - AUTORIZADO → A PAGAR - PENDENTE AUTORIZAÇÃO | `operador_contas_a_pagar` | — | — | justificativa |
| `lancar`<br>Lançar | A PAGAR - AUTORIZADO → LANÇADO - AGUARDANDO COMPROVANTE | `operador_contas_a_pagar` | `pagamento_ate_o_vencimento` (data: hoje)<br>`destino_igual_ao_autorizado`<br>`empenho_ate_o_pagamento` (data: hoje) | — | em lote |
| `desfazer_lancamento`<br>Desfazer lançamento | LANÇADO - AGUARDANDO COMPROVANTE → A PAGAR - AUTORIZADO | `operador_contas_a_pagar` | — | — | — |
| `registrar_comprovante`<br>Registrar comprovante | LANÇADO - AGUARDANDO COMPROVANTE → PAGO - EM CONFERÊNCIA | `operador_contas_a_pagar` | `recolhimentos_impostos_completos` (comprovante: false)<br>`exige_documento_do_tipo` (tipo_documento: COMPROVANTE DE PAGAMENTO)<br>`comprovantes_somam_valor_liquido`, exceto se `campo_contem` (campo: tipo_pagamento.tipo_pagamento, texto: SUPRIMENTO)<br>`pagamento_ate_o_vencimento` (data: data_pagamento)<br>`empenho_ate_o_pagamento` (data: data_pagamento) | `comprovante_para_o_recolhimento`<br>`integrar_dominios_vinculados`<br>`pagar_verbas_vinculadas` | — |
| `conferir`<br>Conferir | PAGO - EM CONFERÊNCIA → PAGO - A CONTABILIZAR | `operador_contas_a_pagar` | `prestacao_suprimento_encerrada`<br>`prestacoes_das_diarias_aceitas`<br>`executor_diferente` (etapas: [lancar, registrar_comprovante]), ligada por `PAGAMENTOS_CONFERENTE_DIFERENTE_DE_QUEM_PAGOU`<br>`recolhimento_confirmado` | `integrar_dominios_vinculados`<br>`pagar_verbas_vinculadas` | em lote |
| `contabilizar`<br>Contabilizar | PAGO - A CONTABILIZAR → CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL | `contador` | — | `gerar_termo_processo` (modelo: contabilizacao, arquivo: Termo_Contabilizacao_Proc_{id}.pdf, tipo_documento: TERMO DE CONTABILIZAÇÃO)<br>`gerar_termo_processo` (modelo: auditoria, arquivo: Termo_Auditoria_Proc_{id}.pdf, tipo_documento: TERMO DE AUDITORIA)<br>`registrar_no_sistema_processos` | em lote |
| `recusar_contabilizacao`<br>Recusar contabilização | PAGO - A CONTABILIZAR → PAGO - EM CONFERÊNCIA | `contador` | — | `integrar_dominios_vinculados`<br>`pagar_verbas_vinculadas` | justificativa |
| `aprovar_conselho`<br>Aprovar (Conselho Fiscal) | CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL → APROVADO - PENDENTE ARQUIVAMENTO | `conselho_fiscal` | `analise_conselho_registrada` (situacoes: [sem_ressalvas, com_ressalva]), ligada por `CONSELHO_FISCAL_ANALISE_POR_RELATOR` | — | — |
| `recusar_conselho`<br>Recusar (Conselho Fiscal) | CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL → PAGO - A CONTABILIZAR | `conselho_fiscal` | `analise_conselho_registrada` (situacoes: [com_ressalva, diligencia]), ligada por `CONSELHO_FISCAL_ANALISE_POR_RELATOR` | `integrar_dominios_vinculados`<br>`pagar_verbas_vinculadas` | justificativa |
| `arquivar`<br>Arquivar | APROVADO - PENDENTE ARQUIVAMENTO → ARQUIVADO | `arquivista` | `registro_externo_confirmado`, ligada por `SISTEMA_PROCESSOS_EXIGE_REGISTRO_PARA_ARQUIVAR` | — | — |
| `cancelar`<br>Cancelar | qualquer estado não final → CANCELADO / ANULADO | `operador_contas_a_pagar` | — | `registrar_no_sistema_processos` (cancelado: true) | justificativa |
| `cancelar_por_vinculo`<br>Cancelar (verba ou suprimento cancelado) | qualquer estado não final → CANCELADO / ANULADO | `cancelamento_vinculado` | — | `registrar_no_sistema_processos` (cancelado: true) | justificativa |

**Papéis**

| Papel | Quem tem | Descrição |
|---|---|---|
| `operador_contas_a_pagar` | permissão `pagamentos.operador_contas_a_pagar` | Backoffice de contas a pagar (cadastro, empenho, pagamento, conferência). |
| `fiscal_contrato` | qualquer usuário autenticado (a tela filtra o registro) | Fiscal do contrato; o acesso por nota é decidido pela própria tela de liquidação. |
| `ordenador_despesa` | permissão `pagamentos.pode_autorizar_pagamento` | Ordenador(a) de despesa. |
| `contador` | permissão `pagamentos.pode_contabilizar` | Contabilidade. |
| `conselho_fiscal` | permissão `pagamentos.pode_auditar_conselho` | Conselho fiscal. |
| `cancelamento_vinculado` | permissão `verbas_indenizatorias.pode_gerenciar_diarias`, `verbas_indenizatorias.pode_gerenciar_reembolsos`, `verbas_indenizatorias.pode_gerenciar_jetons`, `verbas_indenizatorias.pode_gerenciar_auxilios`, `suprimentos.acesso_backoffice` | Quem cancela uma verba ou um suprimento; cancela também o processo que ficou sem itens. |
| `arquivista` | permissão `pagamentos.pode_arquivar` | Arquivo. |

**Painéis**

| Painel | Título | Estados | Papel | Tela (rota) |
|---|---|---|---|---|
| `a_empenhar` | Pagamentos A Empenhar | A EMPENHAR | `operador_contas_a_pagar` | `pagamentos:a_empenhar_list` |
| `liquidacoes` | Liquidações/Atestes | AGUARDANDO LIQUIDAÇÃO | `fiscal_contrato` | `pagamentos:liquidacoes_list` |
| `contas_a_pagar` | Contas a Pagar | A PAGAR - PENDENTE AUTORIZAÇÃO, A PAGAR - ENVIADO PARA AUTORIZAÇÃO, A PAGAR - AUTORIZADO, LANÇADO - AGUARDANDO COMPROVANTE | `operador_contas_a_pagar` | `pagamentos:contas_a_pagar_list` |
| `autorizacao` | Autorização de Pagamentos | A PAGAR - ENVIADO PARA AUTORIZAÇÃO | `ordenador_despesa` | `pagamentos:painel_autorizacao` |
| `lancamento_bancario` | Lançamento Bancário | A PAGAR - AUTORIZADO, LANÇADO - AGUARDANDO COMPROVANTE | `operador_contas_a_pagar` | `pagamentos:lancamento_bancario_list` (fora do menu) |
| `comprovantes` | Baixa de Comprovantes | LANÇADO - AGUARDANDO COMPROVANTE | `operador_contas_a_pagar` | `pagamentos:painel_comprovantes` (fora do menu) |
| `conferencia` | Painel de Conferência | PAGO - EM CONFERÊNCIA | `operador_contas_a_pagar` | `pagamentos:conferencia_list` |
| `contabilizacao` | Painel de Contabilização | PAGO - A CONTABILIZAR | `contador` | `pagamentos:contabilizacao_list` |
| `conselho` | Conselho Fiscal | CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL | `conselho_fiscal` | `pagamentos:conselho_list` |
| `arquivamento` | Arquivo Morto / Digital | APROVADO - PENDENTE ARQUIVAMENTO | `arquivista` | `pagamentos:arquivamento_list` |

**Instalação `creci_sc`** (versão 1+processo_pagamento.1, `workflows/instalacoes/creci_sc/`)

| Elemento | Mudança |
|---|---|
| estado `a_pagar_aguardando_segunda_assinatura` | acrescentado: A PAGAR - AGUARDANDO 2ª ASSINATURA |
| transição `autorizar` | destino passa a A PAGAR - AGUARDANDO 2ª ASSINATURA |
| transição `cancelar` | passa a partir também de A PAGAR - AGUARDANDO 2ª ASSINATURA |
| transição `cancelar_por_vinculo` | passa a partir também de A PAGAR - AGUARDANDO 2ª ASSINATURA |
| transição `segunda_assinatura` | acrescentada: A PAGAR - AGUARDANDO 2ª ASSINATURA → A PAGAR - AUTORIZADO (`ordenador_despesa`) |
| transição `recusar_segunda_assinatura` | acrescentada: A PAGAR - AGUARDANDO 2ª ASSINATURA → A PAGAR - PENDENTE AUTORIZAÇÃO (`ordenador_despesa`) |
| painel `contas_a_pagar` | alterado |
| painel `segunda_assinatura` | acrescentado: Autorização - 2ª Assinatura |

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

<a id="verba_indenizatoria"></a>

## Verbas indenizatórias (`verba_indenizatoria`)

Um único grafo para diária, reembolso de combustível, jeton e auxílio representação. Detalhes de
cadastro, PCD/SCD e cálculo: [Diárias](diarias.md).

- **Concessão.** Rascunho → solicitada → aprovada (pelo proponente, que não pode ser o
  beneficiário) → revisada pelo contas a pagar. A importação de diárias e a diária com solicitação
  já assinada nascem direto em `SOLICITADA` ou `APROVADA` (estados de entrada).
- **Pagamento.** A verba revisada é agrupada num processo novo ou vinculada a um existente
  (`ENVIADA PARA PAGAMENTO`); desvincular volta para `REVISADA`. `PAGA` é automática, disparada pelo
  processo quando registra o comprovante (`pagar_verbas_vinculadas`).
- **Diferenças por tipo** ficam em condições: jeton, reembolso e auxílio podem ser vinculados ao
  processo pelo próprio cadastro e passam a `PAGA` de qualquer estado anterior
  (`pagar_vinculo_direto`, condição `verba_nao_e_diaria`).
- **Reembolso de combustível** acompanha a diária: solicitar e autorizar a diária executam a mesma
  transição no reembolso (efeito `acompanhar_reembolsos_da_diaria`).
- `rejeitar` está no grafo, ainda sem tela.

<!-- workflow-doc:referencia verba_indenizatoria -->
Arquivo `workflows/verba_indenizatoria.yaml` · versão 1 · modelo(s) `verbas_indenizatorias.Diaria`, `verbas_indenizatorias.ReembolsoCombustivel`, `verbas_indenizatorias.Jeton`, `verbas_indenizatorias.AuxilioRepresentacao`

```mermaid
stateDiagram-v2
    state "RASCUNHO" as rascunho
    state "SOLICITADA" as solicitada
    state "APROVADA" as aprovada
    state "REVISADA" as revisada
    state "ENVIADA PARA PAGAMENTO" as enviada_pagamento
    state "PAGA" as paga
    state "REJEITADA" as rejeitada
    state "CANCELADO / ANULADO" as cancelado
    [*] --> rascunho
    [*] --> solicitada : entrada direta
    [*] --> aprovada : entrada direta
    rascunho --> solicitada : Solicitar autorização
    solicitada --> aprovada : Autorizar
    solicitada --> rejeitada : Rejeitar
    aprovada --> revisada : Aprovar revisão operacional
    revisada --> enviada_pagamento : Vincular a processo de pagamento
    enviada_pagamento --> revisada : Desvincular do processo
    enviada_pagamento --> paga : Marcar como paga (automática)
    state "4 estados" as origens_pagar_vinculo_direto
    origens_pagar_vinculo_direto --> paga : Marcar como paga (vínculo pelo cadastro) (automática)
    state "Qualquer estado não final" as origens_cancelar
    origens_cancelar --> cancelado : Cancelar
    rejeitada --> [*]
    cancelado --> [*]
    classDef selado fill:#fff3cd,stroke:#b58900
    classDef final fill:#e9ecef,stroke:#495057,stroke-width:2px
    classDef varias_origens fill:#ffffff,stroke:#6c757d,stroke-dasharray:4 3
    class rejeitada,cancelado final
    class origens_pagar_vinculo_direto,origens_cancelar varias_origens
```

**Estados**

| Estado (código) | Rótulo | Propriedades | Etiquetas | Painéis |
|---|---|---|---|---|
| `rascunho` | RASCUNHO | inicial | — | — |
| `solicitada` | SOLICITADA | entrada | — | — |
| `aprovada` | APROVADA | entrada | `autorizado` | — |
| `revisada` | REVISADA | — | `autorizado` | — |
| `enviada_pagamento` | ENVIADA PARA PAGAMENTO | — | `autorizado` | — |
| `paga` | PAGA | — | `autorizado` | — |
| `rejeitada` | REJEITADA | final | — | — |
| `cancelado` | CANCELADO / ANULADO | final | — | — |

**Transições**

| Transição (ação) | De → Para | Quem | Condições e guardas | Efeitos | Opções |
|---|---|---|---|---|---|
| `solicitar`<br>Solicitar autorização | RASCUNHO → SOLICITADA | `solicitante_verbas` | `documento_fora_da_jurisdicao`<br>`proponente_nao_e_beneficiario` | `definir_autorizada` (valor: false)<br>`acompanhar_reembolsos_da_diaria` (acao: solicitar, de: rascunho) | — |
| `autorizar`<br>Autorizar | SOLICITADA → APROVADA | `autorizador_verbas` | `proponente_nao_e_beneficiario` | `definir_autorizada` (valor: true)<br>`acompanhar_reembolsos_da_diaria` (acao: autorizar, de: solicitada) | — |
| `rejeitar`<br>Rejeitar | SOLICITADA → REJEITADA | `gestor_verbas` | — | — | justificativa |
| `revisar`<br>Aprovar revisão operacional | APROVADA → REVISADA | `revisor_verbas` | `verba_com_valor`<br>`documento_fora_da_jurisdicao` | — | — |
| `enviar_para_pagamento`<br>Vincular a processo de pagamento | REVISADA → ENVIADA PARA PAGAMENTO | `vinculador_verbas` | — | — | — |
| `retornar_para_revisada`<br>Desvincular do processo | ENVIADA PARA PAGAMENTO → REVISADA | `vinculador_verbas` | — | — | — |
| `pagar`<br>Marcar como paga | ENVIADA PARA PAGAMENTO → PAGA | sistema (automática) | — | — | — |
| `pagar_vinculo_direto`<br>Marcar como paga (vínculo pelo cadastro) | RASCUNHO, SOLICITADA, APROVADA, REVISADA → PAGA | sistema (automática) | quando `verba_nao_e_diaria` | — | — |
| `cancelar`<br>Cancelar | qualquer estado não final → CANCELADO / ANULADO | `backoffice_verbas` | — | — | justificativa |

**Papéis**

| Papel | Quem tem | Descrição |
|---|---|---|
| `gestor_verbas` | permissão `verbas_indenizatorias.pode_gerenciar_diarias`, `verbas_indenizatorias.pode_gerenciar_reembolsos`, `verbas_indenizatorias.pode_gerenciar_jetons`, `verbas_indenizatorias.pode_gerenciar_auxilios` | Gestão das verbas (rejeitar) pelo backoffice. As telas ainda exigem a permissão do tipo de verba; o papel reúne as quatro. |
| `solicitante_verbas` | qualquer usuário autenticado (a tela filtra o registro) | Envia a verba ao autorizador. Diária: qualquer funcionário (quem cadastrou, o beneficiário ou o backoffice; a tela confere o vínculo). Demais verbas: a tela exige a gestão do tipo de verba. |
| `autorizador_verbas` | permissão `verbas_indenizatorias.pode_autorizar_diarias`, `verbas_indenizatorias.pode_gerenciar_reembolsos`, `verbas_indenizatorias.pode_gerenciar_jetons`, `verbas_indenizatorias.pode_gerenciar_auxilios` | Autoriza a concessão. Diária: o proponente indicado, com pode_autorizar_diarias (a tela confere que é o proponente). Demais verbas: a gestão do tipo de verba. |
| `backoffice_verbas` | permissão `pagamentos.operador_contas_a_pagar` | Cancelamento da verba, em qualquer estado (contas a pagar). |
| `revisor_verbas` | permissão `pagamentos.operador_contas_a_pagar` | Revisão operacional da solicitação aprovada (contas a pagar). |
| `vinculador_verbas` | permissão `verbas_indenizatorias.pode_agrupar_verbas`, `pagamentos.operador_contas_a_pagar` | Agrupa verbas revisadas em processo e vincula ou desvincula diárias. |
| `ordenador_despesa` | assina como Presidente | Autoridade que autoriza a concessão; assina a PCD e a SCD. |
<!-- /workflow-doc -->

---

<a id="prestacao_contas"></a>

## Prestação de contas de diária (`prestacao_contas`)

Corre em paralelo à diária paga. O beneficiário (ou quem opera em nome dele) encerra a prestação;
a análise aceita ou devolve para correção. A conferência do processo que pagou a diária espera a
prestação aceita (guarda `prestacoes_das_diarias_aceitas`); o reembolso de combustível espera a
prestação da sua diária.

<!-- workflow-doc:referencia prestacao_contas -->
Arquivo `workflows/prestacao_contas.yaml` · versão 1 · modelo(s) `verbas_indenizatorias.PrestacaoContasDiaria`

```mermaid
stateDiagram-v2
    state "ABERTA" as aberta
    state "ENCERRADA" as encerrada
    state "ACEITA" as aceita
    [*] --> aberta
    aberta --> encerrada : Encerrar prestação
    encerrada --> aberta : Devolver para correção
    aberta --> aceita : Aceitar prestação
    encerrada --> aceita : Aceitar prestação
    aceita --> [*]
    classDef selado fill:#fff3cd,stroke:#b58900
    classDef final fill:#e9ecef,stroke:#495057,stroke-width:2px
    classDef varias_origens fill:#ffffff,stroke:#6c757d,stroke-dasharray:4 3
    class aceita final
```

**Estados**

| Estado (código) | Rótulo | Propriedades | Etiquetas | Painéis |
|---|---|---|---|---|
| `aberta` | ABERTA | inicial | — | — |
| `encerrada` | ENCERRADA | — | — | — |
| `aceita` | ACEITA | final | — | — |

**Transições**

| Transição (ação) | De → Para | Quem | Condições e guardas | Efeitos | Opções |
|---|---|---|---|---|---|
| `encerrar`<br>Encerrar prestação | ABERTA → ENCERRADA | `prestador` | — | — | — |
| `devolver_para_correcao`<br>Devolver para correção | ENCERRADA → ABERTA | `analista_prestacao` | — | — | justificativa |
| `aceitar`<br>Aceitar prestação | ABERTA, ENCERRADA → ACEITA | `analista_prestacao` | — | — | — |

**Papéis**

| Papel | Quem tem | Descrição |
|---|---|---|
| `prestador` | qualquer usuário autenticado (a tela filtra o registro) | Beneficiário da diária ou quem opera a prestação em nome dele. Não depende de grupo: a tela só deixa agir o usuário vinculado ao credor da diária ou quem tem permissão de operar, visualizar ou analisar prestações. |
| `analista_prestacao` | permissão `verbas_indenizatorias.analisar_prestacao_contas` | Analisa e aceita a prestação de contas. |
<!-- /workflow-doc -->

---

<a id="suprimento_fundos"></a>

## Suprimento de fundos (`suprimento_fundos`)

Adiantamento ao suprido (Lei 4.320, art. 68): o processo de pagamento é pago antes da aplicação dos
recursos, e a prestação de contas vem depois. Visão integrada com o processo e a prestação:
[Suprimento de Fundos](suprimento_fundos.md).

- `ABERTO` (etiqueta `aceita_despesas`): o suprido lança despesas.
- `encerrar` é automática, disparada pela aprovação da prestação (efeito `encerrar_suprimento`).
- `ENCERRADO` e `CANCELADO / ANULADO` têm a etiqueta `libera_conferencia`: o suprimento deixa de
  segurar a conferência do processo (guarda `prestacao_suprimento_encerrada`).
- Cancelar depois do pagamento exige a devolução (a tela coleta os dados).

<!-- workflow-doc:referencia suprimento_fundos -->
Arquivo `workflows/suprimento_fundos.yaml` · versão 1 · modelo(s) `suprimentos.SuprimentoDeFundos`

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

**Estados**

| Estado (código) | Rótulo | Propriedades | Etiquetas | Painéis |
|---|---|---|---|---|
| `aberto` | ABERTO | inicial | `aceita_despesas` | — |
| `encerrado` | ENCERRADO | — | `libera_conferencia` | — |
| `cancelado` | CANCELADO / ANULADO | final | `libera_conferencia` | — |

**Transições**

| Transição (ação) | De → Para | Quem | Condições e guardas | Efeitos | Opções |
|---|---|---|---|---|---|
| `encerrar`<br>Encerrar (prestação aprovada) | ABERTO → ENCERRADO | sistema (automática) | — | — | — |
| `cancelar`<br>Cancelar suprimento | ABERTO, ENCERRADO → CANCELADO / ANULADO | `concessor_suprimento` | — | — | justificativa |

**Papéis**

| Papel | Quem tem | Descrição |
|---|---|---|
| `concessor_suprimento` | permissão `suprimentos.pode_gerenciar_concessao_suprimento` | Contas a pagar: concede e cancela suprimentos. A concessão (cadastro) e o cancelamento exigem também o acesso ao backoffice de suprimentos na tela. |
<!-- /workflow-doc -->

---

<a id="prestacao_suprimento"></a>

## Prestação de contas do suprimento (`prestacao_suprimento`)

Fluxo próprio, separado da prestação de diárias para que o analista de diárias não aprove contas de
suprimento. O suprido lança as despesas e envia com o termo de fidedignidade; o revisor aprova ou
devolve para correção. Quem prestou as contas nunca aprova nem devolve (a tela e o serviço
conferem). Aprovar exige o processo do suprimento pago, registra o saldo devolvido e as glosas como
valores a receber, anexa a prestação ao processo e encerra o suprimento.

<!-- workflow-doc:referencia prestacao_suprimento -->
Arquivo `workflows/prestacao_suprimento.yaml` · versão 1 · modelo(s) `suprimentos.PrestacaoContasSuprimento`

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

**Estados**

| Estado (código) | Rótulo | Propriedades | Etiquetas | Painéis |
|---|---|---|---|---|
| `aberta` | ABERTA | inicial | `aceita_despesas` | — |
| `enviada` | AGUARDANDO REVISÃO | — | — | `revisao_prestacoes` |
| `encerrada` | ENCERRADA | final | — | — |

**Transições**

| Transição (ação) | De → Para | Quem | Condições e guardas | Efeitos | Opções |
|---|---|---|---|---|---|
| `enviar`<br>Enviar prestação | ABERTA → AGUARDANDO REVISÃO | `suprido` | `termo_fidedignidade_assinado`<br>`saldo_suprimento_comprovado` | — | — |
| `devolver_para_correcao`<br>Devolver para correção | AGUARDANDO REVISÃO → ABERTA | `revisor_prestacao_suprimento` | — | — | justificativa |
| `aprovar`<br>Aprovar e encerrar | AGUARDANDO REVISÃO → ENCERRADA | `revisor_prestacao_suprimento` | `processo_do_suprimento_pago`<br>`saldo_suprimento_comprovado` | `registrar_devolucao_saldo_suprimento`<br>`anexar_prestacao_ao_processo`<br>`encerrar_suprimento` | — |

**Papéis**

| Papel | Quem tem | Descrição |
|---|---|---|
| `suprido` | qualquer usuário autenticado (a tela filtra o registro) | Suprido; a tela confere o vínculo credor.usuario. |
| `revisor_prestacao_suprimento` | permissão `suprimentos.pode_gerir_prestacao_contas_suprimento` | Revisa a prestação de contas do suprimento (aprova ou devolve para correção). |

**Painéis**

| Painel | Título | Estados | Papel | Tela (rota) |
|---|---|---|---|---|
| `revisao_prestacoes` | Prestações de suprimento a revisar | AGUARDANDO REVISÃO | `revisor_prestacao_suprimento` | `suprimentos:revisar_prestacoes_list` (fora do menu) |
<!-- /workflow-doc -->

---

<a id="retencao_imposto"></a>

## Retenção de imposto (`retencao_imposto`)

Cada retenção lançada na nota fiscal nasce em `A RETER`, é agrupada no processo de recolhimento do
seu código de imposto × competência (um processo de IMPOSTOS por par) e fica `RECOLHIDA` quando o
recolhimento recebe guia e comprovante. A EFD-Reinf não depende do estado. Detalhes:
[Retenções](retencoes.md).

- Etiqueta `agrupavel`: a retenção ainda pode ser editada na nota e agrupada.
- Etiqueta `recolhida`: a retenção não segura a conferência do processo que reteve.
- Retenção de processo cancelado (encerrado sem pagamento) não é agrupada.

<!-- workflow-doc:referencia retencao_imposto -->
Arquivo `workflows/retencao_imposto.yaml` · versão 1 · modelo(s) `retencoes.RetencaoImposto`

```mermaid
stateDiagram-v2
    state "A RETER" as a_reter
    state "AGRUPADA" as agrupada
    state "RECOLHIDA" as recolhida
    [*] --> a_reter
    a_reter --> agrupada : Agrupar em processo de recolhimento
    agrupada --> recolhida : Registrar recolhimento (guia e comprovante)
    recolhida --> [*]
    classDef selado fill:#fff3cd,stroke:#b58900
    classDef final fill:#e9ecef,stroke:#495057,stroke-width:2px
    classDef varias_origens fill:#ffffff,stroke:#6c757d,stroke-dasharray:4 3
    class recolhida final
```

**Estados**

| Estado (código) | Rótulo | Propriedades | Etiquetas | Painéis |
|---|---|---|---|---|
| `a_reter` | A RETER | inicial | `agrupavel` | — |
| `agrupada` | AGRUPADA | — | — | — |
| `recolhida` | RECOLHIDA | final | `recolhida` | — |

**Transições**

| Transição (ação) | De → Para | Quem | Condições e guardas | Efeitos | Opções |
|---|---|---|---|---|---|
| `agrupar`<br>Agrupar em processo de recolhimento | A RETER → AGRUPADA | `agrupador_retencoes` | `vinculada_a_processo_de_recolhimento`<br>`processo_de_origem_nao_encerrado_sem_pagamento` | — | — |
| `registrar_recolhimento`<br>Registrar recolhimento (guia e comprovante) | AGRUPADA → RECOLHIDA | `registrador_recolhimento` | `guia_e_comprovante_do_recolhimento` | — | — |

**Papéis**

| Papel | Quem tem | Descrição |
|---|---|---|
| `agrupador_retencoes` | permissão `retencoes.pode_agrupar_retencoes` | Revisa as retenções lançadas e as agrupa em processos de recolhimento. |
| `registrador_recolhimento` | permissão `retencoes.pode_registrar_recolhimento` | Anexa guia e comprovante ao recolhimento (código × competência). |
<!-- /workflow-doc -->

---

<a id="valor_a_receber"></a>

## Valor a receber (`valor_a_receber`)

Fluxo único para todo dinheiro que volta ao conselho. Dois campos decidem o caminho:

- **Quem devolve:** credor ou servidor.
- **Natureza:**
    - *acerto regular* (saldo de suprimento, diária não utilizada, devolução em cancelamento após o
      pagamento, ajuste de credor): nasce direto em `A RECEBER`, em geral criado pelo fluxo de origem;
    - *irregularidade* (glosa, multa e juros por atraso, pagamento a maior ou indevido): nasce
      `EM APURAÇÃO`. O contraditório (notificação, prazo de defesa, decisão) é o caminho previsto;
      o gestor pode cobrar direto com justificativa (`dispensar_contraditorio`), salvo se a instalação
      o tornar obrigatório (`VALORES_RECEBER_CONTRADITORIO_OBRIGATORIO`).

Recebimentos podem ser parciais; quando a soma cobre o valor, o serviço dispara `quitar`
(automática). Restituição e reembolso (saídas de dinheiro) não entram neste fluxo. Ajustes de
valor, devedor ou natureza vão por contingência.

<!-- workflow-doc:referencia valor_a_receber -->
Arquivo `workflows/valor_a_receber.yaml` · versão 1 · modelo(s) `valores_receber.ValorAReceber`

```mermaid
stateDiagram-v2
    state "EM APURAÇÃO" as apurado
    state "AGUARDANDO DEFESA" as notificado
    state "DEFESA EM DECISÃO" as em_decisao
    state "A RECEBER" as a_receber
    state "RECEBIDO" as recebido
    state "CANCELADO" as cancelado
    [*] --> apurado
    [*] --> a_receber : entrada direta
    apurado --> notificado : Notificar o devedor (abre prazo de defesa)
    notificado --> em_decisao : Juntar a defesa apresentada
    apurado --> a_receber : Cobrar sem contraditório (justificar)
    notificado --> a_receber : Cobrar sem contraditório (justificar)
    notificado --> a_receber : Rejeitar a defesa e liberar a cobrança
    em_decisao --> a_receber : Rejeitar a defesa e liberar a cobrança
    em_decisao --> cancelado : Acolher a defesa (nada a cobrar)
    a_receber --> recebido : Quitado (recebimentos cobrem o valor) (automática)
    apurado --> cancelado : Cancelar (registrado por engano ou valor não devido)
    notificado --> cancelado : Cancelar (registrado por engano ou valor não devido)
    a_receber --> cancelado : Cancelar (registrado por engano ou valor não devido)
    apurado --> cancelado : Descartado pelo fluxo de origem (guia substituída sem encargos) (automática)
    recebido --> [*]
    cancelado --> [*]
    classDef selado fill:#fff3cd,stroke:#b58900
    classDef final fill:#e9ecef,stroke:#495057,stroke-width:2px
    classDef varias_origens fill:#ffffff,stroke:#6c757d,stroke-dasharray:4 3
    class recebido,cancelado final
```

**Estados**

| Estado (código) | Rótulo | Propriedades | Etiquetas | Painéis |
|---|---|---|---|---|
| `apurado` | EM APURAÇÃO | inicial | `editavel`, `em_aberto` | `valores_a_receber` |
| `notificado` | AGUARDANDO DEFESA | — | `em_aberto`, `contraditorio` | `valores_a_receber` |
| `em_decisao` | DEFESA EM DECISÃO | — | `em_aberto`, `contraditorio` | `valores_a_receber` |
| `a_receber` | A RECEBER | entrada | `aceita_recebimento`, `em_aberto` | `valores_a_receber` |
| `recebido` | RECEBIDO | final | — | — |
| `cancelado` | CANCELADO | final | — | — |

**Transições**

| Transição (ação) | De → Para | Quem | Condições e guardas | Efeitos | Opções |
|---|---|---|---|---|---|
| `notificar`<br>Notificar o devedor (abre prazo de defesa) | EM APURAÇÃO → AGUARDANDO DEFESA | `gestor_valores_a_receber` | `devedor_definido`<br>`notificacao_anexada` | — | — |
| `registrar_defesa`<br>Juntar a defesa apresentada | AGUARDANDO DEFESA → DEFESA EM DECISÃO | `gestor_valores_a_receber` | `defesa_anexada` | — | — |
| `dispensar_contraditorio`<br>Cobrar sem contraditório (justificar) | EM APURAÇÃO, AGUARDANDO DEFESA → A RECEBER | `gestor_valores_a_receber` | `devedor_definido`<br>`contraditorio_dispensavel` | — | justificativa |
| `rejeitar_defesa`<br>Rejeitar a defesa e liberar a cobrança | AGUARDANDO DEFESA, DEFESA EM DECISÃO → A RECEBER | `julgador_contraditorio` | `defesa_apresentada_ou_prazo_vencido` | — | justificativa |
| `acolher_defesa`<br>Acolher a defesa (nada a cobrar) | DEFESA EM DECISÃO → CANCELADO | `julgador_contraditorio` | — | — | justificativa |
| `quitar`<br>Quitado (recebimentos cobrem o valor) | A RECEBER → RECEBIDO | sistema (automática) | `recebimentos_cobrem_valor` | — | — |
| `cancelar`<br>Cancelar (registrado por engano ou valor não devido) | EM APURAÇÃO, AGUARDANDO DEFESA, A RECEBER → CANCELADO | `gestor_valores_a_receber` | `sem_recebimentos` | — | justificativa |
| `descartar`<br>Descartado pelo fluxo de origem (guia substituída sem encargos) | EM APURAÇÃO → CANCELADO | sistema (automática) | — | — | — |

**Papéis**

| Papel | Quem tem | Descrição |
|---|---|---|
| `gestor_valores_a_receber` | permissão `valores_receber.pode_gerir_valores_a_receber` | Registra valores a receber, notifica o devedor, junta a defesa e registra recebimentos. |
| `julgador_contraditorio` | permissão `valores_receber.pode_decidir_contraditorio` | Decide a defesa do devedor (acolhe e cancela, ou rejeita e libera a cobrança). |

**Painéis**

| Painel | Título | Estados | Papel | Tela (rota) |
|---|---|---|---|---|
| `valores_a_receber` | Valores a receber | qualquer estado não final | `gestor_valores_a_receber` | `valores_receber:lista` (fora do menu) |
<!-- /workflow-doc -->

---

<a id="demanda_entrada"></a>

## Demanda de entrada (`demanda_entrada`)

Caixa de entrada do setor: pedido de pagamento que chegou (nota com boleto, fatura, requerimento,
segunda via) e ainda não é processo. Termina aceito (vira processo novo ou é juntado a um
existente), devolvido ao remetente (a correção volta na mesma demanda) ou descartado. Demandas do
sistema de processos recebem o aviso de aceite, apenso ou devolução (efeito `avisar_origem`), e o
reenvio pelo sistema entra sozinho (`receber_reenvio`, automática). Detalhes:
[Caixa de Entrada](caixa_entrada.md).

<!-- workflow-doc:referencia demanda_entrada -->
Arquivo `workflows/demanda_entrada.yaml` · versão 1 · modelo(s) `demandas.Demanda`

```mermaid
stateDiagram-v2
    state "RECEBIDA" as recebida
    state "EM TRIAGEM" as em_triagem
    state "REENVIADA PELO REMETENTE" as reenviada
    state "DEVOLVIDA AO REMETENTE" as devolvida
    state "ACEITA" as aceita
    state "DESCARTADA" as descartada
    [*] --> recebida
    recebida --> em_triagem : Assumir a triagem
    reenviada --> em_triagem : Assumir a triagem
    recebida --> aceita : Aceitar
    em_triagem --> aceita : Aceitar
    reenviada --> aceita : Aceitar
    recebida --> devolvida : Devolver
    em_triagem --> devolvida : Devolver
    reenviada --> devolvida : Devolver
    devolvida --> reenviada : Registrar reenvio
    devolvida --> reenviada : Receber reenvio (automática)
    state "Qualquer estado não final" as origens_descartar
    origens_descartar --> descartada : Descartar
    aceita --> [*]
    descartada --> [*]
    classDef selado fill:#fff3cd,stroke:#b58900
    classDef final fill:#e9ecef,stroke:#495057,stroke-width:2px
    classDef varias_origens fill:#ffffff,stroke:#6c757d,stroke-dasharray:4 3
    class aceita,descartada final
    class origens_descartar varias_origens
```

**Estados**

| Estado (código) | Rótulo | Propriedades | Etiquetas | Painéis |
|---|---|---|---|---|
| `recebida` | RECEBIDA | inicial | `na_caixa`, `editavel` | `caixa_entrada` |
| `em_triagem` | EM TRIAGEM | — | `na_caixa`, `editavel` | `caixa_entrada` |
| `reenviada` | REENVIADA PELO REMETENTE | — | `na_caixa`, `editavel` | `caixa_entrada` |
| `devolvida` | DEVOLVIDA AO REMETENTE | — | — | — |
| `aceita` | ACEITA | final | — | — |
| `descartada` | DESCARTADA | final | — | — |

**Transições**

| Transição (ação) | De → Para | Quem | Condições e guardas | Efeitos | Opções |
|---|---|---|---|---|---|
| `assumir`<br>Assumir a triagem | RECEBIDA, REENVIADA PELO REMETENTE → EM TRIAGEM | `triagem` | — | — | — |
| `aceitar`<br>Aceitar | RECEBIDA, EM TRIAGEM, REENVIADA PELO REMETENTE → ACEITA | `triagem` | `demanda_com_processo` | `avisar_origem` | — |
| `devolver`<br>Devolver | RECEBIDA, EM TRIAGEM, REENVIADA PELO REMETENTE → DEVOLVIDA AO REMETENTE | `triagem` | — | `avisar_origem` | justificativa |
| `registrar_reenvio`<br>Registrar reenvio | DEVOLVIDA AO REMETENTE → REENVIADA PELO REMETENTE | `triagem` | — | — | — |
| `receber_reenvio`<br>Receber reenvio | DEVOLVIDA AO REMETENTE → REENVIADA PELO REMETENTE | sistema (automática) | — | — | — |
| `descartar`<br>Descartar | qualquer estado não final → DESCARTADA | `triagem` | — | — | justificativa |

**Papéis**

| Papel | Quem tem | Descrição |
|---|---|---|
| `triagem` | permissão `demandas.pode_triar_demandas` | Recebe, organiza, aceita (cria ou junta a processo), devolve ou descarta demandas. |

**Painéis**

| Painel | Título | Estados | Papel | Tela (rota) |
|---|---|---|---|---|
| `caixa_entrada` | Caixa de entrada | RECEBIDA, EM TRIAGEM, REENVIADA PELO REMETENTE | `triagem` | `demandas:caixa_entrada` (fora do menu) |
<!-- /workflow-doc -->

---

<a id="pendencia"></a>

## Pendência (`pendencia`)

Pendência anotada em um processo (documento faltando, ateste, dado a corrigir). Não bloqueia
tramitação: serve de lembrete e de filtro nos painéis. Nasce `A RESOLVER`; termina `RESOLVIDA`
(pelo operador ou, no caso da pendência de ateste, automaticamente quando todas as notas são
atestadas) ou `DISPENSADA`, com justificativa obrigatória. Detalhes: [Pagamentos](pagamentos.md)
(seção Pendências).

- Etiqueta `aberta`: a pendência conta nos painéis e no indicador do processo.

<!-- workflow-doc:referencia pendencia -->
Arquivo `workflows/pendencia.yaml` · versão 1 · modelo(s) `pagamentos.PendenciaProcessual`

```mermaid
stateDiagram-v2
    state "A RESOLVER" as a_resolver
    state "RESOLVIDA" as resolvida
    state "DISPENSADA" as dispensada
    [*] --> a_resolver
    a_resolver --> resolvida : Resolver
    a_resolver --> dispensada : Dispensar (justificar)
    a_resolver --> resolvida : Baixa automática (automática)
    resolvida --> [*]
    dispensada --> [*]
    classDef selado fill:#fff3cd,stroke:#b58900
    classDef final fill:#e9ecef,stroke:#495057,stroke-width:2px
    classDef varias_origens fill:#ffffff,stroke:#6c757d,stroke-dasharray:4 3
    class resolvida,dispensada final
```

**Estados**

| Estado (código) | Rótulo | Propriedades | Etiquetas | Painéis |
|---|---|---|---|---|
| `a_resolver` | A RESOLVER | inicial | `aberta` | `pendencias` |
| `resolvida` | RESOLVIDA | final | — | — |
| `dispensada` | DISPENSADA | final | — | — |

**Transições**

| Transição (ação) | De → Para | Quem | Condições e guardas | Efeitos | Opções |
|---|---|---|---|---|---|
| `resolver`<br>Resolver | A RESOLVER → RESOLVIDA | `gestor_pendencias` | — | — | em lote |
| `dispensar`<br>Dispensar (justificar) | A RESOLVER → DISPENSADA | `gestor_pendencias` | — | — | em lote, justificativa |
| `baixar`<br>Baixa automática | A RESOLVER → RESOLVIDA | sistema (automática) | — | — | — |

**Papéis**

| Papel | Quem tem | Descrição |
|---|---|---|
| `gestor_pendencias` | permissão `pagamentos.operador_contas_a_pagar` | Acompanha as pendências dos processos e as dá como resolvidas ou dispensadas. |

**Painéis**

| Painel | Título | Estados | Papel | Tela (rota) |
|---|---|---|---|---|
| `pendencias` | Pendências | A RESOLVER | `gestor_pendencias` | `pagamentos:pendencias_list` (fora do menu) |
<!-- /workflow-doc -->

---

<a id="contingencia"></a>

## Contingência (`contingencia`)

Alteração excepcional de dados de um processo ou de uma diária já em estado selado. Um único
modelo (`ContingenciaProcessual`) aponta para o alvo (processo ou diária). A cadeia de aprovação
repassa cada etapa que o alvo já percorreu, até a mais alta alcançada: supervisor sempre, ordenador
se o alvo tem a etiqueta `autorizado`, contador se tem `contabilizado`, conselho se tem
`aprovado_conselho`. As aprovações são autotransições de `EM ANÁLISE`, executadas na ordem da
cadeia (guarda `etapa_da_vez`). Concluída a cadeia, a contingência aplica os dados propostos e vai a
`APROVADA E APLICADA`, ou, se pedida a liberação de edição, a `EM CORREÇÃO`: o alvo fica editável
até `encerrar_correcao`. Detalhes: [Pagamentos](pagamentos.md) (seção Contingência).

- Etiqueta `ativa`: contingência ainda aberta (painéis, indicador no processo).
- Etiqueta `libera_edicao`: enquanto houver contingência nesse estado, o processo fica
  `em_contingencia` e aceita edição dos dados selados.
- Ligada por `CONTINGENCIA_APROVADOR_DIFERENTE_DO_SOLICITANTE`: quem solicitou não aprova a própria
  contingência (CRECI-SC: ligada).

<!-- workflow-doc:referencia contingencia -->
Arquivo `workflows/contingencia.yaml` · versão 1 · modelo(s) `pagamentos.ContingenciaProcessual`

```mermaid
stateDiagram-v2
    state "EM ANÁLISE" as em_analise
    state "APROVADA - EDIÇÃO LIBERADA" as em_correcao
    state "APROVADA E APLICADA" as aprovada
    state "REJEITADA" as rejeitada
    [*] --> em_analise
    em_analise --> rejeitada : Rejeitar
    em_analise --> aprovada : Aplicar a correção aprovada (automática)
    em_analise --> em_correcao : Aplicar a correção e liberar a edição do processo (automática)
    em_correcao --> aprovada : Encerrar a correção (volta a selar o processo)
    aprovada --> [*]
    rejeitada --> [*]
    classDef selado fill:#fff3cd,stroke:#b58900
    classDef final fill:#e9ecef,stroke:#495057,stroke-width:2px
    classDef varias_origens fill:#ffffff,stroke:#6c757d,stroke-dasharray:4 3
    class aprovada,rejeitada final
```

**Estados**

| Estado (código) | Rótulo | Propriedades | Etiquetas | Painéis |
|---|---|---|---|---|
| `em_analise` | EM ANÁLISE | inicial | `ativa` | `contingencias` |
| `em_correcao` | APROVADA - EDIÇÃO LIBERADA | — | `ativa`, `libera_edicao` | `contingencias` |
| `aprovada` | APROVADA E APLICADA | final | — | — |
| `rejeitada` | REJEITADA | final | — | — |

**Transições**

| Transição (ação) | De → Para | Quem | Condições e guardas | Efeitos | Opções |
|---|---|---|---|---|---|
| `aprovar_supervisor`<br>Aprovar (supervisão) | EM ANÁLISE → EM ANÁLISE | `supervisor_contingencia` | `etapa_da_vez` (etapa: aprovar_supervisor, etapas: [aprovar_supervisor, aprovar_ordenador, aprovar_contador, aprovar_conselho])<br>`aprovador_nao_e_solicitante`, ligada por `CONTINGENCIA_APROVADOR_DIFERENTE_DO_SOLICITANTE` | — | — |
| `aprovar_ordenador`<br>Aprovar (ordenador de despesa) | EM ANÁLISE → EM ANÁLISE | `ordenador_contingencia` | quando `alvo_alcancou` (etiqueta: autorizado)<br>`etapa_da_vez` (etapa: aprovar_ordenador, etapas: [aprovar_supervisor, aprovar_ordenador, aprovar_contador, aprovar_conselho])<br>`aprovador_nao_e_solicitante`, ligada por `CONTINGENCIA_APROVADOR_DIFERENTE_DO_SOLICITANTE` | — | — |
| `aprovar_contador`<br>Aprovar (contador) | EM ANÁLISE → EM ANÁLISE | `contador_contingencia` | quando `alvo_alcancou` (etiqueta: contabilizado)<br>`etapa_da_vez` (etapa: aprovar_contador, etapas: [aprovar_supervisor, aprovar_ordenador, aprovar_contador, aprovar_conselho])<br>`aprovador_nao_e_solicitante`, ligada por `CONTINGENCIA_APROVADOR_DIFERENTE_DO_SOLICITANTE` | — | — |
| `aprovar_conselho`<br>Aprovar (conselho fiscal) | EM ANÁLISE → EM ANÁLISE | `conselho_contingencia` | quando `alvo_alcancou` (etiqueta: aprovado_conselho)<br>`etapa_da_vez` (etapa: aprovar_conselho, etapas: [aprovar_supervisor, aprovar_ordenador, aprovar_contador, aprovar_conselho])<br>`aprovador_nao_e_solicitante`, ligada por `CONTINGENCIA_APROVADOR_DIFERENTE_DO_SOLICITANTE` | — | — |
| `rejeitar`<br>Rejeitar | EM ANÁLISE → REJEITADA | `analista_contingencia` | `usuario_da_etapa_da_vez` (etapas: [aprovar_supervisor, aprovar_ordenador, aprovar_contador, aprovar_conselho]) | — | justificativa |
| `concluir`<br>Aplicar a correção aprovada | EM ANÁLISE → APROVADA E APLICADA | sistema (automática) | quando `campo_igual` (campo: liberar_edicao, valor: false)<br>`etapas_concluidas` (etapas: [aprovar_supervisor, aprovar_ordenador, aprovar_contador, aprovar_conselho]) | `aplicar_contingencia` | — |
| `concluir_liberando_edicao`<br>Aplicar a correção e liberar a edição do processo | EM ANÁLISE → APROVADA - EDIÇÃO LIBERADA | sistema (automática) | quando `campo_igual` (campo: liberar_edicao, valor: true)<br>`etapas_concluidas` (etapas: [aprovar_supervisor, aprovar_ordenador, aprovar_contador, aprovar_conselho]) | `aplicar_contingencia` | — |
| `encerrar_correcao`<br>Encerrar a correção (volta a selar o processo) | APROVADA - EDIÇÃO LIBERADA → APROVADA E APLICADA | `solicitante_contingencia` | — | `sincronizar_processo_em_contingencia` | — |

**Papéis**

| Papel | Quem tem | Descrição |
|---|---|---|
| `solicitante_contingencia` | permissão `pagamentos.operador_contas_a_pagar` | Abre a contingência e, liberada a edição, faz a correção e a encerra. |
| `supervisor_contingencia` | permissão `pagamentos.pode_aprovar_contingencia_supervisor` | Primeira aprovação de toda contingência (supervisão/gerência). |
| `ordenador_contingencia` | permissão `pagamentos.pode_aprovar_contingencia_ordenador` | Aprova a contingência de registro já autorizado. |
| `contador_contingencia` | permissão `pagamentos.pode_revisar_contingencia_contadora` | Aprova a contingência de processo já contabilizado. |
| `conselho_contingencia` | permissão `pagamentos.pode_aprovar_contingencia_conselho` | Aprova a contingência de processo já aprovado pelo conselho fiscal. |
| `analista_contingencia` | permissão `pagamentos.pode_aprovar_contingencia_supervisor`, `pagamentos.pode_aprovar_contingencia_ordenador`, `pagamentos.pode_revisar_contingencia_contadora`, `pagamentos.pode_aprovar_contingencia_conselho` | Qualquer aprovador; rejeita a contingência na etapa que lhe cabe. |

**Painéis**

| Painel | Título | Estados | Papel | Tela (rota) |
|---|---|---|---|---|
| `contingencias` | Contingências | EM ANÁLISE, APROVADA - EDIÇÃO LIBERADA | `analista_contingencia` | `pagamentos:contingencias_list` (fora do menu) |
<!-- /workflow-doc -->

---

## Cancelamentos (registro)

O cancelamento executa as transições `cancelar` de cada workflow acima. O registro formal
(`CancelamentoProcessual`, com alvo genérico: processo, diária, reembolso, jeton, auxílio ou
suprimento) e a devolução são feitos pelo serviço `apps/pagamentos/services/cancelamentos.py`.
Detalhes: [Cancelamento](cancelamento.md).

---

## Catálogo de blocos

Guardas, condições e efeitos registrados no motor, com a descrição da própria função e as
transições que os usam (`workflow.transição`).

<!-- workflow-doc:catalogo -->
**Guardas**

| Nome | O que faz | Módulo | Usado em |
|---|---|---|---|
| `analise_conselho_registrada` | O relator registrou a análise do processo na reunião (ligada por configuração). | `apps.pagamentos.workflow_regras` | `processo_pagamento.aprovar_conselho`, `processo_pagamento.recusar_conselho` |
| `aprovador_nao_e_solicitante` | Quem abriu a contingência não a aprova (ligada por configuração). | `apps.pagamentos.contingencia_regras` | `contingencia.aprovar_conselho`, `contingencia.aprovar_contador`, `contingencia.aprovar_ordenador`, `contingencia.aprovar_supervisor` |
| `campo_preenchido` | O campo precisa ter valor. | `commons.workflow.guardas.campos` | — |
| `comprovantes_somam_valor_liquido` | Soma dos comprovantes de pagamento igual ao valor líquido. | `apps.pagamentos.workflow_regras` | `processo_pagamento.registrar_comprovante` |
| `contraditorio_dispensavel` | A instalação permite cobrar irregularidade sem contraditório (VALORES_RECEBER_CONTRADITORIO_OBRIGATORIO desligada). | `apps.valores_receber.workflow_regras` | `valor_a_receber.dispensar_contraditorio` |
| `defesa_anexada` | A defesa apresentada pelo devedor está anexada. | `apps.valores_receber.workflow_regras` | `valor_a_receber.registrar_defesa` |
| `defesa_apresentada_ou_prazo_vencido` | Há defesa juntada para decidir ou o prazo de defesa já venceu sem manifestação. | `apps.valores_receber.workflow_regras` | `valor_a_receber.rejeitar_defesa` |
| `demanda_com_processo` | A demanda está ligada ao processo que a atende (criado ou já existente). | `apps.demandas.workflow_regras` | `demanda_entrada.aceitar` |
| `destino_igual_ao_autorizado` | Destino do pagamento (PIX, conta, código de barras, credor) igual ao autorizado. | `apps.pagamentos.workflow_regras` | `processo_pagamento.lancar` |
| `devedor_definido` | O devedor (quem vai responder) está identificado. | `apps.valores_receber.workflow_regras` | `valor_a_receber.dispensar_contraditorio`, `valor_a_receber.notificar` |
| `documento_fora_da_jurisdicao` | Diária fora da jurisdição tem o documento de autorização que a instalação exige (setting VERBAS_DOCUMENTO_EXIGIDO_FORA_JURISDICAO; vazio = sem exigência). | `apps.verbas_indenizatorias.workflow_regras` | `verba_indenizatoria.revisar`, `verba_indenizatoria.solicitar` |
| `documento_orcamentario_valido` | Documento orçamentário anexado, existente, legível e não vazio. | `apps.pagamentos.workflow_regras` | `processo_pagamento.empenhar` |
| `empenho_ate_o_pagamento` | Empenho (data do SISCAC) não posterior ao pagamento (data informada ou hoje). | `apps.pagamentos.workflow_regras` | `processo_pagamento.lancar`, `processo_pagamento.registrar_comprovante` |
| `etapa_da_vez` | As aprovações seguem a ordem de ``etapas``; cada uma uma vez. | `apps.pagamentos.contingencia_regras` | `contingencia.aprovar_conselho`, `contingencia.aprovar_contador`, `contingencia.aprovar_ordenador`, `contingencia.aprovar_supervisor` |
| `etapas_concluidas` | Todas as aprovações aplicáveis à contingência foram registradas. | `apps.pagamentos.contingencia_regras` | `contingencia.concluir`, `contingencia.concluir_liberando_edicao` |
| `executor_diferente` | Quem executou certas etapas do registro não executa esta (ligada por configuração). | `apps.pagamentos.workflow_regras` | `processo_pagamento.conferir`, `processo_pagamento.segunda_assinatura` |
| `exige_documento_do_tipo` | Ao menos um documento anexado do tipo informado. | `apps.pagamentos.workflow_regras` | `processo_pagamento.registrar_comprovante` |
| `exige_relacao` | A relação precisa ter ao menos ``minimo`` itens. | `commons.workflow.guardas.relacoes` | — |
| `guia_e_comprovante_do_recolhimento` | O recolhimento do processo da retenção tem guia e comprovante anexados. | `apps.retencoes.workflow_regras` | `retencao_imposto.registrar_recolhimento` |
| `nao_alterou_o_registro` | Quem cadastrou ou editou o registro não executa esta etapa (ligada por configuração). | `apps.pagamentos.workflow_regras` | `processo_pagamento.autorizar`, `processo_pagamento.segunda_assinatura` |
| `notas_fiscais_aptas` | Ao menos um documento fiscal; todos atestados e com valores positivos. | `apps.pagamentos.workflow_regras` | `processo_pagamento.avancar_para_pagamento` |
| `notificacao_anexada` | A notificação ao devedor está anexada, com data e prazo de defesa. | `apps.valores_receber.workflow_regras` | `valor_a_receber.notificar` |
| `pagamento_ate_o_vencimento` | Pagamento (data informada ou hoje) não posterior ao vencimento. | `apps.pagamentos.workflow_regras` | `processo_pagamento.lancar`, `processo_pagamento.registrar_comprovante` |
| `prestacao_suprimento_encerrada` | Suprimento de fundos vinculado com a prestação de contas já aprovada. | `apps.pagamentos.workflow_regras` | `processo_pagamento.conferir` |
| `prestacoes_das_diarias_aceitas` | Diárias vinculadas (ou dos reembolsos vinculados) com a prestação de contas já aceita. | `apps.pagamentos.workflow_regras` | `processo_pagamento.conferir` |
| `processo_de_origem_nao_encerrado_sem_pagamento` | O processo que reteve não terminou sem pagamento (ex.: cancelado): só se recolhe imposto de pagamento feito ou a fazer. | `apps.retencoes.workflow_regras` | `retencao_imposto.agrupar` |
| `processo_do_suprimento_pago` | O processo de pagamento do suprimento já foi pago (estado selado). | `apps.suprimentos.workflow_regras` | `prestacao_suprimento.aprovar` |
| `proponente_nao_e_beneficiario` | Quem autoriza a diária não é o próprio beneficiário. | `apps.verbas_indenizatorias.workflow_regras` | `verba_indenizatoria.autorizar`, `verba_indenizatoria.solicitar` |
| `recebimentos_cobrem_valor` | A soma dos recebimentos cobre o valor a receber. | `apps.valores_receber.workflow_regras` | `valor_a_receber.quitar` |
| `recolhimento_com_guia` | Processo de recolhimento de impostos com a guia anexada. | `apps.pagamentos.workflow_regras` | `processo_pagamento.enviar_para_autorizacao` |
| `recolhimento_confirmado` | Recolhimento de impostos com o comprovante confirmado pelo operador de retenções. | `apps.pagamentos.workflow_regras` | `processo_pagamento.conferir` |
| `recolhimentos_impostos_completos` | Processo de impostos com relação, guia e comprovante por recolhimento. | `apps.pagamentos.workflow_regras` | `processo_pagamento.registrar_comprovante` |
| `registro_externo_confirmado` | Processo registrado e confirmado no sistema de processos. | `apps.pagamentos.workflow_regras` | `processo_pagamento.arquivar` |
| `saldo_suprimento_comprovado` | Com saldo remanescente, a prestação tem o comprovante de devolução do saldo anexado. | `apps.suprimentos.workflow_regras` | `prestacao_suprimento.aprovar`, `prestacao_suprimento.enviar` |
| `sem_recebimentos` | Nenhum recebimento registrado (quem já pagou não tem o débito cancelado). | `apps.valores_receber.workflow_regras` | `valor_a_receber.cancelar` |
| `soma_confere` | A soma de ``campo`` nos itens da relação precisa bater com o campo ``alvo`` do objeto. | `commons.workflow.guardas.relacoes` | — |
| `termo_fidedignidade_assinado` | O suprido aceitou o termo de fidedignidade da prestação. | `apps.suprimentos.workflow_regras` | `prestacao_suprimento.enviar` |
| `todos_verdadeiros` | Todos os itens da relação precisam ter ``campo`` verdadeiro. | `commons.workflow.guardas.relacoes` | — |
| `transicao_registrada` | Exige que as transições informadas tenham ocorrido desde a entrada no estado atual. | `commons.workflow.guardas.trilha` | — |
| `usuario_da_etapa_da_vez` | Quem age tem o papel da aprovação pendente (rejeição na sua etapa). | `apps.pagamentos.contingencia_regras` | `contingencia.rejeitar` |
| `valor_positivo` | O campo numérico precisa ser maior que zero. | `commons.workflow.guardas.campos` | `processo_pagamento.enviar_para_autorizacao` |
| `valores_positivos` | Em todos os itens da relação, os ``campos`` precisam ser maiores que zero. | `commons.workflow.guardas.relacoes` | — |
| `verba_com_valor` | A verba tem valor maior que zero. | `apps.verbas_indenizatorias.workflow_regras` | `verba_indenizatoria.revisar` |
| `vinculada_a_processo_de_recolhimento` | A retenção está vinculada ao processo de recolhimento do seu código × competência. | `apps.retencoes.workflow_regras` | `retencao_imposto.agrupar` |

**Condições**

| Nome | O que faz | Módulo | Usado em |
|---|---|---|---|
| `alvo_alcancou` | O registro corrigido (ou o processo dele) já está num estado com a etiqueta. | `apps.pagamentos.contingencia_regras` | `contingencia.aprovar_conselho`, `contingencia.aprovar_contador`, `contingencia.aprovar_ordenador` |
| `campo_contem` | Verdadeiro se o texto do campo contiver ``texto`` (sem diferenciar maiúsculas). | `commons.workflow.guardas.campos` | `processo_pagamento.avancar_para_pagamento`, `processo_pagamento.registrar_comprovante` |
| `campo_diferente` | Complemento de ``campo_igual``. | `commons.workflow.guardas.campos` | — |
| `campo_igual` | Verdadeiro se o campo for igual a ``valor``. | `commons.workflow.guardas.campos` | `contingencia.concluir`, `contingencia.concluir_liberando_edicao` |
| `campo_maior_que` | Verdadeiro se o campo numérico for maior que ``limite``. | `commons.workflow.guardas.campos` | — |
| `campo_menor_ou_igual` | Complemento de ``campo_maior_que`` (campo vazio conta como zero): permite desvio exclusivo. | `commons.workflow.guardas.campos` | — |
| `campo_nao_contem` | Complemento de ``campo_contem``. | `commons.workflow.guardas.campos` | — |
| `verba_e_diaria` | A verba é uma diária. | `apps.verbas_indenizatorias.workflow_regras` | — |
| `verba_nao_e_diaria` | A verba não é diária (jeton, reembolso ou auxílio). | `apps.verbas_indenizatorias.workflow_regras` | `verba_indenizatoria.pagar_vinculo_direto` |

**Efeitos**

| Nome | O que faz | Módulo | Usado em |
|---|---|---|---|
| `acompanhar_reembolsos_da_diaria` | A diária leva junto o pedido de reembolso de combustível: o reembolso que está em `de` executa a mesma ação. | `apps.verbas_indenizatorias.workflow_regras` | `verba_indenizatoria.autorizar`, `verba_indenizatoria.solicitar` |
| `anexar_prestacao_ao_processo` | Anexa ao processo do suprimento o relatório da prestação aprovada e o arquivo de cada despesa. | `apps.suprimentos.workflow_regras` | `prestacao_suprimento.aprovar` |
| `aplicar_contingencia` | Aplica ao registro corrigido os dados propostos na contingência. | `apps.pagamentos.contingencia_regras` | `contingencia.concluir`, `contingencia.concluir_liberando_edicao` |
| `avisar_origem` | Demanda do sistema de processos: enfileira o aviso de aceite, apenso ou devolução. | `apps.demandas.workflow_regras` | `demanda_entrada.aceitar`, `demanda_entrada.devolver` |
| `comprovante_para_o_recolhimento` | Liga o comprovante da baixa ao recolhimento de impostos do processo. | `apps.pagamentos.workflow_regras` | `processo_pagamento.registrar_comprovante` |
| `congelar_destino_pagamento` | Grava o destino do pagamento (PIX, conta, código de barras) autorizado. | `apps.pagamentos.workflow_regras` | `processo_pagamento.autorizar` |
| `definir_autorizada` | Grava o indicador 'autorizada' da verba, quando o modelo o tem. | `apps.verbas_indenizatorias.workflow_regras` | `verba_indenizatoria.autorizar`, `verba_indenizatoria.solicitar` |
| `encerrar_suprimento` | Prestação aprovada: o suprimento passa a encerrado (transição automática). | `apps.suprimentos.workflow_regras` | `prestacao_suprimento.aprovar` |
| `gerar_termo_processo` | Gera o PDF do termo e o anexa ao processo (sem duplicar; ``substituir`` troca o termo já gerado). | `apps.pagamentos.workflow_regras` | `processo_pagamento.autorizar`, `processo_pagamento.contabilizar`, `processo_pagamento.segunda_assinatura` |
| `integrar_dominios_vinculados` | Documentos e status de verbas/suprimentos vinculados ao processo. | `apps.pagamentos.workflow_regras` | `processo_pagamento.conferir`, `processo_pagamento.recusar_conselho`, `processo_pagamento.recusar_contabilizacao`, `processo_pagamento.registrar_comprovante` |
| `pagar_verbas_vinculadas` | Processo pago: as verbas indenizatórias vinculadas passam a PAGA (transição automática). | `apps.verbas_indenizatorias.workflow_regras` | `processo_pagamento.conferir`, `processo_pagamento.recusar_conselho`, `processo_pagamento.recusar_contabilizacao`, `processo_pagamento.registrar_comprovante` |
| `registrar_devolucao_saldo_suprimento` | Registra nos valores a receber (já recebidos) o saldo devolvido e as glosas, com os comprovantes da prestação. | `apps.suprimentos.workflow_regras` | `prestacao_suprimento.aprovar` |
| `registrar_no_sistema_processos` | Enfileira o registro do processo no sistema de processos (ou o complemento, se já registrado). | `apps.pagamentos.workflow_regras` | `processo_pagamento.cancelar`, `processo_pagamento.cancelar_por_vinculo`, `processo_pagamento.contabilizar` |
| `sincronizar_processo_em_contingencia` | Atualiza a liberação de edição do processo afetado. | `apps.pagamentos.contingencia_regras` | `contingencia.encerrar_correcao` |
<!-- /workflow-doc -->
