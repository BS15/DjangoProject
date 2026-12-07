# Avaliação: Modularização de Views e Templates

Levantamento do estado atual da camada de apresentação (views de painel, templates, partials e
JavaScript) e proposta de como chegar a telas **montadas a partir de componentes** e, onde couber,
**a partir da definição do workflow**.

Complementa o [Plano de Reestruturação do Workflow](plano_reestruturacao_workflow.md), seções
4.8, 4.10 e 4.11. O plano trata de *qual* tela aparece e *quem* opera cada etapa; este documento
trata de *como as telas são construídas*: layouts, partials, componentes e JavaScript.

## 1. Resumo

- A base está certa: há **cinco layouts** (`base_list`, `base_batch`, `base_detail`, `base_form`,
  `base_review`) e todas as 95 telas de domínio estendem um deles.
- O reaproveitamento termina no layout. Abaixo dele, **cada tela reescreve à mão** a tabela, as
  colunas, os badges de status, a seleção em lote, a lista de documentos e o cabeçalho da revisão.
  Só existem **8 partials** compartilhados, e só 3 deles em `commons/`.
- Documentos são o melhor ponto de partida: já existe um componente canônico de edição
  (`_documento_formset_generic.html` + `DocumentoFormsetManager`) com upload por arrastar, ordenação
  por arrastar e pré-visualização. Falta o par **somente leitura**, e a edição precisa de layout
  lado a lado e de uma ordenação mais robusta.
- Foram encontrados **3 defeitos** que a modularização elimina de graça (seção 4).
- Proposta: um pacote `commons/ui/` com **especificações declarativas em Python** (lista, colunas,
  campos de resumo) e **template tags** que as renderizam com partials. A definição do workflow
  passa a escolher especificações por nome (`fila: {lista: processo_padrao}`), sem levar HTML ou
  campos de modelo para o YAML.

## 2. Estado atual

### 2.1 Inventário

| Layout | Templates | Uso típico |
|---|---|---|
| `layouts/base_list.html` | 27 | Listagens e filas (conferência, contabilização, autorização, jetons…) |
| `layouts/base_detail.html` | 28 | Hubs (`process_detail`), mas também painéis operacionais que não são detalhe (`home`, `lancamento_bancario`, `documentos_fiscais`, `painel_comprovantes`) |
| `layouts/base_form.html` | 33 | Spokes de criação/edição, cancelamentos, documentos |
| `layouts/base_review.html` | 6 | Revisão com visualizador à esquerda e painel à direita |
| `layouts/base_batch.html` | 1 | Só `contas_a_pagar` |

Partials existentes:

| Partial | Reuso | Observação |
|---|---|---|
| `commons/partials/_documento_formset_generic.html` | 3 telas | Canônico para editar documentos |
| `commons/partials/_documento_preview_widget.html` | 6 telas | Visualizador por iframe |
| `commons/partials/_cancelamento_devolucao.html` | 5 telas | Bom exemplo de partial de domínio transversal |
| `pagamentos/partials/_revisao_fila_nav.html`, `_revisao_acoes.html`, `_processo_review_verification.html` | 3 telas | Fila de revisão pós-pagamento; presos ao app `pagamentos` |
| `pagamentos/partials/preview_modal.html` | 3 telas | Modal de 290 linhas com API própria; segundo visualizador, paralelo ao widget |
| `pagamentos/partials/_instrucoes_pagamento.html` | 1 tela | |
| `verbas/partials/_verba_doc_upload.html` | 0 telas | Órfão: nenhum template o inclui |

Do lado das views, a listagem já tem um helper genérico, `render_filtered_list`
(`commons/shared/views.py`), que aplica FilterSet e ordenação. A fila de revisão tem os
proto-genéricos de `apps/pagamentos/views/helpers/` (`FilaRevisao`, `_processo_fila_detalhe_view`,
`_aprovar_processo_view`), já descritos no plano, seção 4.11.1.

### 2.2 Onde está a duplicação

