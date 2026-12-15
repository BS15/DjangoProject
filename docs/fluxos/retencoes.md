# Fluxo: Retenções de Impostos

Este documento descreve o fluxo canônico de [retenções de impostos](/negocio/glossario_conselho.md#retencao-de-imposto) no GeCap: criação dentro da gestão de [nota fiscal](/negocio/glossario_conselho.md#nota-fiscal), revisão e agrupamento confirmado para recolhimento, e validações de [turnpike](/negocio/glossario_conselho.md#turnpike) no avanço da esteira de pagamento.

---

## Diagrama de workflow (visão macro)

<!-- workflow-doc:diagrama retencao_imposto -->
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
<!-- /workflow-doc -->

A retenção nasce em `A RETER` ao salvar a nota fiscal (`salvar_nota_fiscal_action`); `agrupar` é
executada por `agrupar_retencoes_action` (um processo de recolhimento por código × competência) e
`registrar_recolhimento` por `anexar_documentos_retencoes_action` (guia e comprovante). Tabelas
completas: [Workflows configurados](workflows.md#retencao_imposto).

**Motor de workflow:** `RetencaoImposto` é `ObjetoComWorkflow` com a definição
`workflows/retencao_imposto.yaml` (rótulos `A RETER`, `AGRUPADA`, `RECOLHIDA`). O estado só muda
pelo motor, com trilha em `TransicaoRegistro`. O código chama as ações `agrupar` e
`registrar_recolhimento` e consulta as etiquetas `agrupavel` (pode ser agrupada) e `recolhida` (não
segura a conferência do processo que reteve), nunca os códigos de estado (`apps/retencoes/fluxo.py`).
Guardas: `vinculada_a_processo_de_recolhimento`, `processo_de_origem_nao_encerrado_sem_pagamento`
e `guia_e_comprovante_do_recolhimento`
(`apps/retencoes/workflow_regras.py`). Acesso às ações: permissão Django de sempre **ou** o papel do
YAML (`apps/retencoes/views/acesso.py`). Uma etapa a mais no YAML (ex.: conferência da guia pelo
controle interno) não quebra as telas (`tests/workflow_alternativo/test_configurabilidade_retencao.py`).

**Regra de recolhimento:** cada **código de imposto em cada competência** tem exatamente um
recolhimento — relação + guia + comprovante — pago por **um único processo** de IMPOSTOS
(`DocumentoPagamentoImposto`, exibido como "Recolhimento de Imposto"; `UniqueConstraint`
em código × competência). Os arquivos são `DocumentoProcesso` do processo de recolhimento; o
recolhimento apenas aponta para eles.

---

## Perfis e permissões

O módulo usa permissões por ação (`Meta.permissions` de `RetencaoImposto`), provisionadas pelo
`setup_headstart`. O perfil operacional é o grupo **`OPERADOR(A) DE RETENÇÕES`**.

| Ação | Permissão | Perfis |
|---|---|---|
| Consultar o painel de retenções | `retencoes.pode_visualizar_retencoes` | Operador de retenções; supervisor de contas a pagar, contador(a) e conselheiro(a) fiscal (leitura) |
| Revisar e agrupar retenções | `retencoes.pode_agrupar_retencoes` | Operador de retenções |
| Anexar guia e comprovante do recolhimento | `retencoes.pode_registrar_recolhimento` | Operador de retenções |
| Painel EFD-Reinf e geração de lotes | `retencoes.pode_gerar_reinf` | Operador de retenções |
| Transmissão da EFD-Reinf | `retencoes.pode_transmitir_reinf` | Contador(a) |

O registro das linhas de retenção na nota fiscal (§1) faz parte da liquidação do processo do
fornecedor e continua sob `pagamentos.pode_editar_processos_pagamento`.

---

## 1. Origem da retenção (spoke fiscal do processo)

**Entradas principais** (todas exigem `pagamentos.pode_editar_processos_pagamento`)

| Rota | URL | Função |
|---|---|---|
| `pagamentos:processo_fiscais_detail` | GET `/pagamentos/processo/<pk>/editar/fiscais/` | Tela "Liquidações e retenções" do processo |
| `pagamentos:toggle_documento_fiscal_action` | POST `/pagamentos/processo/<processo_pk>/fiscais/documento/<documento_pk>/alternar/action/` | Marca/desmarca um documento do processo como nota fiscal |
| `pagamentos:salvar_nota_fiscal_action` | POST (JSON) `/pagamentos/processo/<processo_pk>/fiscais/nota/<nota_pk>/salvar/action/` | Grava dados da nota, retenções e pendência de ateste |

**Fluxo:**

1. No hub do processo (`editar_processo`), o operador acessa a spoke **Liquidações e retenções**.
2. Qualquer documento do processo (não só boletos) pode ser marcado como fiscal, criando a
   entrada `DocumentoFiscal` vinculada a ele. Desmarcar apaga a nota e suas retenções.
3. A nota fiscal é salva via JSON: emitente, série, número, emissão, valor bruto, fiscal do
   contrato, código de serviço INSS, rendimento isento/imune (tipo e descrição) e as linhas de imposto.

**Validações do salvamento** (HTTP 400 com `message`, nada é gravado):

- número, data de emissão (`AAAA-MM-DD`) e valor bruto > 0 obrigatórios;
- emitente, fiscal do contrato, código de imposto e beneficiário precisam existir;
- cada linha de retenção precisa de código e valor; valores e bases não podem ser negativos;
- o total retido não pode ultrapassar o valor bruto da nota;
- rendimento isento/imune exige o tipo de isenção (01, 02, 03 ou 99).

**Regras de `_salvar_retencoes`:**

- Atualiza retenções existentes **in-place** (ordenadas por `id`), preservando ids e histórico.
- Cria novas linhas quando o payload contém mais itens que os já persistidos; linhas totalmente em branco são ignoradas.
- Remove linhas excedentes quando o payload diminui.
- Retenção nova entra no estado inicial do workflow (`A RETER`); atualizações preservam o estado vigente.
- Recalcula a **competência** de todas as retenções da nota (regra do código: emissão ou pagamento).
- Recalcula `nota.valor_liquido` e sincroniza totais do processo fiscal.
- Retenções **já agrupadas** em processo de recolhimento não podem ser alteradas nem removidas
  (HTTP 409); a nota que as contém também não pode ser desmarcada.

!!! warning "Domain seal de pós-pagamento"
    `_status_bloqueia_gestao_fiscal` bloqueia mutações fiscais quando o processo já está em estágios pós-pagamento (`PAGO - EM CONFERÊNCIA` em diante), exceto em [contingência](/negocio/glossario_conselho.md#contingencia) ativa.

---

## 2. Painel de retenções (hub operacional fiscal)

**View:** `painel_impostos_view` — GET `/retencoes/impostos/`  
**Permissão:** `retencoes.pode_visualizar_retencoes`

Quatro visões selecionáveis via `?visao=`:

| Visão | Dataset principal | Filterset |
|-------|------------------|-----------|
| `individual` (padrão) | `RetencaoImposto` | `RetencaoIndividualFilter` |
| `nf` | `DocumentoFiscal` | `RetencaoNotaFilter` |
| `processo` | `Processo` | `RetencaoProcessoFilter` |
| `recolhimento` | `DocumentoPagamentoImposto` | — (uma linha por código × competência, com processo, status, total e situação de relação/guia/comprovante; botão **"Anexar guia e comprovante"** com `pode_registrar_recolhimento`) |

Na visão `individual` o painel resolve e anota em cada objeto:

- **`fonte_retentora_nome`** — beneficiário direto ou, se ausente, emitente da NF; fallback `"NOME NAO INFORMADO"`.
- **`documentacao_completa`** — `True` quando a retenção está agrupada e o recolhimento do seu par (código, competência) tem relação, guia e comprovante.
- **Situação** — status da retenção: `A RETER`, `AGRUPADA` ou `RECOLHIDA`.

O agrupamento é iniciado a partir desta visão: o operador marca checkboxes e clica em **"Agrupar Selecionados para Guia"**, que envia os IDs para `preparar_revisao_agrupamento_action`.

---

## 3. Revisão antes do agrupamento

O fluxo de agrupamento é composto por duas etapas consecutivas para garantir que o operador revise o que será criado antes de gerar o processo.

### 3.1 Etapa 1 — Preparar revisão (POST)

**Action:** `preparar_revisao_agrupamento_action`  
**URL:** `POST /retencoes/impostos/preparar-revisao/action/`  
**Permissão:** `retencoes.pode_agrupar_retencoes`

Recebe os `retencao_ids` do formulário do painel. Valida que ao menos um ID foi enviado e redireciona para a página de revisão com os IDs como query param:

```
GET /retencoes/impostos/revisar-agrupamento/?ids=1,2,3
```

!!! note "Transferência de estado stateless"
    Os IDs trafegam via query param no GET de revisão e via `<input type="hidden" name="retencao_ids">` no POST de confirmação. Nenhuma sessão de servidor é utilizada.

### 3.2 Etapa 2 — Página de revisão (GET)

**View:** `revisar_agrupamento_retencoes_view`  
**URL:** `GET /retencoes/impostos/revisar-agrupamento/?ids=1,2,3`  
**Template:** `fiscal/revisar_agrupamento_retencoes.html`  
**Permissão:** `retencoes.pode_agrupar_retencoes`

A view:

1. Valida e parseia os IDs da query string.
2. Filtra apenas retenções **elegíveis** (`processo_pagamento__isnull=True`).
3. Avisa se algum ID da seleção original já estava agrupado ou não existe.
4. Redireciona de volta ao painel se nenhuma retenção elegível for encontrada.
5. Calcula e passa ao template:
   - `qtd` — quantidade de retenções elegíveis;
   - `total_base` — soma de `rendimento_tributavel`;
   - `total_valor` — soma de `valor` (total a recolher).

O template exibe:

- Três cards totalizadores (Qtd. Retenções / Base de Cálculo Total / Total a Recolher).
- Tabela detalhada com competência, credor/fonte retentora, NF, código de receita, base de cálculo e valor retido — com linha de rodapé totalizadora.
- Barra de ação fixa no rodapé com botões **"Voltar e reeditar seleção"** e **"Confirmar e Gerar Processo de Recolhimento"**.

---

## 4. Confirmação e criação do processo de recolhimento

**Action:** `agrupar_retencoes_action`  
**URL:** `POST /retencoes/impostos/agrupar/action/`  
**Permissão:** `retencoes.pode_agrupar_retencoes`

Executado somente após confirmação explícita na página de revisão.

**Competência em curso (aviso, não bloqueio):** se algum par (código, competência) tem competência no mês
corrente, a revisão lista o aviso e exige a marcação "Estou ciente" (`confirmar_avisos`). Sem ela, a action volta
para a revisão sem agrupar. Com ela, o agrupamento segue e o aviso fica gravado como `AvisoReconhecido`
(`retencao_competencia_em_curso`) em cada processo de recolhimento criado ou atualizado. Motivo: notas do mesmo
mês que chegarem depois de o recolhimento seguir para autorização ficam fora dele (retenção tardia).

Dentro de `transaction.atomic()` com `select_for_update`, o serviço
`agrupar_retencoes_em_recolhimentos` (em `apps/retencoes/services/impostos.py`):

1. Filtra novamente as retenções elegíveis (`processo_pagamento__isnull=True`), garantindo idempotência.
2. Separa a seleção em **blocos por (código, competência)**; retenções sem código ou competência são recusadas com mensagem. A página de revisão (§3.2) já mostra esses blocos.
3. Para cada bloco com total positivo:
   - **Par sem recolhimento:** cria o `Processo` de recolhimento (credor `"Órgão Arrecadador (A Definir)"`, tipo `"IMPOSTOS"`, forma `GERENCIADOR/BOLETO BANCÁRIO`, status `"A PAGAR - PENDENTE AUTORIZAÇÃO"`, `valor_bruto` = `valor_liquido` = soma do bloco), anexa a relação PDF (ordem 1) e cria o recolhimento apontando para ela.
   - **Par com recolhimento — retenção tardia (D8):** se o processo do par ainda **não foi enviado para autorização** (`A EMPENHAR`, `AGUARDANDO LIQUIDAÇÃO` ou `A PAGAR - PENDENTE AUTORIZAÇÃO`) e a guia não foi anexada, as retenções entram nele: valores recalculados e relação regenerada. Caso contrário o bloco é **recusado** com mensagem (tratar por contingência ou guia complementar).
4. As retenções vinculadas executam a ação `agrupar` pelo motor (passam a `AGRUPADA`).

Com um único processo resultante, redireciona para o seu detalhe (`pagamentos:process_detail`); com vários, para a visão `recolhimento` do painel. O detalhe, e não a edição, é o destino porque o operador de retenções tem acesso de leitura aos processos de pagamento, mas não os edita (segregação de funções).

### Relatório PDF de agrupamento

`anexar_relatorio_agrupamento_retencoes_no_processo` (em `apps/retencoes/services/impostos.py`):

- Gera PDF via ReportLab com todos os campos canônicos de cada retenção.
- Empurra todos os documentos existentes do processo uma posição (`ordem += 1`).
- Cria `DocumentoProcesso` com `ordem=1` e tipo `"RELATÓRIO DE RETENÇÕES AGRUPADAS"`.

!!! info "Documento na ordem 1"
    O relatório de agrupamento sempre ocupa a primeira posição (`ordem=1`) nos documentos do processo, garantindo visibilidade imediata no hub.

---

## 5. Anexação de guia e comprovante ao recolhimento

**Action:** `anexar_documentos_retencoes_action`  
**URL:** `POST /retencoes/impostos/anexar-documentos/action/`  
**Permissão:** `retencoes.pode_registrar_recolhimento`  
**Interface:** painel, visão `recolhimento` → botão **"Anexar guia e comprovante"** (modal, `multipart/form-data`)

**Entradas obrigatórias:**

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `recolhimento_id` | ID | Recolhimento (código × competência); código e competência vêm do registro |
| `guia_arquivo` | arquivo PDF/JPEG/PNG | Guia de recolhimento (DARF/GPS) |
| `comprovante_arquivo` | arquivo PDF/JPEG/PNG | Comprovante de pagamento |

**Execução** (`registrar_recolhimento`, dentro de `transaction.atomic()` com `select_for_update` no recolhimento):

1. Valida os dois arquivos (`validar_arquivo_seguro`).
2. Recusa a operação se o recolhimento já tiver guia e comprovante (substituição exige ação explícita).
3. Cria guia e comprovante como `DocumentoProcesso` do processo de recolhimento (tipos `GUIA DE RECOLHIMENTO DE IMPOSTOS` e `COMPROVANTE DE RECOLHIMENTO DE IMPOSTOS`, ao fim da lista de documentos) e aponta o recolhimento para eles.
4. As retenções do processo executam a ação `registrar_recolhimento` pelo motor (passam a `RECOLHIDA`).

O CSV mensal e as ordens fixas 97–99 deixaram de existir: a relação gerada no agrupamento já é a relação do recolhimento.

---

## 6. Guarda de recolhimento no registro de comprovantes

Na transição `LANÇADO - AGUARDANDO COMPROVANTE` → `PAGO - EM CONFERÊNCIA`, a transição `registrar_comprovante` do workflow tem a guarda `recolhimentos_impostos_completos` (`apps/pagamentos/workflow_regras.py`), que aplica uma regra a mais aos processos do tipo IMPOSTOS:

1. Chama `validar_completude_recolhimento_impostos`.
2. Que chama `verificar_completude_documentos_impostos` (em `apps/retencoes/services/impostos.py`).
3. Bloqueia a transição se o processo não tiver recolhimento ou se faltar relação, guia ou comprovante; a mensagem lista o que está pendente.

---

## Referências de código

| Componente | Localização |
|-----------|------------|
| Registro de nota fiscal e retenções | `apps/pagamentos/views/pre_payment/cadastro/actions.py` |
| Turnpikes de transição de status | `apps/pagamentos/validators.py` |
| Painel e página de revisão (GET) | `apps/retencoes/views/impostos/panels.py` |
| Actions de seleção, agrupamento e anexação (POST) | `apps/retencoes/views/impostos/actions.py` |
| Serviços: agrupamento por código × competência, registro do recolhimento, completude | `apps/retencoes/services/impostos.py` |
| Modelos fiscais | `apps/retencoes/models.py` |
| URLs fiscais | `apps/retencoes/urls.py` |
