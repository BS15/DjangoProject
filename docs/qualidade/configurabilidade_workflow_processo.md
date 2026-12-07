# Configurabilidade do workflow do processo de pagamento

Teste de estresse da configurabilidade do processo de pagamento (`workflows/processo_pagamento.yaml`)
contra seis workflows propositalmente diferentes do fluxo CRECI-SC. Só processos; verbas e suprimentos
ficam com as definições do repositório. Interface testada de forma superficial, com o test client do
Django (sem crawler e sem Playwright).

- Definições: `tests/workflow_alternativo/definicoes/<cenario>/`
- Testes: `tests/workflow_alternativo/test_configurabilidade.py` (152 casos, todos passam; cada
  correção tem o código `CFG-xx` desta página)
- Rodar: `python -m pytest tests/workflow_alternativo -q`
- Como configurar: `docs/desenvolvedor/motor_workflow.md`, seção 5.1

## Veredito

**Antes:** o motor era configurável e a aplicação não. As telas e serviços fixavam códigos de painel,
de transição e de estado do CRECI-SC; renomear derrubava 8 telas com erro 500 e ligar um overlay
deixava órfãos os processos existentes.

**Agora:** os seis cenários funcionam de ponta a ponta. O código de `apps/pagamentos` passou a falar
com o YAML por quatro contratos, conferidos pelo system check:

1. **Ações** (`acao:` na transição): o código chama `autorizar`, `lancar`…; o YAML diz qual transição
   responde a cada ação, a partir de cada estado. A falta de uma ação gera `workflow.W001` na carga e,
   na tela, uma mensagem em vez de erro 500.
2. **Rotas** (`url:` no painel): cada tela de lista mostra os estados dos painéis ligados à sua rota, em
   todas as versões carregadas. Rota sem painel vira `workflow.W002` e a tela responde "não configurada"
   (404) em vez de 500.
3. **Etiquetas** de estado (`pre_autorizacao`, `aceita_retencao_tardia`, `entrada_pagamento`,
   `aprovado_conselho`) e o atributo `selado` substituem as listas fixas de `EstadoProcesso`.
4. **Papéis**: uma tela abre para quem tem a permissão Django de sempre **ou** o papel do painel/da
   transição no YAML. Interface e motor usam a mesma regra de papel.

Painel sem tela própria ganha a tela genérica `processos/fluxo/<codigo>/`, e o Hub do processo mostra
como botões as transições que o código não conhece (com justificativa, formulário e anexo do YAML).

## Cenários

| Cenário | O que muda em relação ao CRECI-SC | Antes | Agora |
|---|---|---|---|
| `simplificado` | 5 estados, sem empenho e sem liquidação; papéis só por grupo; formulário tipado no pagamento; devolução para correção | 8 telas com erro 500; selo ignorado | telas próprias respondem "não configurada"; painéis genéricos e botões do Hub operam o fluxo inteiro; `pago` selado |
| `renomeado` | mesma topologia, todos os códigos trocados (estados, transições, painéis) | 8 telas com erro 500, botões somem | igual ao CRECI-SC, via `acao:` e `url:` |
| `condicional_correcao` | triagem com desvios por `quando`; correção a partir de `"*"` | 7 telas com erro 500; desvio não exclusivo; `"*"` reabria finais | desvio exclusivo (`campo_menor_ou_igual`); `"*"` só em não finais |
| `analise_paralela` | pareceres jurídico e contábil como auto-transições | 8 telas com erro 500; conclusão sem pareceres | guarda `transicao_registrada` exige os dois pareceres |
| `versao2` | v1 e v2 coexistem; a v2 tira o conselho e põe auditoria externa | processos v1 sumiam dos painéis | painéis somam as versões; estado novo selado |
| `dupla_alcada_overlay` | overlay: parecer jurídico antes da autorização e 2ª assinatura do presidente | processos antigos órfãos; etapas novas sem tela | versão base vira apelido; etapas novas na tela genérica |

## Correções aplicadas