| Padrão | Ocorrências | Evidência |
|---|---|---|
| Tabela de listagem escrita à mão (`<th>`, `<td>`, `{% empty %}`, `colspan`) | 27 listas | `conferencia.html` e `contabilizacao.html` diferem só em título, uma coluna e o rótulo do botão |
| Seleção em lote com JS próprio | 12 templates | Cada um com sua classe de checkbox; `base_list.html` precisa reconhecer **13 seletores diferentes** (`.check-item`, `.conferencia-row-check`, `.retencao-check`, `[name=verbas_selecionadas]`…) |
| Badge de status montado à mão | 27 templates | `processo.status.opcao_status`, `reg.status.status_choice|upper == 'REVISADA'`; cores fixas no HTML |
| Lista de documentos somente leitura escrita à mão | 10 templates | `conferencia_processo`, `contabilizacao_processo`, `conselho_processo`, `revisar_prestacao`, `revisar_solicitacao_verba`, `gerenciar_diaria`, `edit_reembolso`, `process_detail`… cada um monta seu `<li>`/`<tr>` com URL segura e botão de pré-visualização |
| Cabeçalho da revisão (título, credor, valor, badge) | 3 telas pós-pagamento + 3 de verbas/suprimentos | Mesmo bloco `review_topbar` copiado |
| Bloco "Dados do Processo" (`<dl>` de 10 campos) | 3 telas pós-pagamento | Idêntico |
| Ordenação de colunas por clique | 2 implementações | `base_list.html` e uma cópia em `home.html` (que estende `base_detail`) |
| Visualizador de documentos | 2 implementações | `_documento_preview_widget` (iframe, por prefixo) e `preview_modal` (modal com API JSON) |
| Listas de verbas | 3 cópias | `jetons_list`, `reembolsos_list`, `auxilios_list`: ~100 linhas cada, mesma estrutura (já existe `_VERBA_CONFIG` em `verbas/views/shared/registry.py`, mas os templates não o usam) |

### 2.3 Telas sob medida

Algumas telas são legitimamente específicas e **não** devem virar a lista genérica. Hoje elas
também não aproveitam nada abaixo do layout:

| Tela | Tamanho | O que é específico | O que é repetido |
|---|---|---|---|
| `contas_a_pagar.html` | 412 linhas, `base_batch` | Filtros por forma de pagamento, montagem de lote, tabela de instruções de pagamento | Tabela, seleção em lote, badges, visualizador (modal) |
| `lancamento_bancario.html` | 128 linhas, `base_detail` | Duas tabelas (autorizados / lançados), instruções bancárias | Tabela, badges, ações por linha |
| `documentos_fiscais.html` | 821 linhas, `base_detail` | Edição de notas e retenções | Tabelas, badges, documentos |
| `painel_comprovantes.html` | 651 linhas, `base_detail` | Associação comprovante × processo | Tabelas, visualizador |
| `home.html` | 468 linhas, `base_detail` | Painel geral com filtros | Tabela, ordenação por coluna (copiada) |

O padrão é um painel operacional que usa `base_detail` só para ter um contêiner, e reimplementa
tabela e seleção. O correto é **compor** os mesmos componentes da lista genérica nos slots de uma
tela registrada (seção 5.5).

### 2.4 Documentos hoje

O modelo é único: `DocumentoBase` (`commons/shared/models.py`) com `arquivo`, `ordem`, `tipo` e
`Meta.ordering = ["ordem"]`, herdado por `DocumentoProcesso`, `DocumentoDiaria`,
`DocumentoComprovacao`, `DocumentoReembolso`, `DocumentoJeton`, `DocumentoAuxilio` e
`DocumentoSuprimentoDeFundos`. O download passa por `pagamentos:arquivo_seguro_detail`, indexado
por uma chave de tipo (`processo`, `verba_diaria_doc`, `suprimento`…).

Edição (`_documento_formset_generic.html` + `documento_formset_manager.js` +
`sortable_rows_manager.js`, este substituído pelo SortableJS no passo 2):

- Upload por arrastar para uma área de drop, e por seleção múltipla.
- Reordenação por arrastar pela alça, com HTML5 drag-and-drop nativo, sincronizando o campo
  `ordem` (que continua visível como input numérico).
- Edição em lote do tipo de documento.
- Pré-visualização local (`URL.createObjectURL`) antes do envio e remota depois.
- Badge de imutável e botão de extração de código de barras (este, específico de processo, está
  embutido no partial genérico).

Limitações:

- O partial só é usado em **3 telas** (documentos do processo, documentos do processo de verbas,
  prestação de diária). Suprimentos, reembolsos, jetons e auxílios não o usam.
