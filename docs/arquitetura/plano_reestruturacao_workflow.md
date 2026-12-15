# Plano de Reestruturação: Motor de Workflow Configurável

> **Status:** em execução. Fases 0–4 concluídas (motor, processo de pagamento, verbas indenizatórias,
> suprimento de fundos e retenções; também no motor: valor a receber e demanda de entrada). Fase 5
> (contingências, pendências e cancelamentos) em andamento.
> **Situação atual dos fluxos:** [Workflows configurados](../fluxos/workflows.md) e
> [Motor de Workflow](../desenvolvedor/motor_workflow.md).
> **Documento de origem:** [Avaliação de Escopo e Versatilidade](avaliacao_escopo_versatilidade.md).
> **Termos:** [Glossário do Workflow Configurável](glossario_workflow.md).
> **Objetivo em uma frase:** tirar estados, transições, guardas (*turnpikes*), bloqueios e papéis
> do código Python espalhado e colocá-los em definições declarativas validadas, executadas por um
> motor único, sem abrir mão do controle e da auditabilidade que hoje são o diferencial do GeCap.

---

## 1. Motivação

O GeCap impõe controle forte (transições validadas, selagem pós-pagamento, vínculo com Reinf),
mas esse controle está **codificado**, não **configurado**. A consequência é que qualquer órgão
com fluxo diferente do CRECI precisaria de *fork*, e mesmo o próprio CRECI depende de um
desenvolvedor para mudar uma etapa ou um papel.

O momento é favorável: o projeto está em **Pré-V1 com Clean Slate Protocol**
([Estado de Desenvolvimento](development_state.md)). A troca de `status` (FK) por `estado`
(código) não exige migração de dados agora; depois da V1, exigiria. **Este plano deve ser
concluído, ou ao menos ter as Fases 0–3 entregues, antes da V1.**

## 2. Princípios

1. **Mecanismo em código, política em dados.** Guardas e efeitos são funções Python nomeadas,
   tipadas e testadas. *Quais* guardas valem em *qual* transição, para *qual* papel, ficam na
   definição do workflow.
2. **Sem linguagem de regras.** Nada de expressões livres editadas no admin. Regra nova = guarda
   nova no catálogo, com teste, disponível para todos.
3. **Invariantes legais não são configuráveis.** Selagem pós-pagamento, conferência de
   comprovantes x valor líquido, completude de recolhimentos: são *guardas obrigatórias* ligadas
   em código e não removíveis por *overlay*.
4. **Falhar cedo.** Definição inválida (guarda inexistente, parâmetro errado, estado inalcançável,
   papel não mapeado) impede a aplicação de subir.
5. **Um caminho só.** Toda mudança de estado passa por `workflow.executar(...)`. Nenhum
   `obj.status = ...` fora do motor.
6. **Equivalência comportamental primeiro, flexibilidade depois.** Cada fase porta o
   comportamento atual exatamente; os testes existentes são a régua.

## 3. Inventário do estado atual

!!! note "Registro histórico"
    Esta seção descreve o código **antes** da reestruturação. Os mecanismos das linhas de `Processo`,
    verbas, suprimento, prestações e retenções já foram substituídos pelo motor (Fases 2–4).

Levantamento feito sobre o código atual (números aproximados, excluindo migrações):

### 3.1 Entidades com ciclo de vida

| Entidade | Mecanismo atual | Onde estão as regras |
|---|---|---|
| `Processo` | FK `StatusOpcoesProcesso` + `StatusProcesso` (TextChoices, 12 estados) | `verificar_turnpike` (`apps/pagamentos/validators.py`), `avancar_status`, `_enforce_domain_seal`, tuplas `STATUS_PROCESSO_*` |
| `Diaria`, `ReembolsoCombustivel`, `Jeton`, `AuxilioRepresentacao` | FK `StatusChoicesVerbasIndenizatorias` + `StatusVerbaDomainMixin.definir_status` | `verificar_turnpike_diaria` (dict), chamadas literais `definir_status("APROVADA")` |
| `SuprimentoDeFundos` | FK `StatusChoicesSuprimentoDeFundos` (migrado na Fase 4) | `apps/suprimentos/services/` |
| `PrestacaoContasSuprimento`, `PrestacaoContasDiaria` | `CharField` com `STATUS_CHOICES` (ABERTA/ENVIADA/ENCERRADA) | atribuição direta em `services/prestacao.py` |
| `RetencaoImposto` | FK `StatusChoicesRetencoes` | `get_or_create(status_choice__iexact="A RETER")` etc. |
| `ContingenciaProcessual`, `ContingenciaDiaria` | `CharField` `STATUS_CONTINGENCIA` + booleanos `exige_aprovacao_*` + colunas fixas por aprovador | `apps/pagamentos/views/helpers/contingencias.py` |
| `PendenciaProcessual` | FK `StatusOpcoesPendencia` | `get_or_create("A RESOLVER")` |
| `ReuniaoConselhoFiscal` | `StatusReuniaoConselho` (TextChoices) | views de conselho |
| `AssinaturaEletronica` | `CharField` `STATUS_CHOICES` | integração Autentique |

**Resultado: 9 mecanismos distintos de status para ~14 entidades.**

### 3.2 Pontos de contato

| Item | Quantidade |
|---|---|
| Arquivos (não-teste) que usam `StatusProcesso.` / `ProcessoStatus.` | ~32 |
| Arquivos (não-teste) que usam tuplas `STATUS_PROCESSO_*` | ~14 |
| Chamadas `get_or_create` / `__iexact` de status por string | ~85 |
| Chamadas `.avancar_status(` / `.definir_status(` | ~24 |
| Decorators `permission_required(` em views | ~213 |
| Templates que leem `opcao_status` / `status_choice` | ~25 |
| Arquivos de teste que referenciam status | ~31 |
| Grupos fixos em `setup_headstart` | 8 (Funcionário CAP, Supervisor CAP, Ordenador, Contador, Conselheiro Fiscal, Operador Retenções, 2x Suprimentos) |

### 3.3 Acoplamentos específicos a remover

- Strings de estado com semântica institucional (`"CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL"`).
- "Presidente" literal nos PDFs de verbas (`apps/verbas_indenizatorias/pdf_generators.py`).
- Colunas fixas por aprovador em `ContingenciaProcessual` (supervisor, ordenador, conselho, contadora).
- Uma FK por tipo de verba em `CancelamentoProcessual`.
- Propagação por lista fixa de querysets em `sincronizar_relacoes_apos_transicao`.
- Detecção de suprimento por substring (`'SUPRIMENTO' in tipo_pagamento_nome`) dentro do turnpike.
- Geração de termos por `if novo_status == ...` em `gerar_documentos_automaticos_processo`.

## 4. Arquitetura-alvo

### 4.1 Pacote

```
commons/workflow/
├── __init__.py          # API pública: get_workflow, executar, transicoes_disponiveis
├── engine.py            # Workflow, Transicao, Estado; execução transacional
├── definicao.py         # loader YAML, merge de overlays, validação (pydantic/dataclasses)
├── registro.py          # @guarda, @efeito, @condicao: registries por nome
├── guardas/             # catálogo de guardas genéricas
│   ├── documentos.py    # exige_documento, exige_relacao
│   ├── valores.py       # valor_positivo, valores_positivos, soma_confere
│   └── campos.py        # campo_preenchido, todos_verdadeiros
├── efeitos/             # gerar_documento, propagar_status, selar_documentos, criar_pendencia, notificar
├── papeis.py            # resolução papel → grupo/permissão/cargo
├── models.py            # TransicaoRegistro, ObjetoComWorkflow (mixin abstrato)
├── mixins.py            # WorkflowQuerySet (substitui SealedMutationQuerySet), integração save/clean
├── views.py             # view genérica de transição (POST) + partial de botões
├── templatetags/        # {% transicoes_disponiveis obj %}, {% rotulo_estado obj %}
├── checks.py            # Django system checks: valida todas as definições no startup
└── management/commands/
    ├── workflow_validar.py   # valida definições + overlays (CI)
    └── workflow_diagrama.py  # gera Mermaid de cada workflow para a documentação

workflows/                         # definições base, versionadas no repo
├── processo_pagamento.yaml
├── verba_indenizatoria.yaml       # compartilhado por diária, reembolso, jeton, auxílio
├── suprimento_fundos.yaml
├── prestacao_contas.yaml
├── retencao_imposto.yaml
├── contingencia.yaml
└── pendencia.yaml

deploy/<orgao>/workflows/*.override.yaml   # overlays por instalação (via settings.WORKFLOW_OVERLAY_DIR)
```

Guardas e efeitos **específicos de domínio** (ex.: `recolhimentos_completos`, que conhece
`RetencaoImposto`) ficam no app do domínio (`apps/retencoes/workflow_guardas.py`) e se registram
no mesmo registry. O motor não importa apps de domínio.

### 4.2 Esquema da definição

