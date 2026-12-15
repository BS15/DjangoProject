# Motor de Workflow (`commons.workflow`)

Guia de uso do motor configurável de estados. Desenho e decisões:
[Plano de Reestruturação](../arquitetura/plano_reestruturacao_workflow.md) e
[ADRs 0001–0004](../arquitetura/adr/index.md). Termos (etiqueta, selado, guarda, overlay, papel...):
[Glossário do Workflow Configurável](../arquitetura/glossario_workflow.md). Diagramas e tabelas de
cada fluxo em uso: [Workflows configurados](../fluxos/workflows.md).

!!! info "Situação"
    O motor governa o processo de pagamento, as verbas indenizatórias (diária, reembolso de
    combustível, jeton, auxílio), a prestação de contas de diárias, o suprimento de fundos e a sua
    prestação de contas, a retenção de imposto, o valor a receber e a demanda de entrada (Fases 1–4
    concluídas). Contingências, pendências e cancelamentos migram na Fase 5, em andamento; até lá
    usam mecanismos próprios.

## Componentes

```mermaid
flowchart LR
    subgraph Dados["Política (YAML, revisado por PR)"]
        Y["workflows/*.yaml<br/>definição base"]
        O["workflows/instalacoes/&lt;orgao&gt;/<br/>*.override.yaml e papeis.yaml"]
    end
    subgraph Motor["commons/workflow"]
        C["carregador<br/>lê, mescla, valida"]
        D["definicao<br/>Definicao, Estado, Transicao,<br/>Papel, Painel"]
        R["registro<br/>catálogo de guardas,<br/>condições e efeitos"]
        E["engine<br/>Workflow: iniciar, verificar,<br/>executar, executar_lote"]
        M["models<br/>ObjetoComWorkflow,<br/>TransicaoRegistro, AvisoReconhecido"]
    end
    subgraph Apps["Domínio (apps/*)"]
        WR["workflow_regras.py<br/>blocos de domínio"]
        F["fluxo.py<br/>consultas por ação, etiqueta, painel"]
        T["views<br/>telas especializadas e genéricas"]
    end
    Y --> C
    O --> C
    C --> D
    R --> C
    WR --> R
    D --> E
    E --> M
    F --> D
    T --> F
    T --> E
```

