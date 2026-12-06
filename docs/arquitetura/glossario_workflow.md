# Glossário do Workflow Configurável

Referência dos termos introduzidos pela reestruturação do workflow: o motor
`commons/workflow`, as definições YAML, os overlays por instalação, o catálogo de blocos de
interface e a interface de configuração.

Fontes: [Plano de Reestruturação](plano_reestruturacao_workflow.md),
[ADRs 0001–0004](adr/index.md) e [Motor de Workflow](../desenvolvedor/motor_workflow.md).
Termos de negócio (empenho, liquidação, credor...) continuam no
[Glossário do Conselho](../negocio/glossario_conselho.md).

!!! info "Situação de cada termo"
    Cada verbete traz a situação do conceito:

    - **Implementado:** existe em `commons/workflow` (Fase 1). Nenhuma entidade de domínio usa
      o motor ainda; `Processo` migra na Fase 2.
    - **Planejado (Fase N):** desenhado no plano, ainda sem código.
    - **Proposto:** em discussão (seção 8 do plano, ADRs com status "Proposto").

---

## 1. Visão geral da estrutura

A ideia central: **mecanismo em código, política em dados**. O código Python fornece blocos
testados (guardas, condições, efeitos, telas). Arquivos YAML dizem quais blocos valem em qual
etapa, para qual papel. Um motor único executa toda mudança de estado.

```mermaid
flowchart LR
    subgraph Repositorio["Repositório (revisado por PR)"]
        B["Definição base<br/>workflows/*.yaml"]
        C["Catálogo de blocos<br/>guardas · condições · efeitos"]
        O["Guardas obrigatórias<br/>e marcos (código)"]
    end
    subgraph Instalacao["Instalação (órgão)"]
        OV["Overlay<br/>*.override.yaml"]
        P["papeis.yaml"]
        DB["Parâmetros em banco<br/>(proposto, seção 8.2)"]
    end
    B --> M["Merge + validação<br/>(startup e CI)"]
    OV --> M
    P --> M
    DB -.-> M
    C --> M
    O --> M
    M --> D["Definição vigente"]
    D --> W["Motor<br/>wf.executar()"]
    W --> E["Objeto<br/>estado + workflow_versao"]
    W --> T["TransicaoRegistro"]
```

O que cada camada pode mudar:

| Camada | Quem mexe | Pode mudar | Não pode mudar |
|---|---|---|---|
| Código (catálogo, guardas obrigatórias, marcos) | Desenvolvedor | Tudo | — |
| Definição base | Desenvolvedor, via PR | Estados, transições, papéis, guardas configuradas | Guardas obrigatórias, regras de marcos |
| Overlay + `papeis.yaml` | Implantador, via PR ou arquivo da instalação | Adicionar, alterar e remover estados e transições; adicionar guardas; mapear papéis | Estado inicial, guardas obrigatórias |
| Parâmetros em banco (proposto) | Administrador, com aprovação de um segundo usuário | Rótulos, cores, mapeamento de papéis, guardas opcionais | A forma do grafo |

---

## 2. Definição do fluxo