```yaml
workflow: processo_pagamento        # identificador
versao: 1                           # inteiro; incrementa a cada mudança de estados/transições
modelo: pagamentos.Processo         # app_label.Model

estados:
  <codigo>:
    rotulo: str                     # exibido na UI
    inicial: bool                   # exatamente um por workflow
    final: bool
    bloqueio: nenhum | formulario | somente_documentos | total
    selado: bool                    # campos sensíveis imutáveis
    fila: str | null                # agrupa em painel de fila
    cor: str | null                 # badge

transicoes:
  <codigo>:
    de: <estado> | [<estado>, ...] | "*"
    para: <estado>
    rotulo: str
    papel: <papel>                  # obrigatório
    quando: <condicao> | null       # filtra disponibilidade (não gera erro, apenas oculta)
    guardas: [ {<nome>: {params}} ] # geram mensagens de bloqueio
    efeitos: [ {<nome>: {params}} ] # executados após a transição, na mesma transação
    exige_justificativa: bool
    em_lote: bool                   # permitido em ações de lote
    confirmacao: str | null         # texto do modal de confirmação

papeis:                             # papéis usados neste workflow, com descrição
  <papel>: {descricao: str}
```

Mapeamento de papéis por instalação (fora dos workflows, um arquivo por órgão):

```yaml
# deploy/<orgao>/papeis.yaml
ordenador_despesa: {grupos: ["ORDENADOR(A) DE DESPESA"], cargo_assinatura: "Presidente"}
operador_contas_a_pagar: {grupos: ["FUNCIONARIO(A) CONTAS A PAGAR", "SUPERVISOR(A) CONTAS A PAGAR"]}
```

### 4.3 Overlays

```yaml
base: processo_pagamento@1
versao: 1                            # versão do overlay (o objeto grava "1+orgao.1")
remover_estados: [conselho_fiscal]
adicionar_estados: { ... }
alterar_estados: { pago_contabilizar: {rotulo: "Pago - Aguardando Contabilização"} }
remover_transicoes: [apreciar_conselho]
adicionar_transicoes: { ... }
alterar_transicoes: { contabilizar: {para: pendente_arquivamento} }
adicionar_guardas: { liquidar: [ {campo_preenchido: {campo: observacao}} ] }
```

Regras do merge: não é possível remover guardas obrigatórias; não é possível remover o estado
inicial; o resultado passa pela mesma validação da definição base.

### 4.4 Modelos

```python
class ObjetoComWorkflow(models.Model):            # mixin abstrato
    estado = models.CharField(max_length=50, db_index=True)
    workflow_versao = models.CharField(max_length=30)
    WORKFLOW: str                                 # nome do workflow, definido na subclasse
    class Meta:
        abstract = True

class TransicaoRegistro(models.Model):            # trilha única de transições
    content_type = models.ForeignKey(ContentType, on_delete=models.PROTECT)
    object_id = models.PositiveIntegerField()
    workflow = models.CharField(max_length=50)
    workflow_versao = models.CharField(max_length=30)
    transicao = models.CharField(max_length=50)
    estado_origem = models.CharField(max_length=50)
    estado_destino = models.CharField(max_length=50)
    usuario = models.ForeignKey(User, on_delete=models.PROTECT, null=True)  # null = sistema
    papel = models.CharField(max_length=50)
    justificativa = models.TextField(blank=True)
    dados = models.JSONField(default=dict)        # parâmetros relevantes, ex. valores conferidos
    criado_em = models.DateTimeField(auto_now_add=True, db_index=True)
    class Meta:
        indexes = [models.Index(fields=["content_type", "object_id", "criado_em"])]
```

Modelos **removidos** ao final: `StatusOpcoesProcesso`, `StatusChoicesVerbasIndenizatorias`,
`StatusChoicesSuprimentoDeFundos`, `StatusChoicesRetencoes`, `StatusOpcoesPendencia`, as colunas
`aprovado_por_*`/`parecer_*`/`data_*` das contingências e as FKs por verba de
`CancelamentoProcessual` (substituída por `GenericForeignKey` ou por um `TransicaoRegistro` do tipo
cancelamento).

### 4.5 API do motor

```python
wf = get_workflow(obj)                                   # resolve pela classe + versão gravada
wf.estado(obj) -> Estado                                 # rotulo, bloqueio, selado, fila
wf.transicoes_disponiveis(obj, usuario) -> list[Transicao]   # de + papel + quando
wf.verificar(obj, "autorizar") -> list[str]              # roda guardas sem executar (pré-visualização)
wf.executar(obj, "autorizar", usuario, justificativa=None, dados=None) -> obj
wf.executar_lote(qs, "autorizar", usuario) -> ResultadoLote   # por item, com relatório de falhas
wf.iniciar(obj, usuario)                                 # define estado inicial + registro
```

`executar` é transacional: `select_for_update`, valida origem/papel/`quando`, roda guardas
obrigatórias e configuradas, grava estado e `TransicaoRegistro`, roda efeitos. Erro de guarda
levanta `TransicaoBloqueada(erros)`; falha em efeito faz rollback de tudo.

Efeitos com I/O externo (notificação, envio para Autentique) são enfileirados com
`transaction.on_commit`, nunca executados dentro da transação.

### 4.6 Bloqueios e selagem

- `Estado.bloqueio` substitui `STATUS_PROCESSO_BLOQUEADOS_TOTAL`, `..._SOMENTE_DOCUMENTOS`,
  `..._BLOQUEADOS_FORM`. Formulários e views de edição consultam
  `wf.estado(obj).bloqueio`.
- `Estado.selado` substitui a checagem em `_enforce_domain_seal`. A lista de campos sensíveis
  continua no modelo (`CAMPOS_SELADOS`), porque é uma propriedade do dado, não do fluxo.
- Exceções de selagem (hoje `_CAMPOS_LIBERADOS_SYNC_SISCAC`) viram `CAMPOS_LIBERADOS_SELO` no
  modelo.
- `WorkflowQuerySet` bloqueia `update(estado=...)`, `bulk_update` em `estado` e similares,
  generalizando o `SealedMutationQuerySet` hoje duplicado em verbas e suprimentos.

### 4.7 Permissões

- Transições de estado: autorização **somente** pelo papel declarado na transição. Os decorators
  `permission_required` das *actions* de transição são removidos e a view genérica de transição
  consulta o motor.
- Painéis e telas de leitura: continuam com permissões Django, mas os códigos passam a ser
  derivados dos papéis (`papel.permissao_painel`), mantendo a
  [Matriz de Permissões](../governanca/matriz_permissoes.md) como fonte de verdade.
- `setup_headstart` passa a criar grupos a partir de `deploy/<orgao>/papeis.yaml`.

### 4.8 UI

- Partial `{% transicoes_disponiveis obj %}` desenha os botões: habilitados quando
  `verificar()` é vazio, desabilitados com tooltip listando os bloqueios quando não.
- Filas (`fila:` no estado) geram os painéis de fila genéricos, aproveitando
  `_iniciar_fila_sessao` / `_handle_queue_navigation` já existentes.
- Badges e filtros de status leem rótulos e cores da definição.
- `workflow_diagrama` gera um Mermaid por workflow, publicado em `docs/fluxos/`, sempre em
  sincronia com a definição real.

### 4.9 Guardas obrigatórias (não configuráveis)

| Workflow | Estado/transição | Guarda | Fundamento |
|---|---|---|---|
| processo_pagamento | qualquer transição para estado `selado` | `recolhimentos_completos` | Reinf / responsabilidade tributária |
| processo_pagamento | entrada em estado pago | `soma_confere` (comprovantes x líquido) | Integridade financeira |
| processo_pagamento | entrada em `aguardando_liquidacao` | `exige_documento` orçamentário com validade material | Lei 4.320/64, art. 60 (vedação de despesa sem empenho) |
| todos | estado `selado` | imutabilidade de `CAMPOS_SELADOS` | Trilha de auditoria |

Declaradas em código (`OBRIGATORIAS = {...}` no app de domínio), aplicadas pelo motor
independentemente da definição e listadas pelo `workflow_validar`.

### 4.10 Interface: catálogo de blocos montado por configuração

O motor só entrega versatilidade real se a **interface** também for montada a partir da definição.
O modelo é o dos ERPs parametrizáveis: um **catálogo de blocos prontos** (telas, guardas, efeitos)
que a configuração de cada órgão **monta** no seu fluxo. Uma etapa que existe na configuração
aparece na interface; uma etapa removida desaparece; nenhum órgão "configura um painel".

#### 4.10.1 Três camadas de reuso

| Camada | O que é | Como se adapta por órgão | Exemplos |
|---|---|---|---|
| **Genérica** | Uma única tela atende qualquer etapa de decisão | Totalmente por configuração: título, campos, botões, papel | Autorização, parecer jurídico, contabilização, controle interno, vistos |
| **Parametrizável** | Tela especializada com contrato declarado | Posição no fluxo, papel, rótulo, guardas extras | Empenho, liquidação/ateste, lançamento bancário, comprovantes, conselho fiscal |
| **Fixa de domínio** | Regras que nenhum órgão deve alterar | Não configurável | Reinf, cálculo de retenções, selagem pós-pagamento |