| Código | Correção | Onde |
|---|---|---|
| CFG-01 | Telas filtram pelos painéis da sua rota (`filtro_da_rota`), em vez do código; rota sem painel responde "não configurada" e gera `workflow.W002` | `commons/ui/fluxo.py`, `apps/pagamentos/views/acesso_fluxo.py`, `commons/workflow/checks.py` |
| CFG-02 | `acao:` na transição; motor resolve por ação a partir do estado atual; lotes sem KeyError; ação ausente gera `workflow.W001` e mensagem na tela | `commons/workflow/definicao.py`, `engine.py`, `apps/pagamentos/fluxo.py`, `views/helpers/payment_builders.py`, `services/acoes_lote.py` |
| CFG-03 | Overlay registra a versão base como apelido da versão mesclada; versão `X+...` desconhecida cai na base `X` | `commons/workflow/carregador.py` |
| CFG-04 | Selo lido do `selado:` do YAML (`fluxo.esta_selado`) em modelo, guardas, cancelamento, sincronização, suprimentos e verbas | `apps/pagamentos/fluxo.py`, `commons/shared/processo_guards.py` |
| CFG-05 | Etiquetas de estado e origens/destinos de ação substituem as listas e comparações de `EstadoProcesso`; estado de entrada por etiqueta; filtro de status com estados do YAML | views e serviços de `apps/pagamentos`, `retencoes`, `verbas_indenizatorias`, `desenvolvedor` |
| CFG-06 | Acesso = permissão Django **ou** papel do YAML (`tela_de_painel`, `acao_de_fluxo`); `usuario_tem_papel` da interface delega ao motor | `apps/pagamentos/views/acesso_fluxo.py`, `commons/ui/fluxo.py` |
| CFG-07 | Tela genérica de painel com lote, e botões no Hub para transições sem tela própria (justificativa, formulário, anexo) | `apps/pagamentos/views/fluxo_generico.py`, `templates/pagamentos/painel_fluxo.html`, `partials/_acoes_fluxo.html` |
| CFG-08 | `"*"` expande para os estados não finais | `commons/workflow/definicao.py` |
| CFG-09 | Condições complementares `campo_menor_ou_igual`, `campo_diferente`, `campo_nao_contem` | `commons/workflow/guardas/campos.py` |
| CFG-10 | Guarda `transicao_registrada` sobre a trilha desde a entrada no estado atual | `commons/workflow/guardas/trilha.py` |
| CFG-11 | Filtros de painel e conjuntos de estados consideram todas as versões carregadas | `commons/ui/fluxo.py`, `apps/pagamentos/fluxo.py` |
| Menor | Menu lateral ganha a seção "outras" para painéis de `secao` desconhecida | `commons/templates/partials/sidebar.html` |

### O que ficou de fora

- As mensagens das guardas de domínio ainda citam rótulos do CRECI-SC (testes de snapshot dependem delas).
- `marco`, `fila` e `tela` continuam só informativos.
- O painel de Liquidações segue listando notas sem filtrar o estado do processo.
- As tuplas de `EstadoProcesso` ficaram como catálogo (dados fictícios, testes); nenhuma regra depende delas.

## Diagnóstico original (antes das correções)

### CFG-01: telas de painel procuram painéis por código fixo (erro 500)

Oito telas chamam `filtro_painel(PROCESSO_PAGAMENTO, "<código>")`, que levanta `LookupError` quando o
painel não existe (`commons/ui/fluxo.py:102-114`):

| Tela | Código fixo | Local |
|---|---|---|
| A Empenhar | `a_empenhar` | `apps/pagamentos/views/pre_payment/empenho/panels.py:31` |
| Contas a Pagar | `contas_a_pagar` | `apps/pagamentos/views/payment/contas_a_pagar/panels.py:21` |
| Autorização | `autorizacao` | `apps/pagamentos/views/payment/autorizacao/panels.py:25` |
| Comprovantes | `comprovantes` | `apps/pagamentos/views/payment/comprovantes/panels.py:15` |
| Conferência | `conferencia` | `apps/pagamentos/views/post_payment/conferencia/panels.py:23` |
| Contabilização | `contabilizacao` | `apps/pagamentos/views/post_payment/contabilizacao/panels.py:24` |
| Conselho | `conselho` | `apps/pagamentos/views/post_payment/conselho/panels.py:23` |
| Arquivamento | `arquivamento` | `apps/pagamentos/views/post_payment/arquivamento/panels.py:19` |

