# Motor de Workflow (`commons.workflow`)

Guia de uso do motor configurável de estados. Desenho e decisões:
[Plano de Reestruturação](../arquitetura/plano_reestruturacao_workflow.md) e
[ADRs 0001–0004](../arquitetura/adr/index.md). Termos (marco, guarda, overlay, papel...):
[Glossário do Workflow Configurável](../arquitetura/glossario_workflow.md).

!!! info "Estado atual"
    Fase 1 concluída: o motor existe e está testado, mas **nenhuma entidade de domínio usa o
    motor ainda**. `Processo` migra na Fase 2.

## Peças

| Peça | Onde | Quem mexe |
|---|---|---|
| Definição do fluxo (estados, transições, papéis, guardas) | `workflows/*.yaml` | Implantador / desenvolvedor, via PR |
| Ajustes por instalação | `$WORKFLOW_OVERLAY_DIR/*.override.yaml` e `papeis.yaml` | Implantador |
| Guardas, condições e efeitos | `commons/workflow/guardas/` (genéricos) e `<app>/workflow_regras.py` (domínio) | Desenvolvedor |
| Motor | `commons/workflow/engine.py` | Raramente |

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
  estado. Use marcos (`destino.marco`) e propriedades (`destino.selado`).
- Guarda retorna lista de mensagens prontas para o usuário; lista vazia = liberado.
- Efeitos com I/O externo devem usar `transaction.on_commit`.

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

## 5.1 Telas e código do processo de pagamento

`apps/pagamentos` não fixa códigos de estado, transição ou painel (`apps/pagamentos/fluxo.py`):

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
`tests/workflow_alternativo/definicoes/`.

## 6. Comandos

```bash
python manage.py workflow_validar                 # valida tudo; falha (exit 1) se houver erro
python manage.py workflow_diagrama pedido         # Mermaid stateDiagram-v2 da versão vigente
python manage.py workflow_diagrama pedido --versao 1
```

## 7. Testes

`commons/workflow/tests/` usa modelos próprios (`PedidoTeste`, `ItemTeste`) cujas tabelas são
criadas no `conftest.py` (sobrescrita de `django_db_setup`), fora das migrações. Para testar uma
definição alternativa, monte um `Repositorio` e instale-o com
`carregador.definir_repositorio(repo)`; restaure com `definir_repositorio(None)`.