- `base_form` limita a largura a 900px, então o visualizador fica **abaixo** da lista. Para
  revisar a ordem é preciso rolar a página a cada clique.
- O drag-and-drop nativo não funciona em toque, não tem indicador de posição de soltura nem
  alternativa por teclado.
- A ordem só é gravada no submit do formulário inteiro. Não há aviso de alterações não salvas.
- Não há miniaturas: a lista mostra só tipo e nome do arquivo.
- Depende de jQuery, que só `base_form` carrega. O componente quebra se for incluído em outro
  layout.
- As telas somente leitura não usam o partial e fazem a própria iteração (10 cópias), cada uma com
  sua escolha de ordenação (`processo.documentos.all` sem desempate, `order_by("ordem", "id")` no
  hub).

## 3. Relação com a definição do workflow

O motor (`commons/workflow/`) já prevê os metadados de apresentação no estado:

```python
@dataclass(frozen=True)
class Estado:
    codigo: str
    rotulo: str
    ...
    fila: dict | None = None   # estado gera painel de fila
    tela: str | None = None    # estado aponta para tela registrada
    cor: str | None = None     # cor do badge
```

e na transição: `rotulo`, `em_lote`, `exige_justificativa`, `confirmacao`, `formulario`. Ainda não
há definições YAML carregadas pelos apps, então **nenhuma tela lê esses dados hoje**. Os
componentes propostos abaixo são o lugar onde essa leitura acontece; podem ser construídos antes,
alimentados por parâmetros passados pela view, e trocar a fonte para o motor quando cada fase do
plano chegar.

## 4. Defeitos encontrados durante o levantamento

1. **Hub do processo não mostra os links dos documentos.** `process_detail.html` usa
   `doc.documento`, mas o campo é `arquivo`. A coluna "Arquivo" sempre mostra "-". O template
   também aponta para `.url` direto da mídia, contornando `arquivo_seguro_detail`.
2. **33 templates definem `{% block title %}`, que não existe.** `base.html` declara
   `{% block page_title %}`. O título da aba fica "Sistema - GeCap" em todas essas telas
   (ex.: `jetons_list.html`, `conferencia_processo.html`).
3. **`base_list.html` injeta checkboxes de seleção em toda listagem que não tem um.** Listas sem
   ação em lote ganham uma coluna de seleção que não faz nada. Ao mesmo tempo, o script precisa
   conhecer 13 classes de checkbox diferentes para não duplicar nas que têm.

Os três somem com componentes únicos: o (1) com a lista de documentos somente leitura, o (2)
com um bloco de título padronizado e o (3) com a seleção em lote explícita (seção 5.2).

## 5. Arquitetura-alvo

### 5.1 Princípios

- **Especificação em Python, renderização em partial.** Colunas, campos e ações são dados
  declarados perto da view (ou registrados por nome). Templates não decidem o que mostrar, só como.
- **O YAML escolhe, não descreve.** A definição do workflow aponta para especificações registradas
  (`lista: processo_padrao`), nunca para campos de modelo ou HTML. Mantém o YAML legível para
  quem configura um órgão e evita que um erro de digitação no YAML vire um erro de template.
- **Componente com contrato.** Cada partial documenta os parâmetros no cabeçalho (como já faz
  `_documento_formset_generic.html`) e tem um único arquivo JS, inicializado por atributos
  `data-*`, sem depender do layout que o inclui.
- **Telas sob medida compõem; não copiam.** Uma tela registrada pode ter layout próprio, mas a
  tabela, o badge, a seleção e os documentos dela são os mesmos componentes.

### 5.2 Pacote `commons/ui/`

```
commons/ui/
  __init__.py
  listas.py          # Coluna, AcaoLinha, AcaoLote, FiltroRapido, ListaSpec
  resumos.py         # CampoResumo, ResumoSpec (blocos <dl> de dados)
  documentos.py      # FonteDocumentos: resolve manager, chave de download segura, permissões
  registro.py        # LISTAS, RESUMOS: registro por nome (para o YAML referenciar)
  templatetags/ui.py # {% lista %}, {% status_badge %}, {% resumo %}, {% documentos %}, {% acoes_transicao %}
commons/templates/ui/
  lista/_tabela.html, _celula.html, _filtros_rapidos.html, _barra_lote.html, _paginacao.html
  status/_badge.html
  resumo/_dl.html
  documentos/_lista.html, _editor.html, _visualizador.html
  revisao/_cabecalho.html, _acoes.html, _fila_nav.html
commons/static/js/ui/
  selecao_lote.js, documentos_editor.js, documentos_visualizador.js
```