#### 4.10.2 Etapas de decisão: fila e tela genéricas

Todo estado com `fila:` ganha automaticamente:

- **Painel de fila**: processos naquele(s) estado(s), filtros, seleção em lote (sobre
  `render_filtered_list` e `layouts/base_list.html`);
- **Link na sidebar**, visível só para quem tem o papel de alguma transição que sai do estado,
  com contador;
- **Tela de decisão**: o hub de detalhe do processo (somente leitura, Hub-and-Spoke) + navegação
  de fila (`FilaRevisao`, `_revisao_fila_nav.html`) + botões das transições disponíveis + campos
  declarados em `formulario:` (sobre `layouts/base_review.html`).

```yaml
estados:
  em_analise_juridica:
    rotulo: "Em Análise Jurídica"
    fila: {titulo: "Pareceres Jurídicos", icone: bi-bank}
transicoes:
  emitir_parecer:
    de: em_analise_juridica
    para: enviado_autorizacao
    papel: assessor_juridico
    formulario:
      - {campo: parecer, tipo: texto_longo, obrigatorio: true}
      - {anexo: "PARECER JURÍDICO", obrigatorio: false}
  devolver_juridico:
    de: em_analise_juridica
    para: a_pagar_pendente
    papel: assessor_juridico
    exige_justificativa: true
```

Campos de `formulario:` são gravados em `TransicaoRegistro.dados` (JSON); anexos viram
documentos comuns do processo. **Nenhuma coluna nova, nenhuma migração** para criar uma etapa de
decisão. Tipos de campo suportados (catálogo fechado): `texto`, `texto_longo`, `data`, `valor`,
`escolha` (lista fixa), `booleano`, `anexo`.

**Painéis que agrupam vários estados.** Hoje alguns painéis mostram mais de um estado (Contas a
Pagar: 4; Autorização: enviado + autorizado; Lançamento: autorizado + lançado). A definição
admite painéis explícitos que agrupam estados em abas:

```yaml
paineis:
  contas_a_pagar:
    titulo: "Contas a Pagar"
    estados: [a_pagar_pendente, enviado_autorizacao, autorizado, lancado]
    tela: contas_a_pagar          # opcional: tela registrada; sem ela, usa a fila genérica com abas
```

#### 4.10.3 Etapas de trabalho: telas registradas com contrato

Telas que fazem trabalho específico (lançar notas, atestar, registrar comprovante, montar pauta)
continuam em código, mas **deixam de conhecer seus vizinhos**. Registram-se por nome, declaram o
que exigem e o que produzem, e recebem do motor a etapa que estão servindo:

```python
@tela_registrada(
    "liquidacao",
    requer_marcos=["empenhado"],     # só faz sentido depois do empenho
    produz_marco="liquidado",         # após concluída, o processo conta como liquidado
)
def painel_liquidacoes_view(request, etapa):
    qs = DocumentoFiscal.objects.filter(processo__estado__in=etapa.estados)
    if not etapa.usuario_e_supervisor(request.user):          # papel vem da configuração
        qs = qs.filter(liquidacao__fiscal_contrato=request.user)
    ...
    # o botão "Concluir ateste" chama a transição que a configuração define a partir deste
    # estado, seja qual for o destino nesta instalação
```

No YAML, o estado aponta a tela: `aguardando_liquidacao: {tela: liquidacao, marco: liquidado}`.
Se nenhum estado de uma instalação referenciar `tela: liquidacao`, o link some da sidebar e a URL
responde "não disponível nesta instalação". O código permanece instalado e dormente.

**Validação de contratos no startup:** para cada tela usada, todo caminho do estado inicial até
ela precisa passar pelos marcos em `requer_marcos`. Uma configuração que coloque "registrar
comprovante" antes de "lançamento" não sobe.

#### 4.10.4 Sidebar gerada

`commons/templates/partials/sidebar.html` divide-se em duas partes:

- **Fixa:** módulos que não são etapas (Credores, Pendências, Devoluções, Contingências,
  Retenções, Reinf, Verbas, Suprimentos, SISCAC, Relatórios, Auditoria).
- **Gerada:** `{% etapas_do_usuario "processo_pagamento" %}` percorre estados/painéis em ordem de
  fluxo e mostra os que o usuário pode operar, com contador, apontando para a fila genérica
  (`/fluxo/<workflow>/<estado>/`) ou para a URL da tela registrada.

#### 4.10.5 Regra anti-acoplamento

O catálogo só permanece reutilizável enquanto cada bloco ignora os outros.

- Telas e guardas falam **apenas** com o motor e com **marcos**, nunca com nomes de estado.
- Teste de CI falha se um código de estado aparecer como string fora de `workflows/*.yaml`,
  overlays e testes.
- Correção de caso de borda que exija "se estiver no estado X" vira guarda, condição `quando:` ou
  parâmetro da tela, nunca `if` dentro da view.

### 4.11 Avaliação de adequação das telas atuais

Levantamento sobre `apps/*/views/` (linhas de código, referências a status fixos, checagens de
permissão fixas):

| Módulo de views | LOC | Ref. status fixos | Permissões fixas | Templates |
|---|---|---|---|---|
| pagamentos/pre_payment/cadastro | 1150 | 11 | 19 | 5 |
| pagamentos/pre_payment/empenho | 248 | 2 | 6 | 1 |
| pagamentos/pre_payment/liquidacoes | 138 | 3 | 4 | 1 |
| pagamentos/payment/contas_a_pagar | 141 | 4 | 6 | 1 |
| pagamentos/payment/autorizacao | 91 | 6 | 6 | 1 |
| pagamentos/payment/lancamento | 130 | 6 | 6 | 1 |
| pagamentos/payment/comprovantes | 495 | 4 | 7 | 1 |
| pagamentos/post_payment/conferencia | 157 | 5 | 8 | 2 |
| pagamentos/post_payment/contabilizacao | 151 | 6 | 9 | 2 |
| pagamentos/post_payment/conselho + reunioes | 358 | 9 | 18 | 5 |
| pagamentos/post_payment/arquivamento | 137 | 4 | 8 | 2 |
| pagamentos/support/contingencia | 254 | 2 | 10 | 2 |
| pagamentos/views/helpers | 1249 | 9 | 3 | — |
| verbas/diarias | 1460 | 9 | 60 | 18 |
| verbas/reembolsos, jetons, auxilios | 447 | 9 | 34 | 12 |
| suprimentos | 547 | 1 | 19 | 7 |
| retencoes | 510 | 0 | 12 | 3 |

#### 4.11.1 Achado principal: a camada genérica já existe pela metade

Os helpers de `apps/pagamentos/views/helpers/` já são **proto-genéricos**: recebem status de
origem, destino, permissão, mensagens e redirecionamento como parâmetros.

| Helper existente | Papel no desenho-alvo |
|---|---|
| `_processar_acao_lote` (`payment_builders.py`) | Núcleo de `executar_em_lote` |
| `_aprovar_processo_view`, `_recusar_processo_view` (`workflows.py`) | Botões da tela de decisão genérica |
| `_processo_fila_detalhe_view`, `FilaRevisao`, `_iniciar_fila_sessao`, `_handle_queue_navigation` | Tela de decisão + navegação de fila |
| `render_filtered_list` (`commons/shared/views.py`) | Painel de fila genérico |
| `layouts/base_review.html`, `base_list.html`, `base_batch.html` | Templates da fila e da decisão genéricas |
| `_revisao_fila_nav.html`, `_documento_preview_widget.html` | Partials reaproveitados como estão |

O problema não é falta de genericidade, é que **cada view passa os parâmetros fixos** em vez de
lê-los da definição. Exemplo: `conferencia/` e `contabilizacao/` têm estrutura idêntica (panels,
reviews, actions); seus templates de painel diferem em ~35 linhas após normalizar nomes, e os de
revisão em ~34. Estimativa: **70–80% da tela de decisão genérica já está escrita**; falta trocar a
fonte dos parâmetros.

#### 4.11.2 Classificação por tela