O system check não sabe que o código depende desses painéis: o YAML é aceito e a tela cai em produção.

### CFG-02: transições chamadas pelo nome nas views e serviços

Cada ação de tela chama uma transição pelo nome: `empenhar` (`pre_payment/empenho/actions.py:48`),
`avancar_para_pagamento` (`liquidacoes/actions.py:84`), `enviar_para_autorizacao`
(`contas_a_pagar/actions.py:17`), `autorizar`/`recusar_autorizacao` (`autorizacao/actions.py:17,34`),
`lancar`/`desfazer_lancamento` (`lancamento/actions.py:36,54`), `registrar_comprovante`
(`comprovantes/actions.py:137`), `conferir`, `contabilizar`, `recusar_contabilizacao`,
`aprovar_conselho`, `recusar_conselho`, `arquivar` (`services/arquivamento.py:41`), `cancelar` e
`cancelar_por_vinculo` (`services/cancelamentos.py:27,228,269`), `converter_extraorcamentario`
(`domain_models/processos.py:451`).

Com o código renomeado, as ações em lote dão **KeyError e erro 500**
(`views/helpers/payment_builders.py:172-174` e `services/acoes_lote.py:12` fazem
`definicao.transicoes[transicao]` sem tratar a ausência). As ações unitárias dão
`TransicaoBloqueada "Transição 'x' não existe"`.

### CFG-03: overlay deixa órfãos os processos existentes (grave)

`aplicar_overlay` troca a versão para `1+processo_pagamento.1` (`definicao.py:409`) e o carregador
registra só a versão mesclada (`carregador.py:104-113`). A versão `1` deixa de existir. Todo processo
gravado com `workflow_versao="1"` passa a levantar `WorkflowNaoEncontrado`: o Hub dá erro 500 e **a lista
inteira de Contas a Pagar também cai**, pois basta um processo antigo nela. Ligar ou mudar a versão de um
overlay numa instalação com dados derruba as telas.

### CFG-04: o selo pós-pagamento ignora o YAML

O YAML declara `selado: true`, mas ninguém lê esse atributo fora do motor. O selo usa a tupla fixa
`ESTADOS_PROCESSO_PAGOS_E_POSTERIORES` (`domain_models/processos.py:54-59`):

- `commons/shared/processo_guards.py:13` (`is_processo_selado`, usado por verbas e suprimentos)
- `domain_models/processos.py:354` (bloqueio de campos sensíveis no `save`)
- `services/cancelamentos.py:24`, `views/support/cancelamento/panels.py:16`, `views/support/sync/pagamentos.py:70`

No `simplificado`, o processo `pago` (`selado: true`) **não** é tratado como selado: aceita vínculo de
verba e alteração de valores.

### CFG-05: `EstadoProcesso` usado como regra de negócio

São cerca de 25 usos fora dos testes. Os que mudam comportamento:

- Hub: botão "Avançar para pagamento" (`views/support/core.py:125`) e "cancelado" (`core.py:77`)
- Cadastro sem empenho nasce em `A_PAGAR_PENDENTE_AUTORIZACAO` fixo (`pre_payment/cadastro/actions.py:203`).
  No `simplificado`, a criação é recusada ("não é estado de entrada").
- Processo de impostos nasce em estado fixo (`apps/retencoes/services/impostos.py:214`) e aceita retenção
  tardia por lista fixa (`impostos.py:51-55`)
- Lançamento bancário separa as listas por estado fixo (`payment/lancamento/panels.py:35-36`); revisões e
  ações conferem o estado de origem por igualdade (`liquidacoes/actions.py:76`, `comprovantes/actions.py:88,105`,
  `lancamento/actions.py:80`, `arquivamento/actions.py:33`, `arquivamento/reviews.py:15`,
  `conferencia/actions.py:29`, `contabilizacao/actions.py:29`, `reunioes/actions.py:73,112`)