`templatetags` e os partials atuais (`_documento_formset_generic`, `_documento_preview_widget`,
`_revisao_*`) migram para cá; os nomes antigos ficam como `{% include %}` de compatibilidade até
a última tela trocar.

### 5.3 Listagens

Especificação:

```python
# apps/pagamentos/ui.py
from commons.ui.listas import AcaoLinha, Coluna, FiltroRapido, ListaSpec
from commons.ui.registro import registrar_lista

PROCESSO_PADRAO = registrar_lista(ListaSpec(
    nome="processo_padrao",
    colunas=[
        Coluna("id", "#", tipo="id"),
        Coluna("credor", "Credor"),
        Coluna("n_nota_empenho", "Empenho"),
        Coluna("data_pagamento", "Data Pagamento", tipo="data"),
        Coluna("valor_liquido", "Valor Líquido", tipo="moeda"),
        Coluna("estado", "Status", tipo="status"),
        Coluna("alertas", "Alertas", tipo="alertas", ordenavel=False),
    ],
    filtros_rapidos=[
        FiltroRapido("com_pendencia", "Com Pendências", cor="danger"),
        FiltroRapido("com_retencao", "Com Retenção", cor="warning"),
        FiltroRapido("sem_pendencias", "Sem Pendências", cor="success"),
    ],
    vazio="Nenhum processo nesta etapa.",
))
```

Uso no template (lista genérica ou tela registrada):

```django
{% extends "layouts/base_list.html" %}
{% load ui %}
{% block table %}{% lista spec itens acoes=acoes lote=lote %}{% endblock %}
```

O que `{% lista %}` resolve:

- **Cabeçalho e ordenação**: `<th data-campo>` gerado das colunas `ordenavel=True`; o
  `sort_fields` de `render_filtered_list` passa a vir da própria especificação.
- **Células por tipo**: `id`, `texto`, `data`, `moeda`, `status`, `alertas`, `booleano`, `link`.
  Um tipo novo é um ramo em `ui/lista/_celula.html`, uma vez.
- **Status**: `{% status_badge obj %}` lê rótulo e `cor` do `Estado` no motor; enquanto o objeto
  não estiver no motor, cai no `status.opcao_status` atual com uma cor padrão. Substitui os 27
  badges à mão.
- **Seleção em lote explícita**: só aparece quando a view passa `lote` (lista de `AcaoLote`, que,
  no motor, são as transições com `em_lote: true` que saem do estado). Um único
  `selecao_lote.js` com `data-lote-item` / `data-lote-contador` / `data-lote-acao` substitui os 12
  scripts e o bloco de autoinjeção de `base_list.html`.
- **Ações por linha**: `AcaoLinha("Conferir", url_name=..., icone=...)` ou, no motor, a tela de
  decisão da etapa.

Ligação com o workflow (fila genérica do plano, seção 4.10.2):

```yaml
estados:
  pago_em_conferencia:
    rotulo: "Em Conferência"
    cor: info
    fila: {titulo: "Conferência", icone: bi-clipboard-check, lista: processo_padrao}
```

A view genérica `/fluxo/<workflow>/<estado>/` busca `LISTAS[estado.fila["lista"]]`, aplica o
FilterSet do modelo, monta `lote` a partir das transições `em_lote` e renderiza o mesmo template.
Conferência, contabilização, autorização e arquivamento deixam de ter template próprio.

As três listas de verbas (jetons, reembolsos, auxílios) viram uma especificação cada (as colunas
diferem em uma ou duas) sobre um único template, aproveitando `_VERBA_CONFIG`.

### 5.4 Revisão (tela de decisão)

`base_review.html` já separa visualizador e painel. Falta preencher os blocos com componentes:

| Bloco | Hoje | Componente |
|---|---|---|
| `review_topbar` | Cabeçalho copiado | `ui/revisao/_cabecalho.html` (título da etapa, identificação, valor, `{% status_badge %}`) + `_fila_nav.html` |
| `document_viewer` | Widget + lista de docs à mão | `{% documentos obj modo="revisao" %}`: visualizador e lista somente leitura, já ligados |
| `review_panel` | `<dl>` de 10 campos copiado | `{% resumo "processo_padrao" obj %}` + campos de `formulario:` da transição |
| `queue_navigation` | `_revisao_acoes.html` com `aprovar_url` fixo | `{% acoes_transicao obj %}`: botões das transições disponíveis, desabilitados com motivo quando a guarda bloqueia; justificativa e confirmação conforme a definição |

Com isso `conferencia_processo`, `contabilizacao_processo` e `conselho_processo` viram um
`revisao_etapa.html`. As revisões de verbas e de suprimentos usam os mesmos blocos com outra
especificação de resumo e outra fonte de documentos.

### 5.5 Telas sob medida

Telas registradas (`tela: contas_a_pagar`, `tela: lancamento_bancario`, no plano 4.10.3) mantêm
view e template próprios. A regra é que **o específico fica no template da tela e o resto é
componente**:

```django
{# pagamentos/contas_a_pagar.html #}
{% extends "layouts/base_batch.html" %}
{% load ui %}
{% block filter_form %}{% include "pagamentos/contas_a_pagar/_filtros_forma_pagamento.html" %}{% endblock %}
{% block table %}{% lista spec itens lote=lote %}{% endblock %}
{% block list_footer %}{% include "pagamentos/contas_a_pagar/_montagem_lote.html" %}{% endblock %}
```

- Painéis multiestado (contas a pagar com 4 estados, lançamento com 2) recebem um partial
  `ui/lista/_abas_estado.html` que gera uma aba por estado do painel declarado em `paineis:`.
- Painéis operacionais que hoje estendem `base_detail` sem ser detalhe (`lancamento_bancario`,
  `home`, `documentos_fiscais`, `painel_comprovantes`) passam para um layout próprio,
  `layouts/base_painel.html`: cabeçalho, slots de seção, sem o botão "voltar" de detalhe.
- Partials específicos ficam numa pasta com o nome da tela (`pagamentos/contas_a_pagar/`),
  não em `partials/` misturados.

### 5.6 Hub e edição

O hub (`process_detail`) já calcula `spokes` e `spokes.regras` a partir do bloqueio do status.
Os cards de spoke podem vir de uma lista declarada (`SpokeSpec(nome, rotulo, icone, url_name,
visivel_quando)`) cuja visibilidade lê `Estado.bloqueio` do motor (`formulario`,
`somente_documentos`, `total`). As seções do hub (documentos, pendências, liquidações,
retenções) passam a usar `{% documentos obj modo="hub" %}` e `{% lista %}` com paginação.

Para formulários, `base_form.html` ganha `{% block largura %}`; telas com documentos usam o
layout de duas colunas descrito em 5.7.

### 5.7 Documentos

Um componente, três modos, uma fonte de dados:

```django
{% documentos processo modo="hub" %}       {# lista compacta, paginada, link para editar #}
{% documentos processo modo="revisao" %}   {# lista + visualizador lado a lado, só leitura #}
{% documentos processo modo="edicao" formset=documento_formset %}  {# editor completo #}
```

`FonteDocumentos` (em `commons/ui/documentos.py`) resolve, para qualquer modelo com documentos:
o manager (`processo.documentos`, `diaria.documentos`…), a chave de `arquivo_seguro_detail`, os
tipos permitidos e se o usuário pode editar. É a generalização do `_VERBA_CONFIG` de verbas para
todos os donos de documentos. **A ordem é sempre `ordem, id`, aplicada pela fonte**: é isso que
faz toda tela "herdar" a mesma ordenação, em vez de cada template iterar o manager por conta
própria.

#### Editor (modo `edicao`)

Layout em duas colunas, a lista à esquerda e o visualizador fixo (`position: sticky`) à direita:

```
┌──────────────────────────────────────────┬──────────────────────────────┐
│ Documentos do Processo #123   7 docs     │  Pré-visualização            │
│ ┌──────────────────────────────────────┐ │                              │
│ │  Solte arquivos aqui ou selecione    │ │   ┌──────────────────────┐   │
│ └──────────────────────────────────────┘ │   │                      │   │
│ ⠿ [mini] 1  Nota de Empenho   ne.pdf  🔒 │   │   (página do PDF     │   │
│ ⠿ [mini] 2  Nota Fiscal       nf.pdf     │   │    selecionado)      │   │
│ ⠿ [mini] 3  Boleto            bol.pdf ▸  │   │                      │   │
│   ...                                    │   └──────────────────────┘   │
│ [Tipo em lote ▾] [Aplicar]               │  ◂ anterior   próximo ▸      │
│                     [Ver PDF consolidado]│  Abrir em nova aba           │
└──────────────────────────────────────────┴──────────────────────────────┘
```