| Tela atual | Camada-alvo | Prontidão | Acoplamentos a remover | Ação |
|---|---|---|---|---|
| Autorização | Genérica (painel com 2 abas) | **Alta** | status origem/destino, permissão | Substituir por fila genérica; apagar view e template |
| Conferência | Genérica + efeito `selar_documentos` | **Alta** | idem; não tem transição de recusa | Fila genérica; **adicionar** devolução (lacuna atual) |
| Contabilização | Genérica | **Alta** | idem | Fila genérica; apagar view e template |
| Arquivamento | Genérica + efeito `consolidar_arquivo` | **Alta** | status fixo, tratamento de erro próprio | Fila genérica; erro do efeito vira mensagem padrão |
| Contas a Pagar | Registrada (painel multi-estado, 4 abas) | Média | `STATUS_PROCESSO_CONTAS_A_PAGAR`, template de 412 linhas | `tela: contas_a_pagar` lendo estados do painel |
| Lançamento bancário | Registrada | Média | 2 status fixos, fila em sessão própria | Contrato `requer_marcos: [autorizado_pagamento]` |
| Comprovantes | Registrada | Média | 4 status fixos | Contrato `produz_marco: pago` |
| A Empenhar / Empenho | Registrada | Média | status fixo, avanço fixo para liquidação | Contrato `produz_marco: empenhado` |
| Liquidações/Atestes | Registrada | Média | permissão de backoffice fixa | Contrato `requer_marcos: [empenhado]`, `produz_marco: liquidado` |
| Conselho Fiscal + Reuniões | Registrada | Média | 9 status fixos, pauta específica | Manter como tela registrada (específica de conselhos) |
| Cadastro de processo | Registrada (criação) | Média | status inicial fixo (`definir_status_inicial`) | `wf.iniciar(obj)`; estado inicial vem da definição |
| Contingências (processo e diária) | Workflow próprio + fila genérica | Baixa | colunas fixas por aprovador, duplicação processo x diária | Fase 5: workflow `contingencia` condicional, tela única |
| Diárias (autorização, prestação) | Registradas + genérica | Baixa | 60 checagens de permissão, 18 templates, status literais | Fase 3: autorização vira fila genérica; prestação unificada |
| Prestação de contas (diária x suprimento) | Registrada única | Baixa | duas implementações paralelas | Unificar sobre workflow `prestacao_contas` |
| Reembolsos, Jetons, Auxílios | Genérica | Média | estrutura repetida 3x | Fila genérica parametrizada por modelo |
| Painel geral (home) | Transversal | Alta | lê `status__opcao_status` | Filtro e badge por `estado`/rótulo |
| Retenções, Reinf, Credores, SISCAC, Devoluções | Fora do workflow | — | — | Sem mudança estrutural (apenas leitura de marcos onde filtram por status) |

#### 4.11.3 Cobertura de sequências prováveis

Sequências que outros órgãos tendem a pedir e como o catálogo atual (após refit) as atende:

| Necessidade | Coberta? | Como |
|---|---|---|
| Inserir parecer jurídico / controle interno / visto do gestor | **Sim** | Etapa de decisão genérica com `formulario:` |
| Remover etapa de envio para autorização | **Sim** | Overlay; `autorizar` parte de `a_pagar_pendente` |
| Remover apreciação do conselho fiscal | **Sim** | Overlay; contabilização segue direto para arquivamento |
| Dupla autorização (ordenador + tesoureiro) | **Sim** | Duas etapas de decisão em sequência |
| Alçada por valor (acima de R$ X exige diretoria) | **Sim, após o motor** | `quando: {campo: valor_liquido, maior_que: X}` em transições paralelas |
| Ateste feito na própria autorização (órgão pequeno) | **Parcial** | Guarda `todos_verdadeiros` + `marco: liquidado` em outro estado; a tela de liquidação deixa de aparecer, mas o ateste nota a nota exige a tela registrada ou campo no `formulario:` |
| Assinatura eletrônica como etapa (aguardar assinaturas) | **Não** | Hoje `AssinaturaEletronica` é lateral e o painel está "em construção". Requer efeito `solicitar_assinatura` + transição automática por webhook. Candidata a bloco novo |
| Prazos/SLA por etapa e alertas | **Não** | Fora de escopo (seção 9); o esquema reserva `prazo_dias` |
| Rateio por centro de custo | **Não** | Exige tela de trabalho nova (bloco novo, uma vez, reutilizável) |
| Etapas anteriores ao empenho (requisição, licitação) | **Não, por desenho** | Pertencem ao SEI/SGPe; integração por NUP |

#### 4.11.4 Lacunas e assimetrias encontradas

- **Conferência não tem devolução**: só aprova. Na fila genérica, toda etapa de decisão deve ter
  ao menos uma transição de retorno declarada (validação pode exigir).
- **Contingências duplicadas** (`ContingenciaProcessual` x `ContingenciaDiaria`, views
  `support/contingencia` x `diarias/.../contingencia`).
- **Prestação de contas duplicada** (diárias x suprimentos), com filas de revisão em sessão
  implementadas duas vezes.
- **Três módulos de verbas quase idênticos** (reembolsos, jetons, auxílios: ~140 LOC e 4
  templates cada).
- **Permissões espalhadas**: 60 checagens só em `verbas/diarias`. Após o motor, transições usam
  papel; restam permissões de leitura de painel.

#### 4.11.5 Conclusão da avaliação

As telas atuais **cobrem o esqueleto legal inteiro** (empenho → liquidação → autorização →
pagamento → conferência → contabilização → apreciação → arquivo) e quatro delas (autorização,
conferência, contabilização, arquivamento) **colapsam na fila genérica**, reduzindo código. O
trabalho é de **refit, não de reescrita**: remover status, permissões e próximos passos fixos de
cada tela e ler esses parâmetros da definição. Os blocos novos realmente necessários são três: a
tela de decisão genérica com `formulario:` (que já existe a 70–80% nos helpers), a etapa de
assinatura eletrônica e o registro de telas com contrato.

## 5. Fases

Cada fase termina com a suíte inteira verde e pode ser mesclada isoladamente.

### Fase 0: Preparação e decisões (curta)

- ADRs: (a) motor próprio vs. biblioteca; (b) YAML no repo vs. definição em banco;
  (c) granularidade de versão; (d) guardas obrigatórias (lista acima).
- Congelar o comportamento atual: revisar `tests/fluxos/test_pagamentos_fluxo_feliz.py`,
  `test_pagamentos_excecoes.py`, `test_diarias.py`, `test_suprimentos.py`, `test_retencoes.py` e
  `tests/rbac/test_matriz_permissoes.py`; completar casos faltantes de transição inválida e de
  bloqueio por estado.
- Teste de caracterização gerado: para cada par (estado origem, estado destino) do `Processo`,
  registrar se hoje é aceito e com quais mensagens. Vira a régua da Fase 2.
- Limpeza preliminar: remover `fix_all.py`, `map_urls.py`, `fix_namespaces.py`, arquivos `=X.Y.Z` na
  raiz e os aliases legados `PROCESSO_STATUS_*`.

**Critério de aceite:** ADRs aprovados; matriz de caracterização gerada e versionada.

**Achados da execução (2026-12-06):**

- ADRs 0001–0004 registrados em [`adr/`](adr/index.md) (status: Proposto).
- Caracterização em `tests/integridade/test_caracterizacao_workflow_processo.py`, com snapshots em
  `tests/integridade/snapshots/`:
    - `turnpike_processo.json`: o modelo só bloqueia **4 pares** de status
      (A EMPENHAR → AGUARDANDO LIQUIDAÇÃO, AGUARDANDO LIQUIDAÇÃO → A PAGAR - PENDENTE,
      PENDENTE → ENVIADO, LANÇADO → PAGO - EM CONFERÊNCIA). Qualquer outro par passa por
      `avancar_status` sem objeção; a origem é conferida apenas nas views.
    - `transicoes_processo_acoes.json`: grafo de 15 transições extraído das views/serviços.
      Quatro delas (empenho, liquidação, comprovantes, arquivamento) conferem a origem por `if`
      manual ou não conferem; cancelamento e status inicial gravam o status diretamente, fora de
      `avancar_status`.
- **BUG-058 (S1-CRÍTICA)** registrado: `registrar_empenho_action` não confere a origem e devolve
  processo autorizado, pago ou **arquivado** para AGUARDANDO LIQUIDAÇÃO.
- Limpeza feita: scripts avulsos e arquivos `=X.Y.Z` da raiz, aliases `PROCESSO_STATUS_*`. O alias
  `ProcessoStatus` (337 usos) permanece até a Fase 2, que o elimina junto com o enum.

### Fase 1: Motor (sem domínio)

- Implementar `commons/workflow` (engine, definição, registro, modelos, checks, comandos).
- Guardas e efeitos genéricos com testes unitários isolados.
- Workflow de exemplo apenas em testes (modelo de teste), cobrindo: transição válida, origem
  inválida, papel ausente, `quando` falso, guarda bloqueando, efeito com rollback, lote parcial,
  overlay (adicionar/remover/alterar), overlay tentando remover guarda obrigatória, definição
  inválida derrubando o system check, versionamento (objeto antigo resolvido na versão antiga).

**Critério de aceite:** cobertura ≥ 95% em `commons/workflow`; nenhum app de domínio alterado.

**Achados da execução (2026-12-06):**

- Motor implementado em `commons/workflow` (app `workflow`): definição + overlays + papéis da
  instalação (`definicao.py`, `carregador.py`), catálogo de blocos (`registro.py`, guardas e
  condições nativas em `guardas/`), motor transacional (`engine.py`), `TransicaoRegistro` e mixin
  `ObjetoComWorkflow` (`models.py`), system check `workflow.E001`, comandos `workflow_validar` e
  `workflow_diagrama`. Guia: [Motor de Workflow](../desenvolvedor/motor_workflow.md).
