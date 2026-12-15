# Fluxo: Diárias

Este documento descreve o ciclo operacional completo de uma [diária](/negocio/glossario_conselho.md#diaria) no GeCap — do cadastro ao encerramento da prestação de contas — incluindo vínculo com processo de pagamento, assinatura eletrônica, devolução e contingência.

Para o padrão arquitetural aplicado nas views deste fluxo, consulte [Padrão Manager-Worker](../arquitetura/manager_worker.md) e [Interface Hub-and-Spoke](../arquitetura/hub_spoke.md).

---

## Diagrama de workflow (visão macro)

<!-- workflow-doc:diagrama verba_indenizatoria -->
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
<!-- /workflow-doc -->

Telas e actions que disparam cada transição:

| Transição | Tela / action |
|---|---|
| nascimento em `RASCUNHO` | `add_diaria_action` |
| nascimento em `SOLICITADA` | importação em lote (modo padrão) |
| nascimento em `APROVADA` | `add_diaria_assinada_action`, importação (modo já assinada) |
| `solicitar` | `solicitar_autorizacao_diaria_action` |
| `autorizar` | `autorizar_diaria_action` (proponente) |
| `revisar` | `aprovar_revisao_solicitacao_action` (emite a PCD para assinatura do beneficiário) |
| `enviar_para_pagamento` | `agrupar_verbas_view` (cria processo), `vincular_diaria_processo_action` |
| `retornar_para_revisada` | `desvincular_diaria_processo_action` |
| `pagar` (automática) | processo registra o comprovante (efeito `pagar_verbas_vinculadas`) |
| `cancelar` | `cancelar_diaria_action` (em `ENVIADA PARA PAGAMENTO`, desvincula do processo; em `PAGA`, exige devolução e a diária segue no processo) |

O diagrama é gerado de `workflows/verba_indenizatoria.yaml`, compartilhado com reembolso, jeton e
auxílio (tabelas completas em [Workflows configurados](workflows.md#verba_indenizatoria)): o estado gravado em `Diaria.estado` é o código (`rascunho`, `solicitada`, `aprovada`,
`revisada`, `enviada_pagamento`, `paga`, `rejeitada`, `cancelado`; ver `EstadoVerba`). Toda mudança
passa pelo motor (`diaria.transicionar("solicitar", usuario)`), que confere a origem, o papel e as
condições, e registra a transição na trilha (`TransicaoRegistro`). Saltos, como
`APROVADA → ENVIADA PARA PAGAMENTO` sem revisão, são recusados; `save()` recusa mudar `estado` fora
do motor. `PAGA` vem do processo: o efeito `pagar_verbas_vinculadas`, nas transições que levam o
processo a um estado pago, executa a transição automática `pagar` (só o sistema a executa). Como
agrupamento e vínculo só aceitam diárias `REVISADA` e as levam a `ENVIADA PARA PAGAMENTO`, toda
diária dentro de processo está nesse estado quando o processo é pago. Uma diária fora do fluxo (dado
legado) faz a baixa do processo ser recusada com mensagem que identifica a diária; a baixa é
atômica, nada é gravado. `REJEITADA` existe no grafo (transição `rejeitar`), ainda sem tela.

Vínculo a processo **não é um status**: é o campo `Diaria.processo` (§4). A prestação de contas
também corre em paralelo, com workflow próprio (`workflows/prestacao_contas.yaml`, §5).

---

## 1. Modelo de domínio

`Diaria` (`apps/verbas_indenizatorias/models.py`) é a entidade central. Ao ser salva, o modelo:

- Recalcula `quantidade_diarias` automaticamente pelo intervalo de datas e tipo.
- Recalcula `valor_total` com base na tabela `Tabela_Valores_Unitarios_Verbas_Indenizatorias` para o cargo/função do beneficiário.
- Chama `full_clean()` antes de persistir, verificando conflitos de período e regras de complementação.
  O conflito de período considera apenas diárias ativas do mesmo beneficiário: diárias
  `CANCELADO / ANULADO` ou `REJEITADA` liberam o período para nova solicitação.

### Domain Seal (pós-pagamento)

Quando a diária está vinculada a um [processo](/negocio/glossario_conselho.md#processo) em estágio `PAGO` ou posterior, mutações diretas em campos sensíveis são bloqueadas em `save()` e `delete()`. A única exceção autorizada é via **[Contingência](/negocio/glossario_conselho.md#contingencia) aprovada** com bypass controlado (`_bypass_domain_seal = True`).

Contexto arquitetural do Domain Seal e [turnpikes](/negocio/glossario_conselho.md#turnpike): [Domain Knowledge](../arquitetura/domain_knowledge.md).

### Campos protegidos pós-pagamento

`beneficiario`, `proponente`, `tipo_solicitacao`, `data_saida`, `data_retorno`, `cidades`, `objetivo`, `quantidade_diarias`, `valor_total`, `meio_de_transporte`, `autorizada`, `numero_siscac`, `processo`.

---

## 2. Criação

**View:** `add_diaria_view` / **Action:** `add_diaria_action`  
**Acesso:** qualquer funcionário logado (sem grupo). A diária fica em rascunho, criada por ele, e segue
para o proponente indicado em *Solicitar Autorização*. Cada um acompanha as suas em *Minhas Diárias*
(`minhas_diarias_list`). Ver [controle_acesso_contextual.md §1.1a](../arquitetura/controle_acesso_contextual.md).

Referência de permissão e RBAC: [Matriz de Permissões](../governanca/matriz_permissoes.md).

1. O funcionário preenche o formulário (`DiariaForm`) e indica o proponente.
2. `_preparar_nova_diaria` define a diária como **rascunho** (`autorizada=False`, estado `rascunho`).
3. Se tipo for `COMPLEMENTACAO`, o sistema gera e anexa o **SCD** (Solicitação de Complementação de Diária).
4. Redirecionamento para `gerenciar_diaria`.

### Entrada alternativa: diária com solicitação já assinada (skip SCD)

**View:** `add_diaria_assinada_view` / **Action:** `add_diaria_assinada_action`  
**Permissão:** `verbas_indenizatorias.pode_criar_diarias` (contas a pagar)

Use esta trilha quando a solicitação já estiver assinada fora do fluxo eletrônico padrão.

1. Operador preenche o mesmo formulário base e anexa o PDF da solicitação assinada (`solicitacao_assinada_arquivo`).
2. A diária nasce **pré-aprovada** (estado de entrada `aprovada`, `autorizada=True`).
3. O sistema **não gera SCD** e **não dispara envio de SCD para assinatura**.
4. O arquivo enviado é anexado como documento SCD para rastreabilidade.
5. O sistema gera automaticamente o **PCD** após a confirmação da inclusão.

### Etapas de autorização

Após o cadastro, a diária segue o fluxo explícito de autorização:

1. `solicitar_autorizacao_diaria_action`: `RASCUNHO → SOLICITADA`.
2. `autorizar_diaria_action`: `SOLICITADA → APROVADA` (e marca `autorizada=True`), apenas quando o usuário autenticado é o `proponente` da diária.
   O botão "Autorizar" fica no painel de autorização (`painel_autorizacao_diarias`), que lista as diárias `SOLICITADA` do proponente. O botão "Assinar" abre o documento na Autentique; **assinar não muda o status** da diária — a autorização é registrada pelo botão.

No modo de solicitação já assinada, essas duas etapas não são necessárias, pois a diária já é persistida como `APROVADA`.

### Criação em lote com switch de solicitação já assinada

**View:** `importar_diarias_view`  
**Serviço:** `confirmar_diarias_lote_com_modo`

Padrão de delegação Action/Service: [Padrão Manager-Worker](../arquitetura/manager_worker.md).

Na tela de importação em lote existe o switch **"Entrada com solicitação já assinada"**.

- **Switch desligado (modo padrão):** cria diária para trilha de autorização (estado de entrada `solicitada`, `autorizada=False`).
- **Switch ligado (modo já assinada):** cria diária como pré-aprovada (estado de entrada `aprovada`, `autorizada=True`) e gera **PCD** automaticamente na confirmação.

No modo padrão o lote entra direto em `SOLICITADA` (não passa por `RASCUNHO`) e o **proponente
de cada diária é o usuário que fez a importação** — é ele quem verá as diárias no
`painel_autorizacao_diarias` e poderá autorizá-las. Para outro proponente, cadastre a diária
individualmente ou ajuste o proponente via contingência.

Importante: no lote, o switch altera o modo de criação da diária, mas não anexa PDF de solicitação assinada por linha. Para anexar o PDF da solicitação assinada na própria criação, use a entrada individual `add_diaria_assinada`.

---

## 3. Hub de gerenciamento

**View:** `gerenciar_diaria_view`  
**Acesso:** backoffice (`pode_gerenciar_diarias`) vê todas; quem cadastrou, o beneficiário e o proponente veem a
sua. Os spokes abaixo exigem `pagamentos.operador_contas_a_pagar`.

Exibe:
- Dados da diária (status, beneficiário, datas, valor calculado).
- Prestação de contas com comprovantes.
- Spokes de ação (cartões de navegação):

| Spoke | Finalidade |
|-------|-----------|
| `vinculo_diaria_spoke` | Vincular/desvincular do processo de pagamento |
| `devolucao_diaria_spoke` | Registrar devolução parcial de valor |
| `apostila_diaria_spoke` | Apostilar correções formais |
| `cancelar_diaria_spoke` | Cancelar/anular a diária |

---

## 4. Vínculo com processo de pagamento

### 4.1 Agrupamento em novo processo

**Action:** `agrupar_verbas_view` — POST `/verbas/agrupar/<tipo_verba>/`
(`verbas_indenizatorias.pode_agrupar_verbas`)

Verbas `REVISADA` e ainda sem processo são agrupadas num novo processo de pagamento:

- tipo de pagamento **VERBAS INDENIZATÓRIAS**, forma de pagamento padrão **REMESSA BANCÁRIA**
  (pagamento em lote aos beneficiários; ajustável na capa do processo);
- status inicial `A PAGAR - PENDENTE AUTORIZAÇÃO`; valor bruto = soma das verbas;
- credor = beneficiário único, ou o credor de agrupamento múltiplo quando há beneficiários distintos;
- após o agrupamento o usuário é levado ao hub do processo de verbas (`processo_verbas_detail`).

### 4.2 Vínculo a processo existente

**Action:** `vincular_diaria_processo_action` / `desvincular_diaria_processo_action`

Regras:
- Só diárias **REVISADAS** podem ser vinculadas (a revisão é o passo que emite o PCD para assinatura do
  beneficiário). O vínculo leva a diária a `ENVIADA PARA PAGAMENTO`; o desvínculo a devolve a `REVISADA`.
  Remanejar entre processos ainda em pré-autorização é permitido para diárias `ENVIADA PARA PAGAMENTO`.
- Vínculo e desvínculo permitidos **somente** enquanto o processo estiver em status pré-autorização (`ESTADOS_PROCESSO_PRE_AUTORIZACAO`).
- **Natureza do processo (regra fixa):** o processo de destino tem de ser do tipo **VERBAS INDENIZATÓRIAS** e não pode
  conter pagamentos de outra natureza (notas fiscais, suprimentos de fundos, faturas de contas fixas). Processos que
  não atendem nem aparecem na lista do `vinculo_diaria_spoke`, e a action recusa o vínculo.
  O editor de processos de verbas (`processo_verbas_*`) também responde 404 a processos de outro tipo, e a capa
  geral de pagamentos não permite converter um processo em VERBAS INDENIZATÓRIAS.
- **Tipos de verba misturados (configurável):** por padrão o processo não pode conter outros tipos de verba
  (reembolsos, jetons, auxílios). A instalação libera a mistura com `VERBAS_PERMITIR_TIPOS_MISTOS_NO_PROCESSO=True`;
  o hub e os itens do processo mostram então cada tipo presente com seu subtotal.
- Após vínculo, `_recalcular_totais_processo_verbas` sincroniza os valores bruto/líquido do processo somando diárias + reembolsos + jetons + auxílios.
- O tipo de pagamento do processo é forçado para **VERBAS INDENIZATÓRIAS**.
- O campo `extraorcamentario` do processo é zerado automaticamente.

---

## 5. Prestação de contas

Workflow `prestacao_contas` (`workflows/prestacao_contas.yaml`; tabelas em
[Workflows configurados](workflows.md#prestacao_contas)):

<!-- workflow-doc:diagrama prestacao_contas -->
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
<!-- /workflow-doc -->

A conferência do processo que pagou a diária espera a prestação aceita (guarda
`prestacoes_das_diarias_aceitas`).

### Ciclo do beneficiário

A prestação não depende do estado da diária nem do vínculo com processo: o beneficiário pode
reunir comprovantes e encerrá-la a qualquer momento. O vínculo com processo só é exigido no
**aceite** pela equipe interna (abaixo), porque é ali que os comprovantes são copiados para o processo.

1. `PrestacaoContasDiaria` é criada automaticamente ao primeiro acesso (`obter_ou_criar_prestacao`), no estado `aberta`.
2. Beneficiário (ou operador com permissão `operar_prestacao_contas`) registra comprovantes via `registrar_comprovante_action`.
3. Ao encerrar (`encerrar_prestacao_action`): a transição `encerrar` leva a prestação a `encerrada`, metadados de encerramento são gravados, e o **Termo de Prestação** é gerado e anexado automaticamente.

### Revisão pela equipe interna

**Views:** `painel_revisar_prestacoes_view` / `revisar_prestacao_view`  
**Permissão:** `verbas_indenizatorias.analisar_prestacao_contas`

Requisitos de trilha e evidência de mudança: [Trilha de Auditoria](../governanca/trilha_auditoria.md).

- O analista revisa os comprovantes do beneficiário.
- `aceitar_prestacao_action`:
  - Exige que a diária esteja vinculada a um processo.
  - Replica todos os `DocumentoComprovacao` como `DocumentoProcesso` no processo.
  - Executa a transição `aceitar` (de `aberta` ou `encerrada` para `aceita`, final): a prestação
    aceita não volta a ser aceita nem editada. Se ainda estava aberta, grava também os metadados de
    encerramento.
  - Gera o Termo de Prestação.

---

## 6. Assinatura eletrônica (Autentique)

**Action:** `aprovar_revisao_solicitacao_action` (quando `tipo_verba=diaria`)  
**Permissão:** `pagamentos.operador_contas_a_pagar`

1. Na aprovação da revisão operacional da diária (`APROVADA -> REVISADA`), o sistema emite/recupera o PCD.
2. Envia o PDF para a Autentique via `enviar_documento_para_assinatura`, tendo como signatário o
   **beneficiário** da diária: o PCD funciona como recibo e é assinado por quem recebe.
   O e-mail usado é o do cadastro do credor (`Credor.email`) ou, na falta, o do usuário vinculado ao credor.
   Se nenhum existir, o PCD é emitido mas não enviado, e a revisão segue com aviso.
3. Grava `autentique_id`, `autentique_url` e status `PENDENTE` na assinatura.
4. O fluxo não é mais disparado no hub `gerenciar_diaria`.

**Sincronização:** `sincronizar_assinatura_view` verifica o status na Autentique e baixa o PDF assinado quando disponível.  
**Reenvio:** `reenviar_assinatura_view` reenvia o rascunho SCD para nova rodada de assinaturas.

---

## 7. Devolução

**Views:** `painel_devolucoes_diarias_view` / `registrar_devolucao_diaria_view`  
**Action:** `registrar_devolucao_diaria_action`

- Cria um registro `DevolucaoDiaria` vinculado à diária, com data, valor e motivo.
- `clean()` valida que a **soma** de todas as devoluções da diária (incluindo a nova) não exceda
  `diaria.valor_total`; a mensagem informa o valor já devolvido e o saldo disponível. Diária sem
  `valor_total` calculado não aceita devolução.
- **Não altera** o valor total da diária diretamente; a devolução é um registro paralelo para rastreabilidade auditável.

---

## 8. Contingência

A contingência de diária usa o mesmo fluxo da contingência de processo (workflow `contingencia`,
modelo `ContingenciaProcessual` com alvo = diária), aberta no painel de contingências
(`pagamentos:contingencias_list`). A cadeia de aprovação repassa as etapas que a diária já
percorreu: supervisor sempre; ordenador se a diária já foi autorizada (etiqueta `autorizado` no
workflow `verba_indenizatoria`); contador e conselho conforme as etiquetas do processo de pagamento
em que está. Ciclo completo: [Pagamentos](pagamentos.md) (seção Contingência) e
[Workflows](workflows.md#contingencia).

### Campos permitidos para retificação via contingência

`numero_siscac`, `cidade_origem`, `cidade_destino`, `objetivo`, `proponente_id`, `meio_de_transporte_id`

### Aplicação

Concluída a cadeia, o efeito `aplicar_contingencia` chama `aplicar_contingencia_diaria`
(`apps/verbas_indenizatorias/services/contingencia.py`), que grava os campos com o selo de domínio
suspenso só durante o `save()`.

---

## 9. Cancelamento

**Spoke (GET):** `cancelar_diaria_spoke_view`  
**Action (POST):** `cancelar_diaria_action`  
**Permissão:** `verbas_indenizatorias.pode_gerenciar_diarias`  
**Serviço:** `cancelar_verba` (`apps/pagamentos/services/cancelamentos.py`)

- Justificativa é sempre obrigatória.
- O cancelamento é a transição `cancelar` do motor: diária `REJEITADA` (ou já cancelada) não pode ser cancelada.
- A mesma regra vale para reembolsos, jetons e auxílios ([Fluxo de Cancelamento §2](cancelamento.md)).
- **O processo não é anulado.** O destino da diária depende de ela já ter sido paga — `PAGA` ou dentro
  de processo já baixado (`verba_esta_paga`):

| Situação | Diária | Processo | Devolução |
|---|---|---|---|
| Sem processo (RASCUNHO, SOLICITADA, APROVADA, REVISADA) | `CANCELADO / ANULADO`, `autorizada=False` | — | — |
| Em processo **pré-autorização**, não paga | `CANCELADO / ANULADO`, `autorizada=False`, **desvinculada** | Totais recalculados sem a diária; segue o fluxo. Só é cancelado se ficar sem nenhuma verba. | — |
| Em processo **autorizado e ainda não pago** | **Recusado**: não é possível desvincular de processo autorizado. Cancele após o pagamento, com devolução. | Inalterado | — |
| Em processo, **paga** | `CANCELADO / ANULADO`, **permanece vinculada** (`autorizada` preservado) | Status inalterado. **Totais mantêm o valor debitado** no pagamento. | Obrigatória (valor, data, comprovante) → `DevolucaoProcessual` no processo |

- Em todos os casos com processo, o `CancelamentoProcessual` (tipo `DIARIA`) aponta para o processo.
- O hub do processo de verbas (`processo_verbas_detail`) mostra o card **Cancelamentos e Devoluções**:
  cada diária cancelada (antes do pagamento → desvinculada; após o pagamento → mantida no total, com
  devolução), a justificativa e as devoluções registradas, além do total devolvido ao caixa ao lado dos
  totais do processo. Diárias canceladas após o pagamento aparecem com selo na lista de itens.
- Diária `PAGA` sem processo é recusada (a devolução exige o processo).

Consulte o [Fluxo de Cancelamento](cancelamento.md) para a especificação completa, incluindo o partial compartilhado de devolução.

Para o fluxo financeiro após agrupamento e pagamento, veja [Fluxo: Pagamentos](pagamentos.md).

---

## 10. Reembolso de combustível

### A diária segue a SCD

A diária guarda o que a Solicitação de Concessão de Diárias (SCD) pede: cidade de origem, cidade(s) de
destino, datas de saída e retorno, objetivo e **um** meio de transporte. Não há roteiro em trechos na
diária. A solicitação **não pede quilometragem**.

### Pedido de reembolso junto com a diária

- Cabe em diária cujo meio de transporte é veículo próprio (`MeiosDeTransporte.gera_reembolso_combustivel`).
- É uma solicitação à parte e **opcional**. Quem solicita a diária (enquanto ela é rascunho), o backoffice
  de diárias ou a gestão de reembolsos abre *Diária → Reembolso de Combustível → Pedir reembolso de
  combustível* e informa os **trechos feitos em veículo próprio** (`TrechoReembolso`: ordem, origem,
  destino, data). A tela já traz ida e volta da diária; um trecho feito em veículo do órgão é removido.
- O reembolso **acompanha a diária**: quando ela é solicitada, ele é solicitado; quando o proponente a
  autoriza, ele é autorizado (efeito `acompanhar_reembolsos_da_diaria` no YAML).
- O backoffice também lança um reembolso pela lista de reembolsos (ida e volta criadas da diária).
- Os trechos podem ser ajustados por quem pediu enquanto o reembolso é rascunho, e pela gestão de
  reembolsos até a revisão operacional.

### Cálculo pelo contas a pagar

- O operador informa no detalhe do reembolso o **preço médio da gasolina no estado** para o período
  (R$/L, 3 casas) e o **km total** dos trechos, consultado em serviço de mapas (link da rota no Google
  Maps, `reembolso.url_rota_veiculo_proprio()`, sem chave de API). O print da rota é anexado como
  documento comum do reembolso.
- O sistema calcula `valor = percentual × preço × km`, arredondado ao centavo. O percentual
  (`VERBAS_PERCENTUAL_REEMBOLSO_COMBUSTIVEL`, CRECI-SC: 20%) fica gravado em cada reembolso.
- Sem cálculo o valor é zero e a revisão operacional é recusada (guarda `verba_com_valor`).
- O reembolso é vinculado a uma diária (obrigatório, um ativo por diária); beneficiário, período,
  cidades e objetivo vêm dela. É pago em **processo próprio**, pelo agrupamento na lista de reembolsos.
- Diária com reembolso ativo não é cancelada: cancele o reembolso antes.

### Regras da instalação (desligadas no código base)

Dependem da norma de cada órgão e são ligadas por variável de ambiente (`.env.example`):

| Setting | Efeito | CRECI-SC |
|---|---|---|
| `VERBAS_REEMBOLSO_DISTANCIA_MINIMA_KM` | A mínima é de ida; como o operador informa o total rodado (ida e volta), total abaixo do dobro é recusado | 50 km de ida (total ≥ 100 km) |
| `VERBAS_REEMBOLSO_EXIGE_DESTINO_NAO_LIMITROFE` | O operador confirma que o destino não é limítrofe nem da mesma região metropolitana | `True` (Portaria 048/2022, art. 2º, § 1º) |
| `VERBAS_DOCUMENTO_EXIGIDO_FORA_JURISDICAO` | Diária marcada "fora da jurisdição" só é solicitada e revisada com esse documento anexado (guarda `documento_fora_da_jurisdicao`); o `setup_headstart` cria o tipo | `AUTORIZAÇÃO DO COFECI` (Res. COFECI 900/2005, art. 9º) |

## Referências de código

| Componente | Localização |
|-----------|------------|
| Modelos | `apps/verbas_indenizatorias/models.py` |
| Painel / spokes (GET) | `apps/verbas_indenizatorias/views/diarias/panels.py` |
| Ações principais (POST) | `apps/verbas_indenizatorias/views/diarias/actions.py` |
| Devolução | `apps/verbas_indenizatorias/views/diarias/devolucao/` |
| Contingência | `apps/verbas_indenizatorias/views/diarias/contingencia/` |
| Assinaturas | `apps/verbas_indenizatorias/views/diarias/signatures.py` |
| Serviço de prestação | `apps/verbas_indenizatorias/services/prestacao.py` |
| Serviço de vínculo | `apps/verbas_indenizatorias/services/vinculos_diaria.py` |
| Serviço de contingência | `apps/verbas_indenizatorias/services/contingencia.py` |