- **Reordenar**: arrastar pela alça, com toque e indicador de posição. Recomenda-se trocar o
  drag-and-drop nativo por [SortableJS](https://sortablejs.github.io/Sortable/) (sem jQuery,
  ~45 KB, suporte a toque e animação), servido de `static/` como os demais vendors. Alternativa
  por teclado: `Alt+↑`/`Alt+↓` na linha focada. O input numérico "Ord." vira campo oculto,
  sincronizado.
- **Inserir na posição**: arquivos soltos sobre a lista entram na posição de soltura, não no fim.
- **Visualizar**: clicar na linha abre no painel direito; `↑`/`↓` navega entre documentos.
  Arquivos ainda não enviados são exibidos via `URL.createObjectURL` (já implementado).
- **Miniatura**: primeira página renderizada no navegador com pdf.js (sem custo no servidor);
  imagens usam o próprio arquivo.
- **PDF consolidado**: botão que abre `processo_pdf_detail` na **ordem salva**. Enquanto houver
  alterações não salvas, o botão mostra o aviso "salve para atualizar o consolidado".
- **Gravar a ordem (decidido: só no submit)**: nada é gravado ao arrastar. Ordem, uploads, tipos
  e exclusões vão juntos no submit do formset, como hoje. Ao salvar, um modal de confirmação
  resume as alterações ("3 documentos reordenados, 1 adicionado, 1 removido, 2 com tipo
  alterado"), com a nova ordem listada, e só então envia. Enquanto houver alterações não salvas,
  o cabeçalho do editor mostra "alterações não salvas", há um botão "Desfazer alterações" que
  restaura a ordem carregada, e a página avisa antes de sair (`beforeunload`). No servidor, a
  normalização da ordem (1..n sem buracos, desempate por `id`) fica num serviço
  `reordenar_documentos(manager, ids)` em `commons/shared/document_services.py`, chamado pelo
  action de salvar de cada dono.
- **Específicos por dono**: o único que existia, extrair a linha digitável do boleto, saiu do
  editor e foi para o lançamento bancário, onde ela é usada
  (`extrair_codigos_barras_lancamento_action`, serviço `apps/pagamentos/services/codigo_barras.py`).
  O partial genérico ficou sem nenhuma regra de processo.
- **Sem jQuery**: `documentos_editor.js` reescrito em JS puro, para o componente funcionar em
  qualquer layout.

#### Visualizador

Um só: `documentos_visualizador.js`, a partir do `DocumentoPreviewWidget` atual. O
`preview_modal.html` de `pagamentos` (290 linhas, API JSON própria) passa a abrir o mesmo
componente dentro de um modal, recebendo a lista da `FonteDocumentos`.

## 6. Sequência sugerida

Cada passo é mesclável sozinho e não depende do motor; quando a fase correspondente do plano
chegar, só a fonte dos parâmetros muda.

| Passo | Entrega | Telas afetadas | Ligação com o plano |
|---|---|---|---|
| 0 | Corrigir os 3 defeitos da seção 4 | `process_detail`, 33 títulos, `base_list` | — |
| 1 | `FonteDocumentos` + `{% documentos %}` modos `hub` e `revisao`; visualizador único | 10 listas de documentos à mão | — |
| 2 | Editor de documentos em duas colunas, SortableJS, confirmação de alterações no submit, miniaturas (pdf.js), sem jQuery | 3 telas atuais + suprimentos, reembolsos, jetons, auxílios | — |
| 3 | `ListaSpec`, `{% lista %}`, `{% status_badge %}`, `selecao_lote.js` | Conferência, contabilização, autorização, arquivamento, listas de verbas | Fase 2 (badge passa a ler `Estado.cor`) |
| 4 | Componentes de revisão + `revisao_etapa.html` | 3 revisões pós-pagamento, depois verbas e suprimentos | Fase 6 (`{% acoes_transicao %}` lê o motor) |
| 5 | `base_painel.html`, abas por estado, refatorar telas sob medida para compor componentes | Contas a pagar, lançamento, home, documentos fiscais, comprovantes | Fase 6 (`paineis:` e telas registradas) |
| 6 | Fila genérica `/fluxo/<workflow>/<estado>/` e remoção dos templates substituídos | Telas do passo 3 e 4 | Fase 6 |

Os passos 1 e 2 entregam o ganho de uso mais visível (documentos) e são os de menor risco: não
mexem em regras de negócio, só em apresentação.

### 6.1 Estado da implementação

**Passo 0: concluído.** Hub do processo exibe os links dos documentos via `arquivo_seguro_detail`
(regressão em `commons/tests/test_ui_documentos.py`); os 33 templates usam `page_title`;
`base_list.html` não injeta mais checkboxes.

**Passo 1: concluído, com uma simplificação.** O componente existe como
`{% load ui_documentos %}{% documentos itens chave modo=... %}`
(`commons/templatetags/ui_documentos.py`, partials em `commons/templates/ui/documentos/`). Em vez
da `FonteDocumentos` com registro por modelo, a view (ou o template) passa os itens e a chave de
download segura explicitamente; o componente aplica a ordem canônica (`ordem`, `id`). A
`FonteDocumentos` continua sendo o passo natural quando o modo `edicao` também passar pelo
componente. Em uso: hub do processo (modo `hub`, paginação por HTMX), conferência,
contabilização, conselho, revisão de prestação e de solicitação de verba (modo `revisao`),
gestão de diária, edição de reembolso e cartões de verbas no processo (modo `lista`). O
visualizador ficou idempotente e ganhou clique na linha e navegação por ↑/↓.

Ficaram de fora por não serem listas de `DocumentoBase`: `documentos_fiscais.html` (visualizador
próprio), despesas e prestação de suprimentos (um arquivo por registro), devoluções e
assinaturas. O `preview_modal.html` de `pagamentos` ainda não usa o visualizador único.

**Passo 2: concluído.** Layout em duas colunas com visualizador fixo
(`{% block form_max_width %}` em `base_form.html`), SortableJS pela alça, Alt+↑/↓, soltar
arquivos sobre a lista na posição, campo `ordem` oculto com posição exibida, aviso de alterações
não salvas com "Descartar alterações", aviso ao sair da página e modal de confirmação no submit.
Completado depois:

- **Miniaturas** da 1ª página (PDF) ou da imagem em cada linha, inclusive de arquivos ainda não
  enviados (blob local): `commons/static/js/ui/miniaturas.js`, renderização sob demanda
  (IntersectionObserver, uma por vez) com pdf.js 6.5 servido de `commons/static/vendor/pdfjs/` e
  importado só quando há miniatura na tela. Clicar na miniatura abre a pré-visualização.
- **`reordenar_documentos`** (`commons/shared/document_services.py`): depois de gravar o formset,
  renumera `ordem` para 1..n (sem lacunas de exclusões nem empates), na mesma transação. Chamado
  nos editores do processo de pagamento, do processo de verbas, da prestação de diária e das
  verbas abaixo.
- **Editor nas verbas**: reembolso, jeton e auxílio ganham o mesmo editor
  (`apps/verbas_indenizatorias/views/documentos/`, rotas `<tipo>_documentos_detail` e
  `<tipo>_documentos_action`, permissão de gestão de cada tipo). Editável só em rascunho; depois
  fica em leitura. O upload avulso de reembolso (`registrar_comprovante_reembolso_action`) saiu, e
  jetons e auxílios, que não tinham onde anexar documentos, passam a ter.
- Corrigido: linhas reexibidas após erro de validação (arquivo novo, ainda sem `id`) quebravam o
  editor ao montar o link seguro.

Fora de escopo por decisão: **jQuery no editor**. `base_form.html` carrega jQuery para as máscaras
(`jquery.mask`) de qualquer forma, então reescrever o editor em JavaScript puro não tiraria o
jQuery de nenhuma página; o ganho real viria de substituir as máscaras, trabalho separado.
**Suprimentos** não usam o editor: cada despesa tem um único comprovante, vinculado ao registro
da despesa, e não uma lista ordenável de documentos.
Testes: `tests/e2e/test_editor_documentos.py` (inclui miniaturas),
`commons/tests/test_reordenar_documentos.py`,
`apps/verbas_indenizatorias/tests/test_documentos_verba.py`.

**Passo 3: concluído.** Componente de listagem declarativo: `ListaSpec`/`Coluna`/`AcaoLinha`/
`FiltroRapido`/`Bloqueio` (`commons/ui/listas.py`), tags `lista_cabecalho`, `lista_linhas`,
`filtros_rapidos`, `status_badge` e `botao_lote` (`commons/templatetags/ui_listas.py`) e seleção
em lote única (`commons/static/js/ui/selecao_lote.js`, por grupo, com contador, botões
habilitados só com seleção e confirmação). As cores de status vêm de `Estado.cor` na definição do workflow e, para rótulos fora dela, das
regras de `commons/ui/status.py`. Specs em `apps/pagamentos/ui.py` (conferência,
contabilização, autorização, arquivados) e `apps/verbas_indenizatorias/ui.py` (jetons,
reembolsos, auxílios, com a regra "só verbas revisadas sem processo podem ser agrupadas"); as
views usam `spec.campos_ordenacao`, então cabeçalho e ordenação no servidor não divergem mais. O
JavaScript `checkAll` copiado em cada template foi removido. [Template Tiers](template_tiers.md)
foi reescrito com os layouts e blocos reais. Testes: `commons/tests/test_ui_listas.py` e
`tests/e2e/test_selecao_lote.py`.

**Cobertura das listagens (complemento do passo 3): concluída para as filas principais.** Também
usam o componente: diárias (com o botão de vincular a processo existente como partial de ações),
suprimentos, a tabela de pendências do arquivamento e contas a pagar. `base_batch.html` passou
a usar a mesma seleção em lote (grupo `lote`, mestre na barra fixa e no cabeçalho sincronizados,
contador e botões desabilitados sem seleção) e a mesma ordenação por cabeçalho
(`commons/static/js/ui/ordenacao.js`, extraída de `base_list.html`); some o `id="batchCheckAll"`
duplicado. Os partials de coluna e de ações enxergam o contexto da página. O processo integral
arquivado agora é baixado pelo download seguro (chave `processo_arquivo_final`, permitido a quem
tem `pode_arquivar`), não mais pelo `/media/` direto. Testes:
`apps/pagamentos/tests/test_download_arquivo_final.py` e
`tests/e2e/test_contas_a_pagar_lote.py`.

Continuam sob medida, de propósito: lançamento bancário (um cartão por processo, com dados
bancários e códigos de barras) e os painéis de revisão. Ainda em HTML próprio, candidatas à
conversão quando forem tocadas: credores, tabela de valores unitários, painéis de pendências,
contingências, devoluções, liquidações, auditoria, reuniões, painel de impostos e as filas de
revisão de prestações e solicitações.

**Ligação com o workflow (fase ponte): concluída.** Filas, cores de status e a sidebar do módulo
de pagamentos passaram a vir de `workflows/processo_pagamento.yaml` (`paineis:` e `Estado.cor`),
sem trocar o campo de status do modelo; detalhes na seção "Fase ponte" do
[plano](plano_reestruturacao_workflow.md). `{% status_badge %}` lê `Estado.cor` primeiro. Testes:
`tests/integridade/test_workflow_processo.py`, `tests/fluxos/test_navegacao_workflow.py` e
`commons/workflow/tests/test_paineis.py`.

## 7. Decisões

- **Ordem gravada só no submit**, com modal de confirmação que resume as alterações (seção 5.7).
  Nada é persistido ao arrastar.
- **Miniaturas renderizadas no navegador** com pdf.js: sem processamento nem armazenamento no
  servidor.
- **SortableJS** para reordenar (toque, animação, indicador de posição), servido de
  `commons/static/vendor/sortablejs/` (ver `commons/static/vendor/README.md`).
- **HTMX** para trocas parciais de HTML (paginação, filtros, abas), servido de
  `commons/static/vendor/htmx/` e carregado em `base.html` com o cabeçalho `X-CSRFToken`. Padrão
  adotado: o link mantém `href` (funciona sem JS) e acrescenta `hx-get` + `hx-select` +
  `hx-target` apontando para o próprio componente, de modo que a view não precisa de um endpoint
  de fragmento. Primeiro uso: paginação dos documentos no hub.