- 94 testes em `commons/workflow/tests/` com modelos próprios; cobertura do pacote ≈ 99%.
- `workflow_validar` adicionado ao CI (`deploy.yml`, passo 3b). `PyYAML` em `requirements.txt`.
- Ajuste no teste de integridade de permissões: strings iguais ao módulo de um app instalado
  (`"commons.workflow"`) não são mais tomadas por permissão.
- Decisões de implementação a revisar: superusuário tem todos os papéis (coerente com
  `has_perm`); `executar_lote` é item a item (falha de um não desfaz os demais, diferente do
  `atualizar_status_em_lote` atual, que é tudo-ou-nada; a escolha por transição fica para a
  Fase 2); `quando:` e `exceto_se:` aceitam listas de condições (todas precisam valer).

### Fase ponte (antes da Fase 2): a definição governa a interface

Concluída. `workflows/processo_pagamento.yaml` existe e é validado no `manage.py check`
(`workflow.E001`) e por `workflow_validar` (12 estados, 16 transições, 6 papéis), mas
**`Processo.status` continua sendo o FK de catálogo** e as regras de `verificar_turnpike` não
mudaram. A definição só decide o que é apresentação:

- **Painéis** (`paineis:` no YAML, `Painel` em `commons/workflow/definicao.py`): título, estados,
  papel, rota, ícone, seção do menu e `menu: false` para telas abertas de outro lugar. Overlays
  aceitam `adicionar_paineis`, `alterar_paineis` e `remover_paineis`.
- **Filas**: as views de contas a pagar, a empenhar, autorização, comprovantes, conferência,
  contabilização, conselho e arquivamento filtram com
  `filtro_painel(PROCESSO_PAGAMENTO, "<painel>")` (`commons/ui/fluxo.py`), que compara o rótulo
  do estado com `status__opcao_status` sem diferenciar maiúsculas.
- **Cores**: `Estado.cor` (uma das cores do Bootstrap em `CORES`) alimenta `{% status_badge %}`;
  as regras por palavra-chave de `commons/ui/status.py` ficam para os rótulos fora da definição.
- **Sidebar** (seção 4.10.4): `{% etapas_do_usuario "processo_pagamento" "<secao>" %}`
  (`commons/templatetags/ui_fluxo.py`) lista os painéis de menu que o usuário opera (papel com
  permissões ou grupos; papel sem nenhum dos dois vale para qualquer usuário autenticado), com o
  total de processos de cada um, numa única consulta agregada por requisição. Entrou o painel de
  autorização para ordenadores; quem não opera uma etapa deixa de vê-la no menu.

`tests/integridade/test_workflow_processo.py` impede a divergência enquanto as duas fontes
coexistirem: todo `StatusProcesso` tem estado com o mesmo rótulo; os bloqueios coincidem com
`STATUS_PROCESSO_BLOQUEADOS_TOTAL`, `_SOMENTE_DOCUMENTOS` e `_BLOQUEADOS_FORM`; o painel de contas a
pagar é `STATUS_PROCESSO_CONTAS_A_PAGAR`; toda rota de painel existe. Na Fase 2 o passo 1 abaixo
já está feito, e trocar a fonte do estado (FK → `ObjetoComWorkflow.estado`) muda só
`CAMPO_STATUS` e `filtro_painel`, não as telas.

### Fase 2: `Processo` (o caso mais difícil primeiro) — concluída

1. Escrever `workflows/processo_pagamento.yaml` reproduzindo os 12 estados e as transições hoje
   aceitas (inclusive as de devolução usadas por `registrar_recusa_processo`).
2. Portar cada bloco de `verificar_turnpike` para guardas registradas
   (`exige_documento`, `exige_relacao`, `todos_verdadeiros`, `valores_positivos`,
   `valor_positivo`, `recolhimentos_completos`, `soma_confere`).
3. Portar `gerar_documentos_automaticos_processo` para efeitos `gerar_documento` e
   `SINCRONIZADORES_POR_TRANSICAO` para efeitos `propagar_status`.
4. `Processo` herda `ObjetoComWorkflow`; remover FK `status`; resetar banco (Clean Slate).
5. Substituir `avancar_status`, `_atribuir_status_manual`, `definir_status_inicial`,
   `exigir_status_origem`, `aprovar_processo_por_id`, `registrar_recusa_processo` por chamadas ao
   motor. `converter_para_extraorcamentario` vira transição própria.
6. Substituir tuplas `STATUS_PROCESSO_*` por consultas a `bloqueio`/`selado`/`fila`
   (~14 arquivos) e `StatusProcesso.X` por códigos de estado (~32 arquivos).
7. Templates (~25) passam a usar `rotulo_estado`.
8. Remover o substring `'SUPRIMENTO'`: `exceto_se` passa a usar um atributo explícito do
   `TiposPagamento` (ex.: `dispensa_conferencia_comprovantes`).

9. Console de configuração somente leitura (seção 8.1).

**Critério de aceite:** matriz de caracterização idêntica; fluxos feliz/exceções verdes;
`grep` não encontra mais `StatusOpcoesProcesso`, `STATUS_PROCESSO_`, `opcao_status` fora de migrações.

#### Resultado da Fase 2

Concluída, exceto os passos 8 e 9. `Processo` herda `ObjetoComWorkflow`
(`WORKFLOW = "processo_pagamento"`): `estado` guarda o código do estado e só muda pelo motor.
`save()` recusa mudar `estado` fora de uma transição e `WorkflowQuerySet` recusa
`update(estado=...)`.

- **Migração, não reset.** `apps/pagamentos/migrations/0009_processo_estado_workflow.py` cria
  `estado` e `workflow_versao` e copia o rótulo do status gravado para o código do estado
  (`ROTULO_PARA_ESTADO`; o extinto "PAGO - EM CONTABILIZAÇÃO" vira `pago_a_contabilizar`). Só
  depois remove a FK e o modelo `StatusOpcoesProcesso`. Um rótulo desconhecido em `Processo`
  interrompe a migração com a lista dos valores; no histórico, ele fica vazio.
- **Guardas** (`apps/pagamentos/workflow_regras.py`), com as mensagens do turnpike copiadas sem
  mudança:
  - `documento_orcamentario_valido` (empenhar);
  - `notas_fiscais_aptas` (avançar para pagamento);
  - `valor_positivo` sobre `valor_liquido` (enviar para autorização);
  - `recolhimentos_impostos_completos`, `exige_documento_do_tipo` e
    `comprovantes_somam_valor_liquido` (registrar comprovante).
- **Efeitos**:
  - `gerar_termo_processo` gera o termo de autorização, o de contabilização e o de auditoria;
  - `integrar_dominios_vinculados` gera os documentos relacionados e sincroniza verbas,
    suprimentos e retenções.
- **Estados de entrada** (`entrada: true`, novo no motor): o processo nasce em `a_empenhar`
  (inicial) ou em `a_pagar_pendente_autorizacao`. Esse segundo caminho cobre o processo
  extraorçamentário, o agrupamento de verbas e o de impostos. `Processo.objects.create(estado=...)`
  chama `iniciar_fluxo` e registra o início na trilha.
- **Transições novas**:
  - `encerrar_prestacao_suprimento`: papel `gestor_suprimentos`, só para processos de suprimento
    (removida em 2026-12: o suprimento passou a ser pago pela esteira normal antes da prestação, e
    `conferir` ganhou a guarda `prestacao_suprimento_encerrada`; ver docs/fluxos/suprimento_fundos.md);
  - `cancelar_por_vinculo`: papel `cancelamento_vinculado`, usado quando cancelar a última verba ou
    o suprimento cancela o processo.

  O YAML vigente tem 18 transições e 8 papéis.
- **Views e serviços** nomeiam a transição: `transicionar("autorizar", usuario)`,
  `_aprovar_processo_view(..., transicao=...)`, `registrar_recusa_processo(..., transicao=...)`. O
  papel, as guardas, os efeitos e a trilha (`TransicaoRegistro`) vêm do motor.
- **Bloqueio de edição**: `processo.bloqueio` (do estado) substitui as tuplas
  `STATUS_PROCESSO_BLOQUEADOS_*`. `rotulo_estado` substitui `status.opcao_status` nos templates,
  PDFs e relatórios.
- **Carga de dados**: `commons/workflow/carga.posicionar(obj, estado)` grava o estado sem
  transição e registra `transicao="__carga__"`. Ela existe só para fixtures, testes e o gerador de
  dados do desenvolvedor.

Desvios do plano original, a revisar:

- **`EstadoProcesso` continua como catálogo tipado dos códigos.** É um `TextChoices`: o valor é o
  código e o rótulo é o do YAML. As tuplas viraram `ESTADOS_PROCESSO_*` (contas a pagar, pagos,
  pagos e posteriores, pré-autorização). `tests/integridade/test_workflow_processo.py` exige que
  códigos e rótulos sejam iguais aos do YAML. Assim, o código Python compara com
  `EstadoProcesso.X` em vez de strings soltas.