| Componente | Onde | Responsabilidade |
|---|---|---|
| Definição base | `workflows/*.yaml` | Estados, transições, papéis, painéis, guardas, condições e efeitos de cada fluxo. Uma definição por arquivo; várias versões do mesmo workflow podem coexistir. |
| Overlay da instalação | `workflows/instalacoes/<orgao>/` (apontado por `WORKFLOW_OVERLAY_DIR`) | Acrescenta, altera ou remove estados, transições e painéis, e mapeia papéis para grupos e permissões do órgão. O CRECI-SC usa `workflows/instalacoes/creci_sc/`. |
| Estruturas | `commons/workflow/definicao.py` | `Definicao`, `Estado`, `Transicao`, `Papel`, `Painel`, `CampoFormulario`; leitura (`construir`), mesclagem de overlay (`aplicar_overlay`, `aplicar_papeis`) e validação estrutural (`validar`). Consultas usadas pelo código: `transicao_por_acao`, `origens_da_acao`, `destinos_da_acao`, `estados_com_etiqueta`, `estados_selados`, `estados_de_entrada`, `paineis_da_rota`. |
| Carregador | `commons/workflow/carregador.py` | Lê `WORKFLOW_DEFINICOES_DIRS` e o overlay, valida e monta o `Repositorio` (por nome e versão; a vigente é a de maior número). Carregado uma vez; em testes, `definir_repositorio(repo)`. |
| Catálogo de blocos | `commons/workflow/registro.py` | Registro por nome de guardas (`@guarda`), condições (`@condicao`), efeitos (`@efeito`), guardas obrigatórias e marcos (ADR-0004), e das ações e rotas que o código usa (`registrar_uso`). |
| Blocos genéricos | `commons/workflow/guardas/` | `campo_preenchido`, `valor_positivo`, `exige_relacao`, `todos_verdadeiros`, `valores_positivos`, `soma_confere`, `transicao_registrada` e as condições `campo_*`. |
| Blocos de domínio | `apps/<app>/workflow_regras.py` | Guardas e efeitos de negócio (ex.: `pagamento_ate_o_vencimento`, `pagar_verbas_vinculadas`). Descobertos no `ready()` do motor. Lista completa: [Catálogo de blocos](../fluxos/workflows.md#catalogo-de-blocos). |
| Motor | `commons/workflow/engine.py` | `Workflow`: `iniciar`, `transicoes_disponiveis`, `verificar`, `executar`, `executar_lote`, `usuario_tem_papel`. Única forma de mudar estado. |
| API | `commons/workflow/api.py` | `get_workflow(obj | modelo | nome, versao=None)`: resolve a definição pela versão gravada no objeto. |
| Modelos | `commons/workflow/models.py` | `ObjetoComWorkflow` (campos `estado` e `workflow_versao`, bloqueio de mudança fora do motor, `transicionar`, `rotulo_estado`, `estado_def`), `WorkflowQuerySet`, `DominioSeladoQuerySet`, `TransicaoRegistro` (trilha) e `AvisoReconhecido`. |
| Avisos reconhecidos | `commons/workflow/avisos.py` | `registrar_avisos(obj, avisos, usuario)`: grava o "Estou ciente" de um aviso que não bloqueia. |
| Carga de dados | `commons/workflow/carga.py` | `posicionar(obj, estado)`: grava um estado sem transição, só para fixtures, dados fictícios e testes (trilha `__carga__`). |
| Verificações | `commons/workflow/checks.py`, comandos | System check `workflow.E001` (definição inválida impede a subida), `W001`/`W002` (ação ou tela usada pelo código ausente na definição vigente); comandos `workflow_validar`, `workflow_diagrama`, `workflow_documentar`. |
| Consultas por app | `apps/<app>/fluxo.py` | Cada app pergunta à definição por ação, etiqueta, selo e painel, sem fixar códigos de estado (`apps/pagamentos/fluxo.py`, `apps/suprimentos/fluxo.py`, `apps/retencoes/fluxo.py`, `apps/valores_receber/fluxo.py`, `apps/demandas/fluxo.py`). |
| Ponte com a interface | `commons/ui/fluxo.py` | Painéis do usuário na navegação, filtro de lista por painel ou rota (`filtro_da_rota`), cores e rótulos. |
| Telas genéricas e acesso | `apps/pagamentos/views/fluxo_generico.py`, `apps/pagamentos/views/acesso_fluxo.py` | Fila genérica para painel sem `url`, botões do Hub para transições sem tela própria; acesso por permissão Django **ou** papel do YAML. |

### Ciclo de uma transição

```mermaid
sequenceDiagram
    participant Tela as View / serviço
    participant WF as Workflow (engine)
    participant DB as Banco
    Tela->>WF: executar(obj, "autorizar", usuario, justificativa, dados)
    WF->>WF: transição pela ação a partir do estado atual
    WF->>DB: select_for_update(obj)
    WF->>WF: origem, papel (exceto automática), condições quando
    WF->>WF: justificativa e formulário
    WF->>WF: guardas obrigatórias + guardas configuradas (com exceto_se)
    alt alguma guarda bloqueia
        WF-->>Tela: TransicaoBloqueada(erros)
    else liberado
        WF->>DB: grava estado + TransicaoRegistro
        WF->>WF: efeitos (erro desfaz tudo)
        WF-->>Tela: objeto no novo estado
    end
```

## 1. Tornar um modelo governado pelo motor

```python
from commons.workflow.models import ObjetoComWorkflow

class Pedido(ObjetoComWorkflow):
    WORKFLOW = "pedido"
    ...
```

O mixin adiciona `estado` e `workflow_versao` e **bloqueia** qualquer mudança de estado fora do
motor: `obj.estado = "x"; obj.save()`, `update(estado=...)` e `bulk_update([...], ["estado"])`
levantam `ValidationError`.

Com `INICIAR_AO_CRIAR = True`, um registro novo salvo sem estado entra no estado inicial (trilha
`__inicio__`): serve a modelos criados por formulários e serviços que só chamam `save()` (ex.:
`RetencaoImposto`). Sem a opção, o serviço chama `obj.iniciar_fluxo(usuario, estado=...)`.
Mudança de estado no código de domínio: `obj.transicionar("acao", usuario, justificativa=...)`.

## 2. Declarar o fluxo

```yaml
# workflows/pedido.yaml
workflow: pedido
versao: 1
modelo: app.Pedido
papeis:
  solicitante: {descricao: "Quem cria", grupos: ["SOLICITANTES"]}
  aprovador:   {grupos: ["APROVADORES"], permissoes: ["app.pode_aprovar"], cargo_assinatura: "Presidente"}
estados:
  rascunho:   {rotulo: "Rascunho", inicial: true}
  em_analise: {rotulo: "Em Análise", fila: {titulo: "Análise"}}
  aprovado:   {rotulo: "Aprovado", marco: aprovado, selado: true, bloqueio: total}
  arquivado:  {rotulo: "Arquivado", final: true, bloqueio: total}
transicoes:
  enviar:
    de: rascunho
    para: em_analise
    papel: solicitante
    em_lote: true
    guardas:
      - campo_preenchido: {campo: descricao}
      - valor_positivo: {campo: valor}
        exceto_se: [{campo_igual: {campo: urgente, valor: true}}]
  aprovar:
    de: em_analise
    para: aprovado
    papel: aprovador
    quando: [{campo_maior_que: {campo: valor, limite: 0}}]
    formulario:
      - {campo: parecer, tipo: texto_longo, obrigatorio: true}
  devolver:
    de: em_analise
    para: rascunho
    papel: aprovador
    exige_justificativa: true
  arquivar: {de: aprovado, para: arquivado, papel: aprovador}
```

Validação (no startup, via system check, e em CI com `manage.py workflow_validar`):

- um único estado inicial; referências a estados e papéis existentes;
- guardas, condições e efeitos registrados, com parâmetros que casam com a assinatura;
- todo estado alcançável; nenhum estado não-final sem saída; nenhuma transição saindo de estado final;
- marcos obrigatórios presentes e precedência de marcos respeitada em **todo caminho**;
- duas transições com a mesma `acao` não partem do mesmo estado, e uma `acao` não pode ser o
  código de outra transição.

Outros campos:

- `de: "*"`: todos os estados **não finais** (um estado final nunca é reaberto pelo curinga).
- `entrada: true` no estado: o registro pode nascer nele (`wf.iniciar(obj, usuario, estado=...)`),
  além do estado inicial. Ex.: processo sem empenho nasce em `A PAGAR - PENDENTE AUTORIZAÇÃO`.
- `automatica: true` na transição: só o sistema a executa (`executar(..., automatica=True)`), em
  geral dentro de um efeito de outro fluxo; o papel não é conferido e a trilha grava
  `__automatica__`. Ex.: `pagar` da verba, disparada pela baixa do processo.
- `qualquer_usuario: true` no papel: todo usuário autenticado tem o papel; a tela decide sobre quais
  registros ele age (ex.: o suprido só alcança a própria prestação).
- `paineis:` filas de trabalho sobre um ou mais estados, com `papel`, `url` (rota da tela
  especializada; sem `url`, tela genérica), `icone`, `secao` e `menu`.
- `cor`, `bloqueio` (`nenhum`, `formulario`, `somente_documentos`, `total`) e `selado` no estado:
  aparência, o que a interface deixa editar e o selo pós-pagamento.
- `acao: <nome>` na transição: nome pelo qual o código a chama (padrão: o próprio código).
  Renomear o código no YAML e manter `acao:` não quebra a tela que a aciona.
- `etiquetas: [..]` no estado: nomes livres que o código consulta em vez de códigos de estado
  (`Definicao.estados_com_etiqueta`).
- Condições complementares para desvios exclusivos: `campo_menor_ou_igual` (de
  `campo_maior_que`), `campo_diferente` (de `campo_igual`), `campo_nao_contem` (de `campo_contem`).
- Guarda `transicao_registrada: {transicoes: [a, b]}`: exige que as transições tenham ocorrido desde
  a entrada no estado atual. Serve para etapas "paralelas" modeladas como auto-transições
  (`em_analise → em_analise`), com a conclusão exigindo todos os pareceres.

## 3. Usar no código

```python
from commons.workflow.api import get_workflow
from commons.workflow.excecoes import TransicaoBloqueada

wf = get_workflow(pedido)                      # resolve pela versão gravada no objeto
wf.iniciar(novo_pedido, request.user)          # estado inicial + registro
wf.transicoes_disponiveis(pedido, request.user)  # botões: origem + papel + quando
wf.verificar(pedido, "aprovar")                # mensagens de bloqueio, sem executar
try:
    wf.executar(pedido, "aprovar", request.user, dados={"parecer": "Regular"})
except TransicaoBloqueada as exc:
    for erro in exc.erros:
        messages.error(request, erro)
resultado = wf.executar_lote(pedidos, "enviar", request.user)  # .executados / .recusados
```

`executar` é transacional (`select_for_update`): confere origem, papel e `quando`; valida
justificativa e formulário; roda guardas obrigatórias e configuradas; grava o estado e um
`TransicaoRegistro`; roda os efeitos. Erro em efeito desfaz tudo.

`TransicaoBloqueada` é subclasse de `ValidationError`: views que já tratam `ValidationError`
continuam funcionando.

Histórico: `TransicaoRegistro.do_objeto(pedido)`.

## 4. Escrever guardas, condições e efeitos de domínio

Em `<app>/workflow_regras.py` (descoberto automaticamente no `ready()` do motor):

```python
from commons.workflow.registro import guarda, condicao, efeito, guarda_obrigatoria, registrar_marcos

@guarda("exige_documento")
def exige_documento(obj, *, tipo: str, validade_material: bool = False):
    if not obj.documentos.filter(tipo__tipo_documento__iexact=tipo).exists():
        return [f'É necessário anexar ao menos um documento do tipo "{tipo}".']
    return []

@efeito("gerar_documento")
def gerar_documento(obj, *, contexto, modelo: str, tipo: str):
    ...  # contexto.usuario, contexto.transicao, contexto.origem, contexto.destino, contexto.dados

@guarda_obrigatoria("processo_pagamento")
def comprovantes_conferem(obj, transicao, destino):
    if destino.marco != "pago":
        return []
    ...

registrar_marcos("processo_pagamento",
                 obrigatorios={"empenhado", "liquidado", "pago"},
                 precedencia={"liquidado": ["empenhado"], "pago": ["liquidado"]})
```

Regras:

- Guardas e condições **não** recebem o nome do estado atual e não devem comparar nomes de
  estado. Use marcos (`destino.marco`), propriedades (`destino.selado`) e etiquetas.
- Guarda retorna lista de mensagens prontas para o usuário; lista vazia = liberado.
- Guarda que declara o parâmetro `usuario` recebe quem executa (ex.: `executor_diferente`,
  `nao_alterou_o_registro`); `verificar` sem usuário passa `None`.
- Regra que a instalação liga ou desliga recebe `ligada_por: <SETTING>` e retorna lista vazia
  quando a configuração está desligada. Regras específicas de um órgão ficam na configuração da
  instalação, nunca fixas no código base.
- Efeitos com I/O externo devem usar `transaction.on_commit`.
- Declare com `registrar_uso(workflow, acoes=..., rotas=...)` as ações e telas que o app chama: o
  system check avisa quando a definição vigente não as tem.

Hoje nenhum workflow registra marcos nem guardas obrigatórias (o mecanismo existe e é testado em
`commons/workflow/tests/`); as regras legais do processo de pagamento estão como guardas
configuradas no YAML.

## 5. Ajustar por instalação (overlay)

```yaml
# $WORKFLOW_OVERLAY_DIR/pedido.override.yaml
base: pedido@1
versao: 1
adicionar_estados:
  em_analise_juridica: {rotulo: "Em Análise Jurídica", fila: {titulo: "Pareceres"}}
adicionar_transicoes:
  emitir_parecer: {de: em_analise_juridica, para: aprovado, papel: assessor_juridico}
alterar_transicoes:
  aprovar: {para: em_analise_juridica}   # a aprovação agora passa pelo parecer jurídico
adicionar_guardas:
  aprovar: [{campo_preenchido: {campo: observacao}}]
papeis:
  assessor_juridico: {grupos: ["ASSESSORIA JURÍDICA"]}
```

```yaml
# $WORKFLOW_OVERLAY_DIR/papeis.yaml  (mapeamento papel → grupos/cargo da instalação)
aprovador: {grupos: ["TESOUREIRO(A)"], cargo_assinatura: "Tesoureiro"}
```

O overlay passa pela mesma validação da base. A versão da definição mesclada é
`<base>+<arquivo>.<versao>` (ex.: `1+pedido.1`), e a versão base (`1`) passa a resolver para ela:
registros gravados antes do overlay (ou com uma versão anterior do mesmo overlay) seguem a base com o
overlay atual, em vez de ficarem sem definição. Não é possível remover o estado inicial nem as
guardas obrigatórias (que vivem em código). Exemplo de erro capturado: redirecionar `enviar` para
o jurídico deixaria `em_analise` inalcançável, e a aplicação não sobe.

Overlay em uso: `workflows/instalacoes/creci_sc/processo_pagamento.override.yaml` (autorização
conjunta por dois ordenadores). Diferenças e diagrama:
[Workflows configurados](../fluxos/workflows.md#processo_pagamento).

## 5.1 Telas e código do processo de pagamento

`apps/pagamentos` não fixa códigos de estado, transição ou painel (`apps/pagamentos/fluxo.py`). Os
demais apps seguem o mesmo padrão com o próprio `fluxo.py`:

- **Tela especializada ↔ painel pela `url`.** Cada tela (Contas a Pagar, Autorização…) mostra os
  estados dos painéis cuja `url` é a rota dela (`commons.ui.fluxo.filtro_da_rota`), juntando todas as
  versões carregadas. Sem painel ligado, a tela responde "não configurada nesta instalação" (404).
- **Ação de tela ↔ transição pela `acao`.** `processo.transicionar("autorizar", ...)` executa a
  transição cuja `acao` é `autorizar` a partir do estado atual. Sem a ação, a tela volta com mensagem.
- **Agrupamentos de negócio por atributo:** `selado` (selo pós-pagamento) e as etiquetas
  `pre_autorizacao`, `aceita_retencao_tardia`, `entrada_pagamento` e `aprovado_conselho`.
- **Telas genéricas:** painel sem `url` abre em `processos/fluxo/<painel>/` (fila + transições em
  lote); o Hub do processo lista as transições sem tela própria que o usuário pode acionar, com
  justificativa e os campos de `formulario:`.
- **Acesso:** telas e ações aceitam a permissão Django de sempre **ou** o papel do painel/transição
  no YAML; a interface usa a mesma regra de papel do motor (`qualquer_usuario: true` para papel aberto).
- O system check avisa (`workflow.W001`/`W002`) quando a definição vigente não tem uma ação ou uma
  tela que o código usa.

Exemplos completos (fluxo simplificado, renomeado, condicional, paralelo, v2 e overlay) em
`tests/workflow_alternativo/definicoes/` (processo), `definicoes_suprimento/` e
`definicoes_retencao/`.

## 6. Comandos

```bash
python manage.py workflow_validar                 # valida tudo; falha (exit 1) se houver erro
python manage.py workflow_diagrama pedido         # Mermaid stateDiagram-v2 da versão vigente
python manage.py workflow_diagrama pedido --versao 1
python manage.py workflow_documentar              # regenera diagramas e tabelas em docs/
python manage.py workflow_documentar --verificar  # falha (exit 1) se algum trecho estiver desatualizado
```

`workflow_documentar` reescreve os trechos de `docs/` entre `<!-- workflow-doc:<tipo> [alvo] -->` e
`<!-- /workflow-doc -->` (`commons/workflow/documentacao.py`). Tipos: `diagrama <workflow>`,
`diagrama <workflow>@<instalacao>`, `referencia <workflow>` (diagrama e tabelas, com as diferenças de
cada overlay), `indice` e `catalogo`. Ao mudar um YAML, rode o comando e versione o resultado: o
teste `commons/workflow/tests/test_documentacao.py` falha com documentação desatualizada e com
workflow carregado sem `referencia` em `docs/`.

## 7. Testes

`commons/workflow/tests/` usa modelos próprios (`PedidoTeste`, `ItemTeste`) cujas tabelas são
criadas no `conftest.py` (sobrescrita de `django_db_setup`), fora das migrações. Para testar uma
definição alternativa, monte um `Repositorio` e instale-o com
`carregador.definir_repositorio(repo)`; restaure com `definir_repositorio(None)`.
