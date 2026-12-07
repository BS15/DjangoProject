# Configurabilidade do workflow do processo de pagamento

Teste de estresse da configurabilidade do processo de pagamento (`workflows/processo_pagamento.yaml`)
contra seis workflows propositalmente diferentes do fluxo CRECI-SC. Só processos; verbas e suprimentos
ficam com as definições do repositório. Interface testada de forma superficial, com o test client do
Django (sem crawler e sem Playwright).

- Definições: `tests/workflow_alternativo/definicoes/<cenario>/`
- Testes: `tests/workflow_alternativo/test_configurabilidade.py` (129 casos: 85 passam, 44 são
  quebras reproduzidas com `xfail(strict=True)` e o código `CFG-xx` desta página)
- Rodar: `python -m pytest tests/workflow_alternativo -q`

## Veredito

**O motor é configurável e a aplicação ainda não é.** Os seis cenários passam na validação do motor
(o system check `workflow.E001` não acusa nada), e tudo o que é motor puro funciona: papéis por grupo,
`quando`, guardas genéricas, justificativa, formulário tipado, trilha com dados, versões por objeto,
overlay. Mas as telas e serviços de `apps/pagamentos` ainda fixam **códigos de painel, de transição e
de estado** do CRECI-SC. Resultado:

- Trocar só os nomes, com a mesma topologia (cenário `renomeado`), derruba 8 telas de lista com erro 500
  e as ações de tela (autorizar, cancelar…).
- O único cenário que funciona de ponta a ponta é o overlay que **mantém** os códigos do CRECI-SC e
  acrescenta etapas. Mesmo assim, ligar o overlay deixa órfãos todos os processos já existentes, e as
  etapas novas não têm tela.

## Cenários

| Cenário | O que muda em relação ao CRECI-SC | Carga | Motor | Telas de lista | Telas do processo |
|---|---|---|---|---|---|
| `simplificado` | 5 estados, sem empenho e sem liquidação; papéis só por grupo; formulário tipado no pagamento; devolução para correção | ok | ok | 8 com erro 500 | ok |
| `renomeado` | mesma topologia, todos os códigos trocados (estados, transições, painéis) | ok | ok | 8 com erro 500 | ok, mas botões somem |
| `condicional_correcao` | triagem com desvios por `quando` (valor alto vai ao controle interno, extraorçamentário pula o empenho); correção a partir de `"*"` | ok | ok, com 2 falhas de modelagem | 7 com erro 500 | ok |
| `analise_paralela` | pareceres jurídico e contábil como auto-transições | ok | ok, mas não há como exigir os dois pareceres | 8 com erro 500 | ok |
| `versao2` | v1 e v2 coexistem; a v2 tira o conselho e põe auditoria externa | ok | ok (objeto v1 segue a v1) | 1 com erro 500 | ok |
| `dupla_alcada_overlay` | overlay: parecer jurídico antes da autorização e 2ª assinatura do presidente | ok | ok | ok* | ok* |

\* Só para processos criados depois do overlay; ver CFG-03.

## O que é configurável hoje (funcionou nos testes)

- **Estados, transições, papéis e painéis** no YAML, com validação estrutural forte: estado inicial,
  alcançabilidade, beco sem saída, papéis declarados, guardas e parâmetros conferidos contra a assinatura
  Python (`commons/workflow/definicao.py:453-540`, `registro.py:34-55`).
- **Papéis por grupo ou permissão** no motor (`engine.py:60-76`), inclusive papéis novos criados pelo overlay.
- **`quando`** filtrando as transições oferecidas (`campo_igual`, `campo_maior_que`, `campo_contem`).
- **Guardas genéricas** (`commons/workflow/guardas/`) e de domínio (`apps/pagamentos/workflow_regras.py`)
  reaproveitáveis em outro fluxo (`documento_orcamentario_valido` e `exige_documento_do_tipo` funcionaram no
  cenário condicional).
- **`exige_justificativa`** e **`formulario`** tipado (data, escolha, booleano…), com os dados gravados na
  trilha (`TransicaoRegistro.dados`).
- **Versões coexistentes**: o processo criado na v1 segue a v1 depois que a v2 vira a vigente
  (`api.py:19-21`).
- **Overlay da instalação** (`*.override.yaml`) adiciona estados, transições, painéis e papéis.
- **Telas do processo** (Hub e spokes de edição) aceitam qualquer estado: decidem o bloqueio por
  `Estado.bloqueio` (`apps/pagamentos/views/pre_payment/helpers.py:139-173`). Rótulo e cor vêm do YAML.
- **Menu lateral** gerado dos painéis do YAML (`commons/ui/fluxo.py:82-99`, `commons/templatetags/ui_fluxo.py`).

## Quebras encontradas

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

## Correções sugeridas, em ordem

1. **Overlay sem órfãos (CFG-03).** Registrar também a versão base, ou guardar no objeto só a versão
   base e aplicar o overlay vigente em cima dela. É barato e evita derrubar uma instalação real.
2. **Contrato do código com o YAML (CFG-01, CFG-02).** Hoje o código assume nomes que o validador
   desconhece. Uma declaração em código (por exemplo
   `registrar_contrato("processo_pagamento", paineis=[...], transicoes=[...])`), conferida pelo system
   check, transforma o 500 em erro de carga. Em paralelo, `payment_builders`/`acoes_lote` devem tratar
   transição ausente sem KeyError.
3. **Trocar agrupamentos fixos por atributos do YAML (CFG-04, CFG-05).** `selado` para o selo,
   `marco` (`empenhado`, `liquidado`, `pago`) para "pagos e posteriores", "pré-autorização" e retenção
   tardia, e um estado de entrada nomeado para o cadastro sem empenho e para impostos. O teste de
   sincronia `tests/integridade/test_workflow_processo.py` passa a conferir atributos, não listas.
4. **Ações do Hub a partir de `transicoes_disponiveis` (CFG-05, CFG-07).** Um componente que lista as
   transições do usuário, com justificativa e formulário vindos do YAML, e uma tela genérica de painel
   (`painel/<codigo>/`) para painéis sem tela própria.
5. **Telas autorizadas pelo papel (CFG-06).** Permissão da tela derivada do papel do painel ou da
   transição, com uma única função de papel compartilhada por interface e motor.
6. **Validação de curinga (CFG-08).** `"*"` não deve partir de estado final. É uma linha em `parte_de` ou
   na validação.
7. **Condições compostas (CFG-09)** (`nao:`, `qualquer:`) e **guarda sobre a trilha (CFG-10)**
   (`transicao_registrada: {transicao, desde: <estado>}`), para cobrir desvio exclusivo e paralelismo simples.
8. **Painéis por versão (CFG-11)** ou um comando de migração de objetos entre versões.

Os itens 1, 2 e 6 são pequenos e tiram os erros 500. Os itens 3 a 5 são o grosso do trabalho e são o
que torna possível outro órgão usar um fluxo diferente sem mexer em código.