- **Passo 8 parcial.** O substring `SUPRIMENTO` saiu do Python, mas foi para o YAML
  (`exceto_se: campo_contem`), e não para um atributo do `TiposPagamento`.
- **Passo 9 não feito**: o console de configuração.
- **Ações em lote continuam tudo-ou-nada** (`executar_transicao_em_lote`): se o motor recusar um
  processo, nenhum muda. `Workflow.executar_lote`, que vai item a item, não é usado.
- **Encerrar a prestação do suprimento** antes levava o processo a "PAGO - EM CONFERÊNCIA" a partir
  de qualquer status, sem turnpike. Agora só sai dos estados anteriores ao pagamento. Um processo
  já pago ou adiante não volta; o fechamento só encerra o suprimento.
- **`opcao_status` continua existindo** no catálogo de pendências (`StatusOpcoesPendencia`), que é
  da Fase 5. Para o processo, o `grep` do critério de aceite está limpo.

Caracterização (`tests/integridade/test_caracterizacao_workflow_processo.py`):

- O snapshot da Fase 0 (`turnpike_processo.json`) ficou congelado como régua. Um teste prova que
  cada bloqueio antigo aparece na transição de mesma origem e destino. A única exceção é
  `encerrar_prestacao_suprimento`, cujo caminho antigo não passava pelo turnpike.
- Dois snapshots novos registram o comportamento atual:
  - `guardas_processo.json`: transição × origem × cenário de lastro;
  - `transicoes_processo_acoes.json`: que função aciona que transição, sob qual permissão.
- Outro teste exige que toda transição nomeada no código exista e que toda transição do YAML
  tenha uma ação que a acione.

Testes novos ficam em `tests/fluxos/test_processo_no_motor.py`: estado protegido, `posicionar`,
as duas transições novas e a migração 0009, com rótulo conhecido, extinto e desconhecido.

### Fase 3: Verbas indenizatórias — concluída

- `workflows/verba_indenizatoria.yaml` compartilhado por `Diaria`, `ReembolsoCombustivel`,
  `Jeton`, `AuxilioRepresentacao` (mesmo dict de transições hoje).
- Diferenças por tipo via overlay interno ou `quando` (ex.: diária com prestação de contas).
- Remover `StatusVerbaDomainMixin`, `StatusChoicesVerbasIndenizatorias`,
  `verificar_turnpike_diaria` e as chamadas literais `definir_status("APROVADA")`.
- `PrestacaoContasDiaria` → `workflows/prestacao_contas.yaml`.
- "Presidente" nos PDFs → `papel("ordenador_despesa").cargo_assinatura`.

**Critério de aceite:** `tests/fluxos/test_diarias.py`, `test_cancelamento_verbas.py` verdes;
propagação de "PAGA" coberta via efeito.

#### Resultado da Fase 3

Concluída. As quatro verbas herdam `VerbaComWorkflow` (`ObjetoComWorkflow` com
`WORKFLOW = "verba_indenizatoria"` e `INICIAR_AO_CRIAR = True`): a verba nasce em `rascunho` ao ser
salva pela primeira vez, e o início fica na trilha. `PrestacaoContasDiaria` usa
`workflows/prestacao_contas.yaml` (`aberta` → `encerrada` → `aceita`).

- **Motor: transições automáticas.** `automatica: true` marca a transição que só o sistema executa
  (`executar(..., automatica=True)`): não confere papel, não aparece em `transicoes_disponiveis` e
  é recusada para um usuário. Uma transição comum também é recusada com `automatica=True`. A trilha
  grava `papel="__automatica__"` e o usuário que disparou a cadeia. `modelo:` aceita lista, para um
  workflow compartilhado por vários modelos.
- **Diferenças por tipo** via `quando` (`verba_e_diaria`, `verba_nao_e_diaria`): só a diária passa
  por `enviada_pagamento` (agrupamento e vínculo); jeton, reembolso e auxílio são vinculados pelo
  próprio cadastro e são pagos por `pagar_vinculo_direto`, de qualquer estado anterior ao pagamento.
- **Propagação de "PAGA" por efeito.** O efeito `pagar_verbas_vinculadas` está nas cinco transições
  do processo que levam a um estado pago (`registrar_comprovante`, `encerrar_prestacao_suprimento`,
  `conferir`, `recusar_contabilizacao`, `recusar_conselho`) e executa `pagar` ou
  `pagar_vinculo_direto` em cada verba ainda não paga nem cancelada. Uma diária fora do fluxo recusa
  a transição e a baixa inteira é desfeita. O sincronizador de verbas saiu de
  `SINCRONIZADORES_POR_TRANSICAO`.
- **Removidos**: `StatusVerbaDomainMixin`, `StatusChoicesVerbasIndenizatorias` (e o registro no
  admin), `verificar_turnpike_diaria`, `TRANSICOES_DIARIA`, `Diaria.avancar_status`,
  `definir_status` e as constantes `STATUS_VERBA_*`. `EstadoVerba` (`TextChoices`, código e rótulo
  do YAML) é o catálogo tipado dos códigos, como `EstadoProcesso`.
- **Migração, não reset.** `apps/verbas_indenizatorias/migrations/0004_estado_workflow.py` copia o
  rótulo gravado para o código; verba sem status ("Em Aberto") vira `rascunho`, e o antigo
  "CANCELADA - ANULADA" do jeton vira `cancelado`. Rótulo desconhecido interrompe a migração.
- **Cancelamento** (`cancelar_verba`) executa a transição `cancelar` com a justificativa; a origem
  vem do YAML em vez do turnpike.
- **PDFs**: PCD e SCD usam `papel("ordenador_despesa").cargo_assinatura` (Presidente no YAML base).
- **Admin**: `estado` e `workflow_versao` são só leitura.

Desvios e mudanças de comportamento, a revisar:

- **Solicitar e autorizar ficaram restritos à origem** (`rascunho` e `solicitada`). Jeton,
  reembolso e auxílio aceitavam a ação a partir de qualquer status; a tela já só mostrava o botão
  nesses estados.
- **Arestas sem ação ficaram de fora** (APROVADA → SOLICITADA, ENVIADA → APROVADA), seguindo o
  diagrama de `docs/fluxos/diarias.md`. `rejeitar` existe no YAML, ainda sem tela.
- **"Só o proponente autoriza a diária"** continua na view: guardas não recebem o usuário.
- **`gestor_verbas` reúne as quatro permissões de gestão**; as telas mantêm o
  `@permission_required` do tipo de verba.
- **Prestação: estado `aceita` novo.** Impede aceitar duas vezes; a prestação encerrada também pode
  ser aceita (antes só a aberta mostrava o botão).
- **Badge**: verba sem estado aparecia como "Em Aberto"; agora é RASCUNHO, com a cor do YAML.
- **Correção encontrada no caminho**: a baixa de um processo com diárias falhava ao anexar a PCD,
  porque os documentos de verbas eram procurados no catálogo de geradores do pagamento.
  `gerar_anexo_por_tipo` aceita `registry=` e a integração de verbas passa o seu. O recibo de jeton
  anexado na baixa exige `ORGAO_NOME_COMPLETO` configurado.

Testes: `tests/integridade/test_workflow_verbas.py` (EstadoVerba igual ao YAML, toda transição
comum tem ação, só as de pagamento são automáticas, toda entrada do processo em PAGO dispara o
efeito); `tests/fluxos/test_verbas_no_motor.py` (prestação e migração 0004);
`test_diarias.py::...test_registrar_comprovante_paga_as_verbas_pelo_efeito` (baixa real do processo
pelo motor); `apps/pagamentos/tests/test_verbas_status_domain_method.py` reescrito para o motor.

### Fase 4: Suprimentos e retenções — concluída

- `suprimento_fundos.yaml`, `prestacao_contas.yaml` (reuso), `retencao_imposto.yaml`.
- Remover `StatusChoicesSuprimentoDeFundos`, `StatusChoicesRetencoes` e os `get_or_create` por
  string (~85 ocorrências somando todas as fases).
- Unificar `SealedMutationQuerySet` (duplicado em verbas e suprimentos) em `WorkflowQuerySet`.

**Critério de aceite:** `test_suprimentos.py`, `test_retencoes.py`, `test_reinf.py`,
`test_notas_fiscais_retencoes.py` verdes.

#### Resultado da Fase 4 (suprimento de fundos)

Suprimento de fundos concluído (retenções: ver o resultado abaixo).

- `SuprimentoDeFundos` herda `ObjetoComWorkflow` (`WORKFLOW = "suprimento_fundos"`,
  `INICIAR_AO_CRIAR`): `aberto` → `encerrado` (automática) / `cancelado`.
  `StatusChoicesSuprimentoDeFundos` e o FK `status` foram removidos.