### Workflow
Fluxo de vida de um tipo de entidade (ex.: `processo_pagamento`, `verba_indenizatoria`),
identificado por nome. No código, `Workflow` é a classe que o motor expõe sobre uma
[definição](#definicao) (`get_workflow(obj)`). **Implementado.**

### Definição
Conteúdo de um workflow já carregado, mesclado e validado: estados, transições e papéis
(`commons.workflow.definicao.Definicao`). Escrita em YAML (ADR-0002). **Implementado.**

### Definição base
Arquivo `workflows/<nome>.yaml`, versionado no repositório, igual para todas as instalações.
Sobre ela se aplicam o [overlay](#overlay) e o [mapeamento de papéis](#mapeamento-de-papeis).
**Implementado** (motor); os arquivos de domínio chegam a partir da Fase 2.

### Versão do workflow
Número inteiro (`versao:`) incrementado a cada mudança de estados ou transições. Com overlay,
a versão ganha sufixo: `"3+orgao.1"`. Cada objeto grava a versão com que começou
(`workflow_versao`) e continua sendo resolvido por ela, mesmo depois que uma versão nova entra
em vigor (ADR-0003). **Implementado.**

### Versão vigente
A versão de maior número carregada, com o overlay da instalação aplicado. É a usada por
objetos novos (`wf.iniciar`). **Implementado.**

### Estado
Situação em que uma entidade se encontra no fluxo. Substitui o antigo
[Status do Processo](../negocio/glossario_conselho.md#status-do-processo). Declarado em
`estados:` com propriedades ([marco](#marco), [bloqueio](#bloqueio), [selado](#selado),
[fila](#fila), [tela](#tela), cor). **Implementado.**

### Código de estado
Identificador técnico do estado (`autorizado`, `aguardando_liquidacao`), gravado na coluna
`estado` do objeto. Diferente do [rótulo](#rotulo). Pela
[regra anti-acoplamento](#regra-anti-acoplamento), códigos de estado não devem aparecer no
código Python. **Implementado.**

### Rótulo
Texto exibido na interface para um estado ou transição (`"Aguardando Liquidação"`). Pode ser
trocado sem afetar comportamento. **Implementado.**

### Estado inicial
O único estado com `inicial: true`. É onde todo objeto começa (`wf.iniciar`). Não pode ser
removido por overlay. **Implementado.**

### Estado final
Estado com `final: true`. Nenhuma transição pode partir dele. **Implementado.**

### Transição
Mudança permitida de um estado para outro, declarada em `transicoes:`. Define origem
(`de`), destino (`para`), [papel](#papel), [condições](#condicao), [guardas](#guarda),
[efeitos](#efeito), [formulário](#formulario) e opções (`exige_justificativa`, `em_lote`,
`confirmacao`). **Implementado.**

### Origem e destino
`de:` lista os estados de onde a transição pode partir (`"*"` = qualquer estado não final);
`para:` é o estado de chegada. O motor sempre confere a origem; a view não decide isso
(ADR-0004, item 4). **Implementado.**

### Papel
Função de quem pode acionar uma transição (`ordenador_despesa`, `operador_contas_a_pagar`).
Toda transição exige exatamente um papel. O papel é abstrato: o vínculo com grupos e
permissões Django vem do [mapeamento de papéis](#mapeamento-de-papeis). Superusuário tem todos
os papéis. **Implementado.**

### Mapeamento de papéis
Ligação de cada papel a grupos, permissões e [cargo de assinatura](#cargo-de-assinatura) de
uma instalação. Fica em `papeis:` da definição e é sobrescrito por `papeis.yaml` no diretório
da instalação. **Implementado.**

### Cargo de assinatura
Cargo impresso em documentos para um papel (`cargo_assinatura: "Presidente"`). Substitui o
"Presidente" literal nos PDFs de verbas. **Implementado** (campo); uso nos PDFs planejado para
a Fase 3.

---

## 3. Propriedades de estado

### Marco
Significado legal fixo atribuído a um estado (`marco: liquidado`). Os nomes de estado mudam
de órgão para órgão; os marcos não. Selagem, Reinf, propagação para verbas, telas e guardas
consultam **marcos**, nunca códigos de estado (ADR-0004).

Marcos previstos para `processo_pagamento`: `empenhado`, `liquidado`, `autorizado_pagamento`,
`pago`, `contabilizado`, `arquivado`, `cancelado`.

**Implementado** (campo `marco` e validação); registro dos marcos do Processo na Fase 2.

### Marco obrigatório
Marco que toda definição de um workflow precisa ter em algum estado. Declarado em código com
`registrar_marcos(..., obrigatorios={...})`. Um overlay que remova o último estado com
`marco: pago` impede a aplicação de subir. **Implementado.**

### Precedência de marcos
Regra de ordem entre marcos: nenhum caminho do estado inicial até um estado com marco X pode
evitar todos os estados com marco Y. Ex.: `pago` exige `liquidado`, que exige `empenhado`
(Lei 4.320/64, arts. 60, 62 e 63). Verificada em **todo caminho** do grafo no startup.
Declarada com `registrar_marcos(..., precedencia={"liquidado": ["empenhado"]})`.
**Implementado.**

### Extraorçamentário
Workflow que dispensa explicitamente os marcos orçamentários (ex.: cauções). Precisa de
declaração explícita; sem ela, valem a precedência e os marcos obrigatórios. **Planejado.**

### Bloqueio
Grau de edição permitido enquanto o objeto está no estado:

| Valor | Efeito |
|---|---|
| `nenhum` | Edição livre (padrão) |
| `formulario` | Campos do formulário principal bloqueados |
| `somente_documentos` | Só é possível anexar ou ajustar documentos |
| `total` | Nenhuma edição |

Substitui as tuplas `STATUS_PROCESSO_BLOQUEADOS_TOTAL`, `..._SOMENTE_DOCUMENTOS` e
`..._BLOQUEADOS_FORM`. O motor guarda a propriedade; formulários e views a consultam
(`obj.estado_def.bloqueio`). **Implementado** (propriedade); uso pelas telas a partir da Fase 2.

### Selado
Estado com `selado: true`: os campos sensíveis do objeto ficam imutáveis. Generaliza a
[Selagem de Domínio](../negocio/glossario_conselho.md#selagem-de-dominio) e substitui a
checagem em `_enforce_domain_seal`. A lista de campos continua no modelo (`CAMPOS_SELADOS`),
porque é propriedade do dado, não do fluxo; exceções ficam em `CAMPOS_LIBERADOS_SELO`.
Entrar em estado selado exige recolhimentos de retenções completos
([guarda obrigatória](#guarda-obrigatoria)). **Implementado** (propriedade); imposição sobre
`CAMPOS_SELADOS` na Fase 2.

### Fila
Declaração de que o estado aparece como fila de trabalho (`fila: {titulo: "Análise", icone:
bi-bank}`). Gera painel, link na sidebar e tela de decisão (ver
[fila genérica](#fila-generica)). **Implementado** (propriedade); interface na Fase 6.

### Tela
Nome de uma [tela registrada](#tela-registrada) que atende o estado
(`tela: liquidacao`). Sem `tela:`, um estado com fila usa a fila genérica.
**Implementado** (propriedade); registro de telas na Fase 6.

---

## 4. Regras: catálogo de blocos

### Catálogo de blocos
Conjunto de peças prontas, registradas por nome em código, que as definições montam. Existe em
dois níveis: o catálogo do motor (guardas, condições, efeitos; `commons/workflow/registro.py`)
e o catálogo de interface ([camadas](#camadas-de-reuso) e [telas registradas](#tela-registrada)).
Regra nova = bloco novo no catálogo, com teste, disponível para todos os órgãos; não existe
linguagem de expressões nas definições. **Implementado** (motor); interface na Fase 6.

### Bloco
Uma função registrada no catálogo (`Bloco`: tipo, nome, função, descrição). Os parâmetros
usados no YAML são conferidos contra a assinatura da função no carregamento: parâmetro com
nome errado derruba o startup, não a produção. **Implementado.**

### Guarda
Pré-requisito de uma transição. Função `fn(obj, **params) -> list[str]`: devolve mensagens
de bloqueio prontas para o usuário (lista vazia = liberado). Substitui o
[Turnpike](../negocio/glossario_conselho.md#turnpike) (`verificar_turnpike`).

Guardas genéricas disponíveis: `campo_preenchido`, `valor_positivo`, `exige_relacao`,
`todos_verdadeiros`, `valores_positivos`, `soma_confere`. Guardas de domínio ficam em
`<app>/workflow_regras.py` (ex.: `exige_documento`, `recolhimentos_completos`).
**Implementado** (genéricas); de domínio a partir da Fase 2.

### Guarda configurada
Guarda listada em `guardas:` de uma transição na definição ou acrescentada por overlay
(`adicionar_guardas`). Pode ser removida por overlay. **Implementado.**

### Guarda obrigatória
Guarda declarada em código pelo domínio (`@guarda_obrigatoria("processo_pagamento")`) e
aplicada pelo motor em **toda** transição do workflow, esteja ou não na definição. Nenhum
overlay a remove. Assinatura `fn(obj, transicao, destino) -> list[str]`; a própria função
decide onde atua, normalmente pelo marco ou selo do destino. Previstas (ADR-0004):

| Momento | Guarda |
|---|---|
| Entrada em estado com marco `empenhado` | Documento orçamentário com validade material |
| Entrada em estado com marco `pago` | Comprovante anexado; soma dos comprovantes = valor líquido |
| Entrada em estado selado | Recolhimentos de retenções completos |
| Qualquer estado selado | Imutabilidade de `CAMPOS_SELADOS` |

**Implementado** (mecanismo); as guardas do Processo chegam na Fase 2.

### Condição
Filtro de disponibilidade, declarado em `quando:`. Função `fn(obj, **params) -> bool`. Se falsa, a transição
simplesmente não aparece para aquele objeto, sem mensagem de erro (diferente da guarda, que
aparece e explica o bloqueio). Usada para alçadas e caminhos alternativos
(`quando: [{campo_maior_que: {campo: valor_liquido, limite: 50000}}]`). Condições genéricas:
`campo_igual`, `campo_maior_que`, `campo_contem`. **Implementado.**

### Exceção de guarda
Lista de condições (`exceto_se:`) anexada a uma guarda: se todas valerem, a guarda é pulada. Substitui
desvios fixos no código, como a detecção de suprimento por substring no turnpike.
**Implementado.**

### Efeito
Ação executada logo após a mudança de estado, na mesma transação (ex.: `gerar_documento`,
`propagar_status`, `selar_documentos`, `criar_pendencia`). Função
`fn(obj, *, contexto, **params) -> None`. Erro em efeito desfaz a transição inteira. Efeitos
com I/O externo (notificação, Autentique) usam `transaction.on_commit`. **Implementado**
(mecanismo); efeitos de domínio a partir da Fase 2.

### Contexto
Objeto entregue aos efeitos com workflow, transição, estado de origem, estado de destino,
usuário, justificativa, dados do formulário e o `TransicaoRegistro` criado. **Implementado.**

### Formulário
Campos (`formulario:`) que o usuário preenche ao acionar uma transição (parecer, data, valor, anexo). Os
valores são validados pelo motor e gravados em `TransicaoRegistro.dados`. Criar uma etapa
com parecer não exige coluna nova nem migração. Tipos aceitos (lista fechada): `texto`,
`texto_longo`, `data`, `valor`, `escolha`, `booleano`, `anexo`. **Implementado.**

### Justificativa
Texto livre exigido quando a transição declara `exige_justificativa: true` (típico de
devoluções e recusas). Gravado no `TransicaoRegistro`. **Implementado.**

### Em lote
`em_lote: true` permite acionar a transição sobre vários objetos de uma vez
(`executar_lote`). Cada item tem sua própria transação: a falha de um não impede os demais.
**Implementado.**

### Confirmação
Texto opcional do modal de confirmação exibido antes de executar a transição.
**Implementado** (propriedade); exibição na Fase 6.

---

## 5. Execução

### Motor
O único lugar do sistema que muda o estado de uma entidade (`commons/workflow/engine.py`).
Princípio "um caminho só": nenhum `obj.status = ...` fora dele. **Implementado.**

### Operações do motor

| Operação | O que faz |
|---|---|
| `get_workflow(obj)` | Resolve o workflow pela classe do objeto e pela versão gravada nele |
| `wf.iniciar(obj, usuario)` | Coloca um objeto novo no estado inicial da versão vigente e registra |
| `wf.transicoes_disponiveis(obj, usuario)` | Transições possíveis agora: origem + papel + `quando` (sem rodar guardas) |
| `wf.verificar(obj, transicao)` | Roda guardas obrigatórias e configuradas sem executar; devolve as mensagens |
| `wf.executar(obj, transicao, usuario, justificativa=, dados=)` | Executa de forma transacional |
| `wf.executar_lote(objs, transicao, usuario)` | Executa item a item; devolve `ResultadoLote` (`executados`, `recusados`) |

Ordem do `executar`: trava a linha (`select_for_update`) → confere origem, papel e condição →
valida justificativa e formulário → roda guardas → grava estado e `TransicaoRegistro` → roda
efeitos. **Implementado.**

### TransicaoBloqueada
Exceção levantada quando uma transição é recusada; traz a lista de mensagens (`exc.erros`).
É subclasse de `ValidationError`, então views que já tratam `ValidationError` continuam
funcionando. **Implementado.**

### TransicaoRegistro
Trilha única de transições: uma linha por transição executada, com workflow, versão,
transição, origem, destino, usuário, papel, justificativa e dados do formulário. Complementa
o django-simple-history, que continua registrando alterações de campos (ADR-0003). Consulta:
`TransicaoRegistro.do_objeto(obj)`. **Implementado.**

### ObjetoComWorkflow
Mixin abstrato para modelos governados pelo motor. Adiciona `estado` e `workflow_versao`,
define `WORKFLOW = "<nome>"` e recusa qualquer mudança de estado fora do motor
(`save()` com estado alterado levanta `ValidationError`). Atalhos: `obj.workflow`,
`obj.estado_def`. **Implementado.**

### WorkflowQuerySet
QuerySet que bloqueia `update(estado=...)` e `bulk_update(..., ["estado"])`. Generaliza o
`SealedMutationQuerySet`, hoje duplicado em verbas e suprimentos. **Implementado.**

---

## 6. Configuração por instalação

### Instalação
Uma implantação do GeCap para um órgão, com banco próprio. Não há multi-tenancy: cada órgão
tem sua instalação.

### Overlay
Arquivo `<WORKFLOW_OVERLAY_DIR>/<nome>.override.yaml` que ajusta uma definição base para uma
instalação, sem *fork*. Aponta a base (`base: processo_pagamento@1`) e usa operações
declarativas: `adicionar_estados`, `alterar_estados`, `remover_estados`,
`adicionar_transicoes`, `alterar_transicoes`, `remover_transicoes`, `adicionar_guardas` e
`papeis`. O resultado passa pela mesma validação da base. Não pode remover o estado inicial
nem guardas obrigatórias. **Implementado.**

### WORKFLOW_OVERLAY_DIR
Setting (ou variável de ambiente) com o diretório da instalação, onde ficam os overlays e o
`papeis.yaml`. Sem ele, vale a definição base. As definições base vêm de
`WORKFLOW_DEFINICOES_DIRS` (padrão `workflows/`). **Implementado.**

### Repositório de definições
Conjunto das definições carregadas, por nome e versão (`commons/workflow/carregador.py`).
Carregado uma vez; em testes, substituído com `definir_repositorio(repo)`. **Implementado.**

### Validação estrutural
Conjunto de verificações aplicadas a toda definição mesclada, no startup (Django system check)
e em CI (`manage.py workflow_validar`):

- exatamente um estado inicial; estados e papéis referenciados existem;
- guardas, condições e efeitos registrados, com parâmetros que casam com a assinatura;
- todo estado alcançável a partir do inicial;
- nenhum **beco sem saída** (estado não final sem transição de saída);
- nenhuma transição partindo de estado final;
- marcos obrigatórios presentes e precedência de marcos respeitada.

Princípio "falhar cedo": definição inválida impede a aplicação de subir. **Implementado.**

### workflow_diagrama
Comando `manage.py workflow_diagrama <nome> [--versao N]` que gera o diagrama Mermaid
(`stateDiagram-v2`) da definição real, para a documentação. **Implementado.**

---

## 7. Interface montada por configuração

Ver plano, seções 4.10 e 4.11. Tudo nesta seção está **planejado para a Fase 6**.

### Camadas de reuso
Classificação das telas pelo quanto se adaptam por órgão:

| Camada | O que é | Exemplos |
|---|---|---|
| **Genérica** | Uma tela atende qualquer etapa de decisão, configurada por completo | Autorização, parecer jurídico, contabilização |
| **Parametrizável** | Tela especializada com [contrato](#contrato-de-tela) declarado | Empenho, liquidação, lançamento, comprovantes, conselho fiscal |
| **Fixa de domínio** | Regras que nenhum órgão altera | Reinf, cálculo de retenções, selagem |

### Etapa de decisão
Etapa em que alguém examina o processo e escolhe uma transição (aprovar, devolver, emitir
parecer). Atendida pela [fila genérica](#fila-generica).

### Etapa de trabalho
Etapa que exige trabalho específico (lançar notas, atestar, registrar comprovante, montar
pauta). Atendida por uma [tela registrada](#tela-registrada).

### Fila genérica
Conjunto gerado automaticamente para todo estado com [fila](#fila): painel com filtros e
seleção em lote, link na sidebar (só para quem tem papel numa transição de saída) e
**tela de decisão** (hub de detalhe somente leitura + navegação da fila + botões das
transições disponíveis + campos do [formulário](#formulario)). Reaproveita helpers existentes
(`render_filtered_list`, `FilaRevisao`, `_processar_acao_lote`, `layouts/base_review.html`).

### Painel
Agrupamento explícito de vários estados numa mesma tela, em abas (`paineis:` na definição),
para casos como Contas a Pagar (4 estados). Pode apontar uma tela registrada ou usar a fila
genérica com abas.

### Tela registrada
Tela de código registrada por nome (`@tela_registrada("liquidacao", ...)`) e ligada a um
estado por `tela:` no YAML. Recebe do motor a etapa que está servindo e não conhece as telas
vizinhas. Se nenhum estado da instalação a referenciar, some da sidebar e a URL responde
"não disponível nesta instalação".

### Contrato de tela
O que uma tela registrada declara exigir e produzir:

- `requer_marcos`: marcos que precisam ter ocorrido em todo caminho até ela (ex.: liquidação
  requer `empenhado`);
- `produz_marco`: marco que o processo passa a ter após a etapa (ex.: liquidação produz
  `liquidado`).

Validado no startup: uma configuração que ponha "registrar comprovante" antes de
"lançamento" não sobe.

### Sidebar gerada
Parte da sidebar montada a partir da definição (`{% etapas_do_usuario "processo_pagamento" %}`):
mostra, em ordem de fluxo e com contador, as etapas que o usuário pode operar. Módulos que não
são etapas (Credores, Retenções, Reinf...) ficam na parte fixa.

### Regra anti-acoplamento
Telas e guardas falam só com o motor e com marcos, nunca com códigos de estado. Um teste de CI
falha se um código de estado aparecer como string fora de `workflows/*.yaml`, overlays e
testes. Caso de borda do tipo "se estiver no estado X" vira guarda, condição ou parâmetro de
tela, nunca `if` dentro da view.

---

## 8. Interface de configuração

Ver plano, seção 8. Tudo nesta seção está **proposto**.

### Níveis de configuração
Divisão por risco: **o que altera a forma do fluxo passa por código, revisão e CI; o que só
parametriza a instalação pode ser editado na interface.**

| Nível | O que é | Quando |
|---|---|---|
| 1 | [Console somente leitura](#console-de-configuracao) | Após a Fase 2 |
| 2 | [Parâmetros da instalação](#parametro-da-instalacao) editáveis | Junto da Fase 6 |
| 3 | [Edição estrutural](#edicao-estrutural) pela interface | Fora de escopo antes da V1 |

### Console de configuração
Tela somente leitura no app `desenvolvedor` com a configuração em vigor: workflows e diagramas,
mapeamento de papéis, papéis efetivos de um usuário, diferença base x overlay, e o diagnóstico
**"por que não avança?"**, que roda `wf.verificar()` sobre um objeto e lista as guardas que
bloqueiam.

### Parâmetro da instalação
Ajuste que não altera o grafo: mapeamento papel → grupos, cargo de assinatura, rótulos, cores,
filas, textos de confirmação, ativação e parâmetros de guardas opcionais. Gravado em
`ParametroWorkflow`, uma camada de overlay em banco aplicada por último no merge
(base → overlay YAML → parâmetros vigentes).

### CHAVES_EDITAVEIS
Lista branca, em código, das chaves que um `ParametroWorkflow` pode alterar (ex.:
`estados.pago.rotulo`). Estados, transições, origem e destino, papel da transição e guardas
obrigatórias nunca entram nela.

### Aprovação de quatro olhos
Um parâmetro só entra em vigor depois de aprovado por um usuário diferente de quem o propôs.

### Edição estrutural
Adicionar ou remover estados, transições e guardas. Continua sendo feita em YAML, por PR, para
preservar revisão, CI e a suíte de fluxos. Alternativa futura: editor por formulário que gera
o overlay YAML e abre um PR.

---

## 9. Correspondência com os termos atuais

| Hoje | No desenho-alvo |
|---|---|
| Status (`StatusOpcoesProcesso`, `StatusChoices*`, FK) | [Estado](#estado) (`estado`, código do estado) + [rótulo](#rotulo) |
| Nome de status com semântica legal ("PAGO", "CONTABILIZADO...") | [Marco](#marco) |
| Turnpike (`verificar_turnpike`, `verificar_turnpike_diaria`) | [Guardas](#guarda) configuradas + [guardas obrigatórias](#guarda-obrigatoria) |
| `avancar_status`, `definir_status`, `_atribuir_status_manual` | `wf.executar(...)` |
| `definir_status_inicial` | `wf.iniciar(...)` |
| `exigir_status_origem` na view | Origem conferida pelo motor |
| `permission_required` nas *actions* de transição | [Papel](#papel) da transição |
| `STATUS_PROCESSO_BLOQUEADOS_*` | [Bloqueio](#bloqueio) do estado |
| `_enforce_domain_seal`, Selagem de Domínio | Estado [selado](#selado) + `CAMPOS_SELADOS` |
| `SealedMutationQuerySet` | [WorkflowQuerySet](#workflowqueryset) |
| `gerar_documentos_automaticos_processo` | [Efeito](#efeito) `gerar_documento` |
| `SINCRONIZADORES_POR_TRANSICAO`, `sincronizar_relacoes_apos_transicao` | Efeito `propagar_status` |
| `'SUPRIMENTO' in tipo_pagamento_nome` | [Exceção de guarda](#excecao-de-guarda) com atributo explícito do tipo |
| Colunas `aprovado_por_*` / `parecer_*` das contingências | Transições condicionais + `TransicaoRegistro` |
| "Presidente" literal nos PDFs | [Cargo de assinatura](#cargo-de-assinatura) do papel |
| Grupos fixos em `setup_headstart` | [Mapeamento de papéis](#mapeamento-de-papeis) (`papeis.yaml`) |
| Uma view e um template por etapa de decisão | [Fila genérica](#fila-generica) |
