# Template Tiers: layouts e componentes

As páginas do GeCap herdam de `base.html` por meio de um dos cinco layouts de
`commons/templates/layouts/` e montam o conteúdo com componentes reutilizáveis (template tags de
`commons/templatetags/`). Nunca escreva HTML standalone: **estenda um layout**.

Para o padrão de views associado, consulte [Manager-Worker](manager_worker.md) e
[Hub-and-Spoke](hub_spoke.md). O histórico e o plano de modularização estão em
[Avaliação de modularização](avaliacao_modularizacao_templates.md).

## Arquitetura

```
                              base.html
                                  │
     ┌─────────────┬──────────────┼──────────────┬──────────────┐
     │             │              │              │              │
base_list.html base_batch.html base_detail.html base_form.html base_review.html
  Listagens    Filas de lote   Hubs (read-only) Spokes de    Revisão com
  filtradas    (seleção+ação)                   edição       visualizador
```

## Tier 1: `base.html`

Estrutura HTML, navbar, mensagens, Bootstrap e HTMX (com o cabeçalho `X-CSRFToken` no `<body>`).
Blocos: `page_title`, `extra_css`, `content`, `extra_js`. Só os layouts o estendem diretamente
(exceção: páginas de erro como `403.html`).

## Tier 2: layouts

| Layout | Uso | Blocos |
|---|---|---|
| `base_list.html` | Listagem com filtros, ordenação por cabeçalho e paginação; seleção em lote opcional | `page_heading`, `page_subtitle`, `page_actions`, `filter_card`, `filter_title`, `filter_form`, `batch_form_open`, `table_headers`, `table_rows`, `batch_form_close`, `table_footer`, `list_footer`, `extra_js` |
| `base_batch.html` | Filas operacionais com ações em lote (ex.: contas a pagar) | `page_heading`, `page_subtitle`, `page_actions`, `filter_form`, `batch_actions`, `table_headers`, `table_rows`, `table_footer`, `list_footer`, `extra_js` |
| `base_detail.html` | Hub de um registro: cabeçalho, ações para spokes, corpo read-only | `detail_breadcrumb`, `detail_header`, `detail_actions`, `detail_body`, `extra_modals` |
| `base_form.html` | Spoke de edição (um objetivo por formulário) | `page_heading`, `page_subtitle`, `page_actions`, `form_enctype`, `form_max_width`, `form_fields`, `form_actions`, `extra_js` |
| `base_review.html` | Revisão/aprovação com documentos ao lado | `review_topbar`, `queue_navigation`, `document_viewer`, `review_panel`, `review_extra_css`, `extra_modals` |

`base_list.html` liga as colunas `<th data-campo="...">` à ordenação (`?ordem=&direcao=`) e
carrega `js/ui/selecao_lote.js`.

## Componentes

### Listagens: `{% load ui_listas %}`

A tabela é descrita por uma `ListaSpec` (`commons/ui/listas.py`) num módulo `ui.py` do app
(`apps/pagamentos/ui.py`, `apps/verbas_indenizatorias/ui.py`). A view usa
`spec.campos_ordenacao` como mapa de ordenação e envia `spec` no contexto, de modo que cabeçalho
clicável e ordenação no servidor vêm da mesma fonte.

```python
# apps/<app>/ui.py
JETONS = ListaSpec(
    nome="jetons",
    colunas=(
        Coluna("numero_sequencial", "Nº Seq.", ordenar_por="numero_sequencial"),
        Coluna("status", "Status", tipo="status", ordenar_por="status__status_choice"),
        Coluna("valor_total", "Valor Total", tipo="moeda", ordenar_por="valor_total"),
        Coluna("processo", "Processo", tipo="template", template="verbas/listas/_processo.html"),
    ),
    acoes=(AcaoLinha("Gerenciar", "verbas_indenizatorias:jeton_detail", "bi-gear"),),
    nome_lote="verbas_selecionadas",
    bloqueio_lote=bloqueio_agrupamento,  # item -> Bloqueio | None
)
```

```django
{% extends "layouts/base_list.html" %}
{% load ui_listas %}
{% block table_headers %}{% lista_cabecalho spec lote="jetons" %}{% endblock %}
{% block table_rows %}{% lista_linhas spec jetons lote="jetons" %}{% endblock %}
```

Tipos de coluna: `id`, `texto`, `data`, `moeda`, `status` (badge) e `template` (partial com `item`
no contexto). Outras tags:

- `{% status_badge obj "padrão" %}`: badge com a cor do estado na definição do workflow ou, fora
  dela, inferida do rótulo (`commons/ui/status.py`);
- `{% filtros_rapidos spec filtro_ativo %}`: botões de filtro pré-definido;
- `{% botao_lote "grupo" url "Rótulo" nome="processo_ids" confirmar="..." %}`: formulário fora da
  tabela que envia a seleção.

Seleção em lote: checkboxes com `data-lote-item="<grupo>"`, mestre `data-lote-mestre`, contador
`data-lote-contador`, botões `data-lote-acao` (habilitados só com seleção) e
`data-lote-confirmar` para pedir confirmação.

### Documentos: `{% load ui_documentos %}`

`{% documentos itens chave modo="revisao|hub|lista" %}` exibe documentos na ordem canônica
(`ordem`, `id`) com link seguro (`pagamentos:arquivo_seguro_detail <chave> <id>`). O modo
`revisao` inclui o visualizador; o modo `hub` pagina por HTMX. A edição usa
`commons/partials/_documento_formset_generic.html` (arrastar para ordenar, confirmação no submit).

### Navegação por workflow: `{% load ui_fluxo %}`

`{% etapas_do_usuario "processo_pagamento" "pagamento" %}` gera os links da sidebar a partir dos
`paineis:` da definição (`workflows/*.yaml`): só os que o usuário opera, na ordem do fluxo, com o
total de itens. Nas views, `filtro_painel(workflow, painel)` (`commons/ui/fluxo.py`) dá o filtro da
fila, para que menu, contador e listagem usem os mesmos estados.

## Regras

1. Estenda um layout; não estenda `base.html` em páginas comuns.
2. Listar → `base_list`/`base_batch`; hub → `base_detail`; editar → `base_form`;
   revisar → `base_review`.
3. Tabelas novas usam `ListaSpec` + `lista_cabecalho`/`lista_linhas`; células específicas viram
   partials de coluna `template`, não HTML repetido no template da página.
4. Sem regra de negócio em template: condições como "pode ser agrupado" ficam na spec ou na view.
5. Use os nomes de bloco da tabela acima; um bloco que não existe no layout é ignorado sem erro.