- `PrestacaoContasSuprimento` herda `ObjetoComWorkflow` (`WORKFLOW = "prestacao_suprimento"`):
  `aberta` → `enviada` → `encerrada`, com `devolver_para_correcao` (`enviada` → `aberta`).
  **Desvio do plano:** não reusa `prestacao_contas.yaml`. O ciclo da diária não tem envio nem
  devolução, e o papel de análise é de verbas; reusar deixaria o analista de diárias aprovar contas
  de suprimento.
- Mesmo padrão do processo (PR #387): o código chama ações, consulta etiquetas
  (`aceita_despesas`, `libera_conferencia`) e acha a fila de revisão pelo painel da rota; o acesso às
  telas é a permissão Django de sempre **ou** o papel do YAML (`apps/suprimentos/views/acesso.py`).
  `registrar_uso` declara ações e rota para os avisos W001/W002.
- Regras como blocos (`apps/suprimentos/workflow_regras.py`): guardas `termo_fidedignidade_assinado`,
  `saldo_suprimento_comprovado`, `processo_do_suprimento_pago`; efeitos
  `registrar_devolucao_saldo_suprimento` e `encerrar_suprimento`. A guarda do processo
  `prestacao_suprimento_encerrada` passou a ler a etiqueta `libera_conferencia`.
- Segregação de funções (quem prestou as contas não aprova nem devolve) fica na tela e no serviço:
  guardas não recebem o usuário.
- `SealedMutationQuerySet` unificado em `commons.workflow.models.DominioSeladoQuerySet`
  (os dois apps mantêm o nome antigo como apelido).
- Migração `apps/suprimentos/migrations/0005_estado_workflow.py` sem cópia de dados (ambiente de
  desenvolvimento, clean slate).
- Testes: `tests/fluxos/test_suprimentos.py`, `tests/e2e/test_jornada_suprimento_fundos.py` e o
  cenário `tests/workflow_alternativo/test_configurabilidade_suprimento.py` (códigos renomeados e
  uma etapa de conferência por grupo antes da aprovação).

#### Resultado da Fase 4 (retenções)

- `RetencaoImposto` herda `ObjetoComWorkflow` (`WORKFLOW = "retencao_imposto"`, `INICIAR_AO_CRIAR`):
  `a_reter` → `agrupada` (ação `agrupar`) → `recolhida` (ação `registrar_recolhimento`).
  `StatusChoicesRetencoes`, o FK `status` e os `get_or_create` por string foram removidos.
- Os serviços (`agrupar_retencoes_em_recolhimentos`, `registrar_recolhimento`) recebem o usuário e
  executam a ação pelo motor só nas retenções de onde ela parte: uma etapa a mais no YAML não quebra
  o serviço. Etiquetas consultadas: `agrupavel` (elegível ao agrupamento) e `recolhida` (painel de
  conferência do processo que reteve). Guardas `vinculada_a_processo_de_recolhimento` e
  `guia_e_comprovante_do_recolhimento` (`apps/retencoes/workflow_regras.py`).
- Acesso às ações = permissão Django de sempre **ou** papel do YAML (`apps/retencoes/views/acesso.py`).
- A EFD-Reinf não depende do estado da retenção (série 4000 = competência pela data de pagamento,
  R-2010 = data de emissão; transmissão pelo contador, `pode_transmitir_reinf`).
- Filtros de Situação usam os estados da definição; badges vêm do rótulo e da cor do YAML.
- Migração `apps/retencoes/migrations/0002_estado_workflow.py` sem cópia de dados (clean slate).
- Testes: `tests/fluxos/test_retencoes.py` (ciclo no motor, guardas, trilha, acesso) e o cenário
  `tests/workflow_alternativo/test_configurabilidade_retencao.py` (códigos renomeados e conferência
  do controle interno depois da guia).

### Fase 5: Contingências, pendências e cancelamentos

- `contingencia.yaml` com transições condicionais (`quando: exige_aprovacao_ordenador`) no lugar
  das colunas fixas por aprovador; pareceres e aprovadores passam a ser `TransicaoRegistro`.
- Unificar `ContingenciaProcessual` e `ContingenciaDiaria` num modelo genérico
  (`GenericForeignKey` para o objeto contingenciado), se a análise da fase confirmar que os campos
  coincidem.
- `pendencia.yaml` (A RESOLVER → RESOLVIDA / DISPENSADA).
- `CancelamentoProcessual`: FKs por verba → `GenericForeignKey`.

**Critério de aceite:** fluxos de contingência e cancelamento verdes; painéis de contingência
renderizados a partir de `fila`.

#### Resultado da Fase 5

- `workflows/pendencia.yaml`: a resolver → resolvida / dispensada (com justificativa); baixa automática
  da pendência de ateste. Catálogo `StatusOpcoesPendencia` removido; pendência não é mais apagada.
- `CancelamentoProcessual`: cinco FKs e `tipo` → vínculo genérico `alvo` (migração leva os registros).
- `workflows/contingencia.yaml`: um modelo (`ContingenciaProcessual`, alvo genérico) para processo e
  diária; `ContingenciaDiaria` removida. A cadeia não é mais calculada em Python: cada aprovação é uma
  auto-transição com `quando: alvo_alcancou {etiqueta}` (etiquetas `autorizado`, `contabilizado`,
  `aprovado_conselho` nos workflows do processo e das verbas) e a guarda `etapa_da_vez` impõe a ordem;
  a conclusão é automática. Pareceres e aprovadores são `TransicaoRegistro`.
- Decisões (2026-12-15): a contingência passa de novo por todas as instâncias que o registro já passou,
  até a mais alta (a contadora deixa de revisar sempre); segregação solicitante ≠ aprovador por
  configuração (`CONTINGENCIA_APROVADOR_DIFERENTE_DO_SOLICITANTE`, CRECI-SC ligada).
- Correção de risco: `em_contingencia` deixava o processo inteiro editável enquanto qualquer contingência
  tramitava (e o campo estava no `ProcessoForm`). Agora só a contingência aprovada com liberação de edição
  (`em_correcao`) libera, até ser encerrada; o campo saiu do formulário.
- Módulo `commons/workflow/consultas.py` com as consultas genéricas por workflow (antes em
  `apps/suprimentos/fluxo.py`).

### Fase 6: Papéis, permissões e UI genérica (ver 4.10 e 4.11)

- `deploy/crecisc/papeis.yaml` (ou o identificador da instalação atual) como mapeamento padrão.
- `setup_headstart` gera grupos a partir do mapeamento.
- Fila e tela de decisão genéricas (4.10.2), promovendo os helpers existentes
  (`_processar_acao_lote`, `_aprovar_processo_view`, `_recusar_processo_view`,
  `_processo_fila_detalhe_view`, `FilaRevisao`) a componentes guiados pela definição.
- Migrar Autorização, Conferência, Contabilização e Arquivamento para a fila genérica e apagar
  suas views e templates próprios.
- Registro de telas com contrato (4.10.3) e refit das telas de trabalho conforme a tabela 4.11.2.
- Sidebar gerada (4.10.4) e teste de CI anti-acoplamento (4.10.5).
- Reduzir os ~213 `permission_required`: transições pelo motor, painéis por permissões derivadas.
- Parâmetros da instalação editáveis pela interface, com aprovação de dois usuários (seção 8.2).
- Atualizar [Matriz de Permissões](../governanca/matriz_permissoes.md) e
  [Catálogo de Permissões e Grupos](../governanca/catalogo_permissoes_grupos.md).

**Critério de aceite:** `tests/rbac/` verdes com a matriz atualizada; nenhuma view de transição
com regra de permissão própria; uma etapa de decisão nova (ex.: parecer jurídico) criada apenas
por configuração aparece na sidebar, na fila e na tela de decisão sem nenhum arquivo Python ou
template novo.

### Fase 7: Teste do segundo órgão e documentação

- Criar `deploy/exemplo-crc/` com overlay realista (sem conselho fiscal, papéis diferentes, uma
  guarda extra) e executar a suíte de fluxos parametrizada com esse overlay.
- Gerar diagramas Mermaid em `docs/fluxos/` via `workflow_diagrama`.
- Guia "Como adaptar o GeCap a outro órgão" em `docs/operacoes/`.
- Atualizar [Manager-Worker](manager_worker.md), [Hub-and-Spoke](hub_spoke.md) e
  [Integração de Processos](integracao_processos.md).

**Critério de aceite:** o overlay de exemplo roda **sem nenhuma alteração em Python**.

## 6. Estratégia de testes

| Camada | O que testar | Onde |
|---|---|---|
| Motor | Execução, rollback, lote, papéis, `quando`, versionamento, overlays, validação | `commons/workflow/tests/` |
| Guardas/efeitos | Cada guarda isolada, com parâmetros válidos e inválidos | junto ao catálogo |
| Definições | Toda definição base + overlays de `deploy/` passam em `workflow_validar` | CI |
| Caracterização | Matriz origem x destino do `Processo` idêntica à pré-migração | `tests/integridade/` |
| Fluxos | Suítes existentes em `tests/fluxos/`, sem alteração de expectativas | `tests/fluxos/` |
| Portabilidade | Fluxos parametrizados com o overlay de exemplo | `tests/fluxos/` (Fase 7) |
| RBAC | Matriz de permissões derivada dos papéis | `tests/rbac/` |

Regra: **nenhuma fase altera a expectativa de um teste de fluxo existente** sem registro explícito
no PR do motivo (bug corrigido, documentado em [Bugs Conhecidos](../qualidade/bugs_conhecidos.md)).

## 7. Riscos e mitigação

| Risco | Prob. | Impacto | Mitigação |
|---|---|---|---|
| Regressão silenciosa em regra de transição | Média | Alto | Matriz de caracterização; fases pequenas; testes de fluxo inalterados |
| Motor virar "plataforma" e nunca terminar | Média | Alto | Escopo fechado (seção 4); sem editor estrutural nem DSL (seção 8.3); Fase 2 até ~5 semanas |
| Overlays enfraquecerem controles | Baixa | Alto | Guardas obrigatórias em código; validação de merge |
| YAML difícil de manter | Média | Médio | Schema validado, diagrama gerado, mensagens de erro com caminho do campo |
| Desempenho de `transicoes_disponiveis` em listagens | Média | Baixo | Não rodar guardas em listagem (só `de` + papel); prefetch de grupos do usuário |
| V1 atrasar | Média | Médio | Fases 0–3 são o mínimo antes da V1; 4–7 podem seguir em Production Mode com migrações |
| Mantenedor único | Alta | Alto | ADRs, documentação gerada, revisão humana obrigatória dos PRs das Fases 2 e 5 |

## 8. Interface de configuração

A configuração do motor fica dividida em três níveis, conforme o risco de cada tipo de mudança.
O critério é: **o que altera a forma do fluxo passa por código, revisão e CI; o que só parametriza
a instalação pode ser editado na interface.**

### 8.1 Nível 1: console somente leitura (após a Fase 2)

Tela no app `desenvolvedor`, restrita a administradores, que mostra a configuração em vigor:

- Cada workflow com estados, transições, guardas e efeitos, e o diagrama Mermaid gerado
  (mesma saída do `workflow_diagrama`).
- Mapeamento papel → grupo e os papéis efetivos de um usuário escolhido.
- Diferença entre a definição base e o overlay da instalação (o que foi removido, adicionado ou
  alterado), com indicação das guardas obrigatórias.
- Diagnóstico "por que não avança?": dado um objeto, executa `wf.verificar()` para cada transição
  disponível e lista as guardas que bloqueiam, sem executar nada.

Não introduz regra nova: apenas consome a API do motor (seção 4.5). Esforço estimado: ~1 semana.

### 8.2 Nível 2: parâmetros da instalação editáveis (junto da Fase 6)

Itens editáveis pela interface, porque **não alteram o grafo de estados**:

| Item | Exemplo |
|---|---|
| Mapeamento papel → grupos | `ordenador_despesa` → `["ORDENADOR(A) DE DESPESA"]` |
| `cargo_assinatura` do papel | "Presidente", "Diretor-Geral" |
| Rótulos, cores e nome de fila dos estados | "Pago - Aguardando Contabilização" |
| Texto de confirmação das transições | modal de "Autorizar pagamento" |
| Ativação e parâmetros de guardas **opcionais** | `campo_preenchido: {campo: observacao}` em `liquidar` |

Modelo de armazenamento:

```python
class ParametroWorkflow(models.Model):
    """Camada de overlay em banco, aplicada por último no merge."""
    workflow = models.CharField(max_length=50)          # ou "*" para papéis
    chave = models.CharField(max_length=200)            # caminho, ex. "estados.pago.rotulo"
    valor = models.JSONField()
    proposto_por = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    aprovado_por = models.ForeignKey(User, on_delete=models.PROTECT, null=True, related_name="+")
    vigente = models.BooleanField(default=False)
    history = HistoricalRecords()
    class Meta:
        constraints = [models.UniqueConstraint(fields=["workflow", "chave"],
                                               condition=models.Q(vigente=True),
                                               name="parametro_workflow_unico_vigente")]
```

Regras:

- Ordem do merge: base YAML → overlay YAML de `deploy/<orgao>/` → `ParametroWorkflow` vigentes.
- Só chaves de uma **lista branca** em código (`CHAVES_EDITAVEIS`) são aceitas; qualquer outra é
  rejeitada no `clean()`. Estados, transições, `de`/`para`, `papel` da transição e guardas
  obrigatórias nunca estão na lista.
- Cada alteração passa pela mesma validação do `workflow_validar` antes de entrar em vigor.
- Vigência exige aprovação por um segundo usuário (quatro olhos); o proponente não aprova a
  própria proposta.
- O cache de definições é invalidado na aprovação; `TransicaoRegistro.workflow_versao` passa a
  incluir o identificador da camada de banco (ex. `"1+orgao.1+db.7"`).
- O console do Nível 1 mostra a origem de cada valor (base, overlay ou banco).

Esforço estimado: ~1–2 semanas.

### 8.3 Nível 3: edição estrutural pela interface (fora de escopo antes da V1)

Adicionar ou remover estados, transições e guardas continua sendo feito em YAML, por PR. Motivos:

- **Auditabilidade:** mudança estrutural em produção não passa por CI, pela suíte de fluxos
  parametrizada (Fase 7) nem por revisão, que são o diferencial do GeCap.
- **Versionamento:** objetos em andamento ficam na versão antiga; o editor teria de lidar com
  migração entre versões, a parte mais difícil de qualquer motor de workflow.
- **Invariantes legais:** é possível impedir a remoção de guardas obrigatórias, mas
  adicionar ou remover estados pode contorná-las de formas difíceis de validar.
- **Custo:** um editor de grafo utilizável custa 4–6 semanas e materializa o risco
  "motor virar plataforma" (seção 7), com mantenedor único.
- **Público:** mudança estrutural acontece na implantação de um órgão, feita por perfil técnico,
  para quem YAML validado com diagrama gerado é suficiente.

Alternativa intermediária, para depois da V1: editor por formulário que **gera o overlay YAML e
abre um PR**, em vez de gravar em banco, preservando revisão e CI.

## 9. Fora de escopo

- Editor visual de workflow ou edição estrutural de definições pela interface (ver seção 8.3).
  Parâmetros da instalação são editáveis (seção 8.2).
- Etapa de assinatura eletrônica como bloco do catálogo (lacuna identificada em 4.11.3): plano próprio, depois do motor.
- Multi-tenancy (vários órgãos no mesmo banco). Continua uma instalação por órgão.
- Tramitação entre unidades organizacionais (papel do SEI/SGPe); integração por NUP é tema à
  parte.
- Adaptadores de integração (SISCAC, Autentique): recomendados na avaliação, tratados em plano
  próprio.
- Prazos/SLAs por estado: o esquema reserva espaço (`prazo_dias`), mas a implementação fica para
  depois da V1.

## 10. Estimativa

Para um desenvolvedor com apoio de agentes, em dedicação parcial:

| Fase | Esforço |
|---|---|
| 0 Preparação | 1 semana |
| 1 Motor | 2 semanas |
| 2 Processo (inclui console, seção 8.1) | 4–5 semanas |
| 3 Verbas | 2 semanas |
| 4 Suprimentos e retenções | 2 semanas |
| 5 Contingências, pendências, cancelamentos | 2 semanas |
| 6 Papéis, permissões, UI (catálogo de blocos e parâmetros, seção 8.2) | 4–5 semanas |
| 7 Segundo órgão e docs | 1 semana |
| **Total** | **~18–20 semanas** |

## 11. Indicadores de sucesso

- 1 mecanismo de status (hoje 9).
- 0 strings de estado literais fora de `workflows/*.yaml` e testes.
- 0 `get_or_create` de status.
- Adaptar o fluxo a outro órgão: **0 linhas de Python** (verificado na Fase 7).
- Toda transição registrada em `TransicaoRegistro`, com papel e versão do workflow.
- Diagramas de fluxo da documentação gerados a partir das definições reais.

## 12. Decisões em aberto

1. Motor próprio (recomendado) ou biblioteca: avaliar django-viewflow (incluindo licença) na Fase 0.
2. Formato das definições: YAML (recomendado) ou módulos Python declarativos (mais tipagem, menos
   acessível a não desenvolvedores).
3. Unificar `ContingenciaProcessual` e `ContingenciaDiaria` num só modelo (decidir na Fase 5).
4. `TransicaoRegistro` substitui ou complementa o django-simple-history para estados (proposta:
   complementa; o histórico de campos continua no simple-history).
5. Identificador e localização do diretório `deploy/` da instalação atual.
6. Conteúdo inicial de `CHAVES_EDITAVEIS` (seção 8.2) e se a aprovação por dois usuários vale
   para todas as chaves ou só para mapeamento de papéis e guardas opcionais.