- Vínculo de diárias só em `ESTADOS_PROCESSO_PRE_AUTORIZACAO` (`verbas_indenizatorias/services/vinculos_diaria.py:60,101`)
- Filtro "Status" da home usa `EstadoProcesso.choices` (`apps/pagamentos/filters.py:37`): estados novos não
  aparecem no filtro.
- Gerador de dados fictícios (`apps/desenvolvedor/views_desenvolvedor.py:332-364`)

### CFG-06: papéis do YAML não abrem telas

As telas exigem permissões Django fixas (`@permission_required("pagamentos.pode_visualizar_processos_pagamento")`
em `views/support/core.py:91`, `pode_autorizar_pagamento` em `autorizacao/panels.py:15`…). Um papel
declarado só por grupo (o caminho natural para papéis novos, como `GESTOR(A) FINANCEIRO`, `TESOURARIA` e
`PRESIDENTE`) executa a transição no motor e recebe **403** na tela. Além disso, a interface e o motor
interpretam de forma diferente um papel sem grupos nem permissões. A interface trata esse papel como
"qualquer usuário" (`commons/ui/fluxo.py:65`). O motor exige `qualquer_usuario: true` (`engine.py:64-73`).

### CFG-07: painel novo não tem tela

`Painel.url` precisa apontar para uma rota que já existe, e cada rota filtra o próprio painel fixo
(CFG-01). No overlay, os painéis "Parecer Jurídico" e "Segunda Assinatura" aparecem no menu, mas levam ao
painel de autorização, que **não lista** os processos desses estados. Não há tela genérica de painel nem
botões gerados por `transicoes_disponiveis` (o método existe em `engine.py:78` e nenhuma tela o usa).

### CFG-08: `de: "*"` reabre estados finais

A validação só barra origem final quando ela é explícita (`definicao.py:489`), e `Transicao.parte_de`
aceita qualquer estado com `"*"` (`definicao.py:112-114`). No `condicional_correcao`, o processo **PAGO**
(final e selado) e o INDEFERIDO voltam para "Devolvido para correção".

### CFG-09: `quando` sem negação nem exclusividade

Só existem `campo_igual`, `campo_maior_que` e `campo_contem` (`commons/workflow/guardas/campos.py:26-44`), e
não há `não`/`senão`. Um desvio "valor > 50 mil vai ao controle interno, senão segue" não se exprime: o
processo de valor alto recebe os dois botões.

### CFG-10: não há paralelismo nem guarda sobre a trilha

O registro tem um único estado. A análise paralela vira auto-transição (funciona e grava o parecer), mas
nenhuma guarda consulta `TransicaoRegistro`: "concluir análise" passa sem nenhum parecer.

### CFG-11: telas leem só a versão vigente

`filtro_painel`, `contagens_por_rotulo` e `obter_processos_elegiveis` usam a definição vigente
(`commons/ui/fluxo.py:102-132`, `services/acoes_lote.py:12`). Na `versao2`, processos da v1 parados em
`contabilizado_conselho` (estado que a v2 removeu) continuam operáveis pelo motor, mas somem de todos os
painéis. Só o Hub os mostra.

### Menores

- O menu lateral só mostra as seções `pre_pagamento`, `pagamento` e `controle` (`commons/templates/partials/sidebar.html:37-44`).
  Um painel com outra `secao` não aparece.
- As mensagens das guardas citam estados do CRECI-SC (`apps/pagamentos/workflow_regras.py:53,70`: 'Para avançar para
  "Aguardando Liquidação"').
- Os atributos `marco`, `fila`, `tela`, `confirmacao` e `selado` não têm efeito na aplicação. `formulario`,
  `em_lote` e `exige_justificativa` só valem no motor: nenhuma tela monta campos ou botões a partir deles.
- O painel de Liquidações lista notas sem filtrar o estado do processo (`apps/pagamentos/views/pre_payment/liquidacoes/panels.py:8-15`).

