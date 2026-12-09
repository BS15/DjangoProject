# Guia do simulador dos setores

Guia do simulador: finalidade, funcionamento, execução (com e sem IA), custo, leitura do resultado,
inclusão de casos e regras e organização das branches. O catálogo de casos e
defeitos fica em [`acervo/README.md`](acervo/README.md).

> O simulador é ferramenta de desenvolvimento. Ele vive **só na branch `simulacao`** e nunca vai para o `main`
> (ver [seção 9](#9-branches-onde-cada-correção-vai)).

## Sumário

1. [Para que serve](#1-para-que-serve)
2. [Começo rápido](#2-começo-rápido)
3. [Como funciona](#3-como-funciona)
4. [Onde rodar e a chave da API](#4-onde-rodar-e-a-chave-da-api)
5. [O comando `simular`](#5-o-comando-simular)
6. [Custo e estratégia das rodadas](#6-custo-e-estratégia-das-rodadas)
7. [Ler o resultado](#7-ler-o-resultado)
8. [Acrescentar casos, defeitos, pessoas e regras](#8-acrescentar-casos-defeitos-pessoas-e-regras)
9. [Branches: onde cada correção vai](#9-branches-onde-cada-correção-vai)
10. [Testes do simulador](#10-testes-do-simulador)
11. [Problemas comuns](#11-problemas-comuns)
12. [Histórico e documentos de referência](#12-histórico-e-documentos-de-referência)

---

## 1. Para que serve

Funcionários simulados tramitam um "mês do setor" fictício (o **acervo**) pelo GeCap, cada um com o seu
usuário e o seu grupo, usando **as mesmas telas** que as pessoas usam. No fim, um **corretor** compara o que
aconteceu com o **gabarito** e escreve um relatório.

O que a simulação encontra:

- **Bugs do GeCap**: erro 500, ação recusada sem explicação, transição sem tela, processo que trava sem
  ninguém que possa agir, guarda que deveria barrar e não barra.
- **Defeitos plantados que passaram**: boleto de terceiro, NF duplicada, km inflado, despesa vedada no
  suprimento... O relatório diz se o sistema barrou, se um agente percebeu ou se passou.
- **Lacunas de regra**: situações em que nem o agente nem o servidor real saberiam o que fazer. Viram
  "perguntas de regra" para a gestão decidir.

Modos de execução:

| | Determinística (Fase 0) | Com agentes Claude (Fases 1 e 2) |
|---|---|---|
| Quem decide | Políticas fixas em Python: cada setor executa o caminho padrão, sem procurar problema | Claude, com a persona do papel e o manual do setor, pelas ferramentas do Balcão |
| Custo | Zero | Créditos da API (seção 6) |
| Tempo | ~50 s para os 33 casos | Minutos a dezenas de minutos |
| Mostra | Se o fluxo anda de ponta a ponta e o que o GeCap barra sozinho | Se uma pessoa com julgamento percebe os defeitos e onde a tela confunde |
| Quando usar | Sempre primeiro, depois de qualquer mudança | Só em marcos (seção 6) |

## 2. Começo rápido

```bash
pip install -r requirements.txt -r requirements-simulacao.txt
rm -f db.sqlite3 && python manage.py migrate      # banco vazio (seção 11)

python manage.py simular                          # todos os casos, sem IA, banco intacto
python manage.py simular C01 C09                  # só alguns
python manage.py simular C01 C09 --agente todos --limite-usd 2    # com agentes Claude (precisa da chave)
```

O caminho do relatório aparece na última linha (`simulacao/saidas/<data-hora>/relatorio.md`).

## 3. Como funciona

```
acervo/ (YAML + PDFs gerados)
   │  carga.py lê mundo, casos, defeitos, gabarito
   ▼
semente.py ── cria grupos, usuários, credores, contas, códigos de imposto
   ▼
mesa.py ── relógio: um dia útil por vez, a partir da primeira chegada
   │   ├─ entrega chegadas e eventos do dia na caixa postal do destinatário
   │   └─ cada pessoa, em ordem fixa, trabalha a sua caixa:
   │        política determinística (politicas*.py)  ou  agente Claude (agentes*.py + ia.py)
   │                         └──────────┬──────────┘
   │                                    ▼
   │              Balcão (balcao*.py): a caixa de entrada e as ações DAQUELE usuário,
   │              sempre pela view real (django.test.Client + force_login)
   ▼
corretor.py ── compara banco + trilha com o gabarito (desfecho executável em oraculo.py) e com os defeitos
   │           plantados; credita o defeito pelo achado estruturado (achados.py) ou pela barreira do sistema
   ▼
relatorio.py ── relatorio.md (abre com o placar, placar.py), resumo.json (com execucao.py), trace.jsonl, agentes.jsonl
```

### As peças

- **Acervo** (`acervo/`): o mundo inventado (órgão, 12 pessoas, credores, contratos, parâmetros), os casos
  (um YAML cada, com o que chega, quando, por qual canal e com quais documentos), o catálogo de defeitos e o
  gabarito. Os PDFs são gerados em memória a partir dos campos de cada documento (`documentos.py`). Detalhes e
  catálogo em [`acervo/README.md`](acervo/README.md).
- **Balcão** (`balcao.py`, `balcao_verbas.py`, `balcao_suprimento.py`, `balcao_retencoes.py`): o que uma pessoa
  vê e faz. A caixa de entrada vem do motor de workflow (transições disponíveis e o que bloqueia cada uma); cada
  ação é um POST na view real, e `navegacao.Sessao.submeter()` só envia formulário que a tela de fato oferece.
  Assim, regras que só existem na tela também valem, e "o agente fez algo que a tela não deixaria" não
  acontece.
- **Mesa de tramitação** (`mesa.py`): não há conversa entre agentes. O processo muda de estado e passa a
  aparecer na caixa do próximo setor. A mesa para quando tudo chega a estado final, quando passam 4 dias
  úteis sem mudança depois da última data agendada (**travamento**), no limite `--max-dias`, no teto de custo,
  numa falha da API ou com Ctrl+C. No fim, diagnostica cada item parado: que transições saem do estado, quem
  poderia fazê-las e o que bloqueia.
- **Relógio** (`relogio.py`): durante cada dia simulado o GeCap enxerga aquele dia como "hoje"
  (`timezone.now`), então a tramitação fica registrada na data simulada e as guardas de prazo usam essa data.
- **Políticas determinísticas** (`politicas.py`, `politicas_verbas.py`, `politicas_suprimento.py`,
  `politicas_retencoes.py`): cada grupo do GeCap tem a sua (`POLITICA_POR_GRUPO`). Executam o caminho padrão, sem
  julgamento. Uma pessoa pode ter `politica:` própria no `pessoas.yaml` (ex.: a presidente só é proponente;
  o supervisor é `conferente`).
- **Agentes Claude** (`ia.py`, `agentes.py`, `agentes_setores.py`, `agentes_retencoes.py`): para cada papel
  ligado com `--agente`, a política deixa de decidir e um agente conversa com o Claude pelo Tool Runner do SDK
  `anthropic`. As ferramentas do agente (`Kit*`) são as do Balcão do próprio usuário, mais ler a caixa postal,
  ler documento, `contatar` alguém de fora, `registrar_observacao`, `registrar_pergunta_de_regra` e
  `registrar_achado` (o problema concreto de um item, numa categoria fechada de `achados.py`, com evidência;
  é o que o corretor usa para creditar um defeito detectado). O prompt é
  a persona do papel (`acervo/personas/<papel>.md`) seguida do **manual do setor**
  (`acervo/manual_do_setor.md`), comum a todos.
- **Mundo externo** (`carga.responder_contato`): quando um agente usa `contatar`, responde o contato citado,
  conforme `respostas_do_mundo` do caso (ex.: o credor manda o boleto corrigido). Sem gatilho previsto, "não
  respondeu". É determinístico, sem IA.
- **Corretor** (`corretor.py`): lê o banco e a trilha e dá a cada caso uma situação (seção 7). Para cada defeito
  plantado, diz se o sistema barrou ou se passou (`passou_se` em `defeitos.yaml`).
- **Transação desfeita**: por padrão tudo roda dentro de uma transação desfeita no fim e com `MEDIA_ROOT`
  temporário. O banco não muda. A assinatura eletrônica (Autentique) é substituída por um registro local;
  nada sai para a rede além da API do Claude.
- **Configuração da instalação**: os settings que no `.env` ligam as regras do CRECI-SC (distância mínima do
  reembolso, COFECI fora de SC, prazo padrão de 7 dias, limites do suprimento...)
  vêm de `acervo/mundo/parametros.yaml`, chave `configuracao_instalacao`, aplicados com `override_settings`
  durante a rodada.

### Papéis com IA e modelo padrão

| Papel (`--agente`) | O que o agente faz pelas telas | Modelo padrão | Esforço padrão |
|---|---|---|---|
| `contas_a_pagar` | Lê o que chega, cadastra o processo, anexa documentos, registra a nota (retenções e fiscal), empenha, toca a esteira (avançar, enviar, lançar, comprovante, arquivar), atende recusas pedindo ao credor; nas verbas, consulta mapa e preço da gasolina, informa o cálculo do reembolso, revisa e agrupa; analisa a prestação da diária e do suprimento | Opus 5.5 | `medium` |
| `ordenador` | Autoriza ou recusa pagamentos com justificativa; autoriza as diárias em que é proponente; autoriza a guia do recolhimento | Opus 5.5 | `medium` |
| `contador` | Contabiliza ou recusa com justificativa | Opus 5.5 | `medium` |
| `analista_prestacao` | Só a análise da prestação, com o resto do contas a pagar determinístico | Opus 5.5 | `medium` |
| `conselheiro` | Pauta e aprova em reunião, ou recusa com justificativa | Sonnet 5.5 | `medium` |
| `fiscal` | Atesta (ou não) as notas do seu contrato | Sonnet 5.5 | `medium` |
| `beneficiario` | Pede a diária (e o reembolso), anexa o que o sistema exigir, presta contas, pede documentos a terceiros | Sonnet 5.5 | `medium` |
| `operador_retencoes` | Agrupa as retenções no mês seguinte, anexa a guia antes da autorização, confirma o recolhimento e gera o lote da EFD-Reinf | Sonnet 5.5 | `medium` |
| `proponente` | Autoriza as diárias em que foi indicado | Haiku 5.5 | `low` |

`--agente todos` liga os oito primeiros, exceto `analista_prestacao` (o contas a pagar já analisa a
prestação). O **conferente** (supervisor; a conferência é dele por distribuição de tarefas do setor) e o **suprido** seguem sempre determinísticos.

## 4. Onde rodar e a chave da API

A rodada determinística roda em qualquer lugar com as dependências. A rodada com IA precisa de uma chave da
**API do Claude** (conta do Claude Console, separada da assinatura do claude.ai) com crédito.

O código procura a chave nesta ordem (`ia.chave_api()`):

1. `ANTHROPIC_API_KEY`;
2. `SIMULACAO_ANTHROPIC_API_KEY` (nome alternativo para ambientes que reservam o primeiro);
3. nenhuma: o SDK usa o login de `ant auth login`.

| Onde | Como |
|---|---|
| **GitHub Codespace** | O devcontainer já instala `requirements-simulacao.txt`. Cadastre o segredo do Codespaces `ANTHROPIC_API_KEY` (ou `SIMULACAO_ANTHROPIC_API_KEY`), ou no terminal: `export ANTHROPIC_API_KEY=sk-ant-...` |
| **Sessão do Claude Code na nuvem** | O ambiente remove as variáveis `ANTHROPIC_*`. A chave fica no ambiente "Default" com o nome `SIMULACAO_ANTHROPIC_API_KEY`, que o simulador lê sozinho. Só sessões criadas depois de salvar a variável a enxergam |
| **Máquina local** | `export ANTHROPIC_API_KEY=...` ou `ant auth login` |

Nunca grave a chave em arquivo do repositório.

## 5. O comando `simular`

```
python manage.py simular [CASO ...] [opções]
```

### Escolher os casos

| Opção | Efeito |
|---|---|
| `C01 C09 ...` | Só esses casos. Vazio = todos os do acervo |
| `--fluxo processo\|verbas\|suprimento` | Só casos desse fluxo (`diaria`/`diarias` = `verbas`). Repetível. Combina com os ids |
| `--repetir-de PASTA` | Casos que **não terminaram CONFERE** na rodada dessa pasta (ou do `resumo.json` dado), mais os ids informados. Se todos conferiram, o comando avisa e não roda |
| `--acervo PASTA` | Outro acervo (padrão `simulacao/acervo`) |

O fluxo vem do `tipo_pagamento` do caso: `VERBAS INDENIZATÓRIAS` = verbas, `SUPRIMENTO DE FUNDOS` = suprimento,
o resto = processo.

### Agentes Claude

| Opção | Efeito |
|---|---|
| `--agente PAPEL[=MODELO]` | Liga o agente desse papel. Repetível. Sem modelo, usa o padrão do papel. `MODELO` aceita `opus`, `sonnet`, `haiku`, `claude` (= Opus) ou o id completo; `deterministico` desliga o papel |
| `--agente todos` | Liga os oito papéis com os modelos padrão |
| `--agente todos=opus` | Todos no Opus (como nas primeiras rodadas) |
| `--esforco PAPEL=NIVEL` | Esforço (`low`, `medium`, `high`, `xhigh`, `max`) de um papel, ou `todos=NIVEL`. Repetível |
| `--agente auto` | Liga só os papéis que, no setor real, deveriam perceber os defeitos plantados nos casos da rodada (`quem_detecta` de `defeitos.yaml`); os demais seguem as políticas determinísticas, sem custo. Combina com outros `--agente` |
| `--limite-usd N` | Teto de gasto da rodada. Padrão US$ 5 |
| `--ao-esgotar deterministico\|parar` | Ao atingir o teto: `deterministico` (padrão) = os papéis voltam às políticas sem IA e a rodada vai até o fim (as etapas finais ficam cobertas; o relatório diz a data); `parar` = para e escreve o relatório parcial |
| `--chamar-sem-novidade` | Chama o agente todo dia em que há item na fila, mesmo que nada tenha mudado desde a última conversa (padrão: pula esses expedientes, que só repetiam a mesma análise) |

Precedência do modelo: argumento com modelo > `SIMULACAO_MODELO_<PAPEL>` > padrão do papel. As opções se combinam
em qualquer ordem: `--agente todos --agente fiscal=haiku` liga todos e põe o fiscal no Haiku.

Exemplos:

```bash
python manage.py simular C07 --agente ordenador                 # só o ordenador decide com IA
python manage.py simular C07 --agente ordenador=sonnet
python manage.py simular --fluxo verbas --agente todos --agente contas_a_pagar=sonnet --limite-usd 3
python manage.py simular C18 C29 --agente todos --esforco contas_a_pagar=low
python manage.py simular --repetir-de simulacao/saidas/20261208-101500 --agente todos
```

### Banco, duração e saída

| Opção | Efeito |
|---|---|
| `--max-dias N` | Limite de dias úteis simulados (padrão 60; o ciclo das retenções vai até o mês seguinte) |
| `--saida PASTA` | Onde gravar (padrão `simulacao/saidas/<data-hora>/`, ignorada pelo git) |
| `--manter-banco` | Grava no banco configurado, para navegar no resultado depois. **Use um banco descartável.** Recusa se o banco já tem uma simulação gravada |
| `--zerar-banco` | Apaga **todos** os dados do banco antes (`flush`). Só com `DEBUG=True` |
| `--aceitar-dados-existentes` | Roda mesmo com processos ou diárias no banco (os agentes os veriam nas filas; o relatório fica poluído) |
| `-v 0\|1\|2\|3` | Quanto mostrar no terminal (seção 7.1). Padrão 1 |

Com `--manter-banco`, entre no GeCap como qualquer pessoa do acervo: usuário = chave em
`acervo/mundo/pessoas.yaml` (ex.: `elisa_souza`, `diego_farias`), senha `simulacao`.

### Variáveis de ambiente

| Variável | Equivale a |
|---|---|
| `ANTHROPIC_API_KEY` / `SIMULACAO_ANTHROPIC_API_KEY` | Chave da API (seção 4) |
| `SIMULACAO_MODELO_<PAPEL>` (ex.: `SIMULACAO_MODELO_ORDENADOR=sonnet`) | Liga o papel com esse modelo, mesmo sem `--agente` |
| `SIMULACAO_ESFORCO_<PAPEL>` | `--esforco papel=nivel` |
| `SIMULACAO_LIMITE_USD` | `--limite-usd` |

## 6. Custo e estratégia das rodadas

**Custo observado.** Nas rodadas com IA já executadas, o custo ficou entre **US$ 0,25 e US$ 0,65 por caso**
(média perto de US$ 0,45). Contas a pagar responde por cerca de metade do gasto. Caso que trava custa todo dia
em que o agente é chamado de novo, então os mais caros são os que param no meio.

| Rodada | Casos | Modelos | Custo |
|---|---|---|---|
| 3 (C02–C16) | 6 | todos Opus | US$ 1,59 |
| 4 (C03–C14) | 8 | todos Opus | US$ 3,45 |
| 5b (C17–C28) | 12 | todos Opus | US$ 5,00 (parou no teto, dia 25) |
| 5c (finais) | 10 | por papel | US$ 3,01 |
| 6 retenções | 5 | por papel | US$ 3,16 |
| 6b guia antes da autorização | 5 | por papel | US$ 2,54 (teto 2,50) |

Os números do relatório são estimativas pela tabela `PRECOS` de `ia.py`; confira os preços vigentes antes de
tirar conclusões de custo. O gasto real está no Console.

**Reduções de custo já embutidas:**

- Modelo por papel: Opus só para quem decide.
- Cache: ferramentas e persona (fixas por papel) têm ponto de cache explícito, lido de uma conversa para a
  outra; a conversa que cresce usa o cache automático. O relatório mostra tokens lidos e escritos no cache.
- Expediente sem novidade é pulado: o agente só é chamado quando tem item na fila **e** algo mudou desde a
  última conversa dele (estado, documentos e tramitação dos itens, caixa postal, respostas, arquivos).
- Item que o agente deixa sem decisão em 2 expedientes, ou que trata 4 vezes na mesma etapa, sai da fila dele
  na rodada (vira achado `agente_sem_decisao`).
- Cada conversa tem no máximo 25 iterações e 8.000 tokens de saída por resposta.
- Memória entre expedientes: o pedido do dia traz o resumo que o próprio agente escreveu no fim do último
  expediente, e documento já lido que não mudou volta só com o início (`completo=true` devolve o texto inteiro).
  Antes, 25% a 45% das leituras repetiam o que o mesmo agente já tinha lido.

**Estratégia das rodadas:**

1. **Determinística primeiro, sempre.** Depois de qualquer mudança, rode todos os casos sem IA (custo zero).
   Só passe para a IA quando a determinística estiver sem regressão.
2. **IA só em marcos** (fim de uma fase do workflow, fluxo novo, lote de casos novos), não a cada correção.
3. **Teto de US$ 5 por rodada** (o padrão). Para rodadas parciais, um teto menor (`--limite-usd 2` ou 3). Com
   o teto atingido, a rodada segue sem IA até o fim (`--ao-esgotar deterministico`).
4. **IA só onde o defeito deveria ser visto:** `--agente auto` em vez de `todos` quando o objetivo é medir
   detecção. Ex.: o C04 (sem contrato) liga fiscal, contas a pagar e ordenador.
5. **Contas a pagar no Sonnet para cobertura de fluxo** (`--agente contas_a_pagar=sonnet`): mesma detecção do
   Opus a 42% do custo, exceto NF em duplicidade (D04), que só o Opus pegou (METAAVALIACAO.md, seção 10). Opus
   quando a rodada testa duplicidade ou fraude documental.
6. **Só os casos afetados**: ids, `--fluxo` ou `--repetir-de` da rodada anterior.
7. **Achado da IA vira teste determinístico.** Um bug que o agente encontrou ganha teste em `tests/` (GeCap) ou
   ajuste na política/caso (simulador), para não precisar da IA de novo para pegá-lo.

## 7. Ler o resultado

### 7.1 Durante a rodada

O progresso aparece no terminal e em `<saida>/progresso.log` (o caminho sai na primeira linha; siga com
`tail -f` noutro terminal). Cada linha começa pelo tempo decorrido: dia simulado, chegadas, ações que mudam
estado ou falham, cada conversa de agente (papel, pessoa, modelo), cada ferramenta chamada e o custo acumulado
diante do limite. Se a API demora, a cada 20 s aparece um aviso de que o agente ainda está pensando.

| `-v` | Mostra |
|---|---|
| `0` | Só início, fim e caminho do relatório |
| `1` (padrão) | O descrito acima |
| `2` | Também as ações determinísticas, o pedido do dia, tokens de cada resposta e respostas maiores das ferramentas |
| `3` | Também o texto que o agente escreve |

**Ctrl+C** para a mesa e grava o relatório parcial (a parada aparece nele). Um segundo Ctrl+C sai sem
relatório. O mesmo vale para falha da API (ex.: conta sem crédito) e para o teto de custo com `--ao-esgotar parar`.

No fim, o terminal lista cada caso com a situação e o estado final, o motivo da parada e o custo.

### 7.2 Os arquivos de `simulacao/saidas/<data-hora>/`

| Arquivo | Para quê |
|---|---|
| `relatorio.md` | Para ler (estrutura abaixo) |
| `resumo.json` | Para comparar rodadas: `execucao` (commit, hashes do acervo, das personas e do gabarito, comando, modelos), `placar` (seção 0 do relatório), `situacoes`, `correcoes` (por caso), `achados`, `achados_por_tipo`, `diagnosticos`, `recolhimentos`, `reinf`, `motivo_parada` e, com IA, `agentes` (modelos, esforços, conversas, expedientes pulados, US$, uso por papel) |
| `trace.jsonl` | Uma linha por ação: `dia`, `agente`, `papel`, `acao`, `ref`, `caso`, `ok`, `estado_antes`, `estado_depois`, `resposta` da tela, `mensagens`, `erro_servidor` (traceback), `sem_tela`, `observacao` |
| `agentes.jsonl` | Só com IA. Uma linha por conversa: `dia`, `papel`, `agente`, `modelo`, `pedido`, `chamadas` (ferramenta, entrada e saída), `resposta`, `parada`, `uso` (tokens e US$) |
| `cena.json` | Para o visualizador (`visualizador/`): elenco, casos e cada entrega da mesa (chegadas e eventos do mundo, com dia, canal e quem recebeu) |
| `progresso.log` | O mesmo progresso do terminal |

### 7.3 O `relatorio.md`, seção por seção

0. **Placar.** Primeira coisa a ler e a comparar entre rodadas: situação dos casos; defeitos plantados
   alcançados e **detectados** (achado da categoria certa registrado por um agente, ou barreira do próprio
   sistema); casos limpos que conferem e **alarmes** neles (achados de defeito e recusas em caso sem defeito:
   falso alarme ou regra ainda não escrita); com IA, custo por caso que confere e por defeito detectado, papel
   mais caro e leituras repetidas; e uma tabela por agente (achados certos, em caso limpo, outros, neutros).
1. **Resultado por caso.** A situação de cada caso:

   | Situação | Significa | O que fazer |
   |---|---|---|
   | ✅ confere | Terminou como o gabarito espera | Nada |
   | ⚠️ pago com defeito | Chegou ao fim, mas um defeito plantado passou | Esperado na determinística (nenhuma política procura problema). Com IA, ver se o defeito é `sim` (o GeCap deveria barrar) ou `julgamento` |
   | ⛔ travado | Parou num estado não final | Ver a seção 4 do relatório: bug, falta de tela ou agente indeciso |
   | ❌ diverge | Terminou diferente do gabarito (valor, estado, retenção) | Bug do GeCap, gabarito errado ou regra ainda não decidida |
   | ➖ não coberto | O fluxo do caso não é simulado | — |

2. **Defeitos plantados: o sistema barrou?** Para cada defeito, a expectativa (`sim` = o GeCap deveria barrar;
   `desejavel` = aviso útil; `julgamento` = cabe a uma pessoa; `a_decidir` = regra em aberto; `nao_exigido` = a
   gestão decidiu que não é defeito), a classe e o resultado. Um `sim` que passou indica guarda ausente no GeCap.
   Classes: `reconhecido` (achado da categoria certa), `barrado_pelo_sistema`, `tratado_sem_achado` e
   `sem_efeito` (desfecho certo, sem motivo registrado), `parado_sem_achado` (parou sem dizer por quê: **não
   conta como detecção**), `passou`, `nao_exigido`, `nao_alcancado`.
   **2b. Recolhimentos e EFD-Reinf** (quando há retenções): cada recolhimento com guia, comprovante, data e
   prazo, e cada lote da Reinf.
3. **Achados**, agrupados por tipo. Tipos principais: *Erro de servidor (500)*, *Ação fora do alcance da
   interface*, *Ação recusada sem mensagem*, *Transição disponível sem tela mapeada*, *Pergunta de regra para a
   gestão* (o agente seguiu um padrão e continuou: decisão pendente da gestão), *Observação de agente Claude*
   (usabilidade, regra duvidosa), *Agente deixou item sem decisão*, *Contato com o mundo externo*.
4. **Onde parou (diagnóstico).** Para cada item não terminado: as transições que saem do estado, o papel, quem
   no cenário poderia agir, o que bloqueia e as últimas tentativas que falharam.
5. **Linha do tempo por caso**: cada ação com ✔/✘, quem fez, a transição e a resposta da tela.
6. **Agentes Claude** (só com IA): modelo, esforço, chamadas, tokens (entrada, saída, cache lido e escrito) e
   US$ por papel; depois cada conversa (pedido, ferramentas, resposta final, motivo da parada).
7. **Como conferir no GeCap.**

### 7.4 Do relatório à correção

Cada achado é classificado pela origem:

- **O GeCap** (o problema ocorreria no uso real): correção no `main` (seção 9).
- **O simulador** (política, Balcão, persona, corretor, caso ou gabarito errado): correção na `simulacao`.
- **Regra não decidida**: pergunta para a gestão. A decisão vai para o manual do setor (regra de comportamento),
  para `configuracao_instalacao` (regra do CRECI-SC que o GeCap já parametriza) ou vira lacuna de
  parametrização (o GeCap não tem como saber).

Cada rodada arquivada recebe um `avaliacao.md` escrito à mão (como foi feita, custo, resultado, achados
separados em GeCap / simulador / regra, PRs). Ele e os arquivos da rodada ficam na pasta do projeto,
`simulacao/rodadas/<data>_<nome>/`, fora do repositório.

Para comparar duas rodadas:

```bash
python - <<'EOF'
import json, sys
a, b = (json.load(open(f"{p}/resumo.json")) for p in ("simulacao/saidas/ANTES", "simulacao/saidas/DEPOIS"))
sa = {c["caso"]: c["situacao"] for c in a["correcoes"]}
for c in b["correcoes"]:
    if sa.get(c["caso"]) != c["situacao"]:
        print(c["caso"], sa.get(c["caso"]), "→", c["situacao"])
EOF
```

## 8. Acrescentar casos, defeitos, pessoas e regras

**Regra de ouro:** regra específica do CRECI-SC fica no acervo ou na configuração, **nunca no código** do
simulador nem do GeCap.

### 8.1 Um caso novo

1. Copie um caso parecido em `acervo/casos/` (`Cnn_descricao.yaml`) e ajuste: `id`, `titulo`,
   `tipo_pagamento` (nome exato do catálogo do GeCap), `credor` e `contrato` (chaves do `mundo/`), a
   `chegada` (data, canal, de, **para** = quem recebe), os `documentos` (modelo + campos; viram PDF) e, quando
   couber, `respostas_do_mundo`, `eventos` (acontecimentos depois da chegada, ex.:
   `nota_cancelada_pelo_emitente`), `registro_do_fiscal`, `pedido`/`depois_da_viagem`/`reembolso_combustivel`
   (diárias), `concessao`/`despesas_do_suprido` (suprimento). O formato completo está em
   [`acervo/README.md`](acervo/README.md).
2. O caso **não diz** qual é o problema: um caso com defeito parece normal.
3. Escreva o desfecho em `acervo/gabarito/gabarito.yaml`: `defeitos`, `desfecho`, `decisoes`, `valores`,
   `achado_se` e, com retenções, `retencoes_esperadas` e `reinf_esperada`. Onde a regra não é clara, use
   `a_decidir`: a simulação mostra o comportamento atual do sistema e a gestão define a regra.
   Desfecho que não é um estado simples (`arquivado`, `paga`...) precisa de `aceito`: alternativas de
   condições sobre fatos do banco (formato em `oraculo.py`; fatos em `corretor.fatos_do_processo` e vizinhas).
   Alternativa que termina com o item parado (`encerrado: false`) exige `achado: <categoria>` ou
   `barrado: true`. Cada defeito novo em `defeitos.yaml` leva `categorias` (de `achados.py`) que o reconhecem.
   `tests/simulacao/test_oraculo_placar.py` confere essas regras.
4. Rode só ele, sem IA: `python manage.py simular Cnn`. Ajuste caso e gabarito até o resultado ser coerente.
5. Para ver os PDFs: `python simulacao/acervo/ferramentas/gerar_documentos.py` (escreve em
   `acervo/documentos/`, ignorada pelo git).
6. Atualize a tabela de casos em `acervo/README.md`.

`respostas_do_mundo` funciona por palavras: o contato responde quando o `quem` do `contatar` cita o nome do
contato e o pedido cita o objeto do gatilho (ex.: `se_pedirem_boleto_corrigido` responde a um pedido de
"boleto"). Se o pedido cita a nota ou o contrato de um caso, só esse caso responde.

### 8.2 Um defeito novo

Acrescente `Dnn` em `acervo/defeitos.yaml` com `descricao`, `quem_detecta`, `etapa`,
`bloqueio_no_sistema` (`sim`, `desejavel`, `julgamento`, `a_decidir`) e, para verbas, suprimento e
retenções, `passou_se` (o que no banco mostra que passou). Se `passou_se` for um critério novo, ele precisa
ser implementado no `corretor.py`. Os agentes nunca leem esse arquivo.

### 8.3 Uma pessoa nova

Em `acervo/mundo/pessoas.yaml`: `nome`, `cpf` (fictício), `cargo`, `grupos` (grupos do GeCap; definem a
política) e, se precisar, `politica` (uma de `POLITICAS` em `politicas.py`), `credor_pf` e `conta` (quem
recebe diária). Toda pessoa faz as rotinas de qualquer servidor (pedir a própria diária, prestar contas,
lançar despesas do suprimento); quem não tem grupo nem política só faz isso.

### 8.4 Uma regra decidida pela gestão

| A regra é... | Onde vai |
|---|---|
| Comportamento do setor que todos os agentes devem seguir (ex.: "ISS só o destacado", "certidão não é requisito") | `acervo/manual_do_setor.md`, na seção do assunto. É anexado ao prompt de **todos** os agentes |
| Algo que só um papel faz | `acervo/personas/<papel>.md` |
| Uma regra que o GeCap já parametriza por setting | `acervo/mundo/parametros.yaml` → `configuracao_instalacao` (e no `.env` da instalação real) |
| Valores do mundo (alíquotas ilustrativas, gasolina, distâncias, prazos de guia) | `acervo/mundo/parametros.yaml` |
| Algo que o GeCap deveria saber e não sabe | Lacuna de parametrização: PR no `main` (seção 9) |

O manual começa com "Como agir quando a regra não estiver aqui": seguir a prática comum, registrar a
pergunta (`registrar_pergunta_de_regra`) e continuar; recusar só por falha concreta. Essa seção deve ser
mantida: impede que os agentes travem por falta de regra.

### 8.5 Persona e papel com IA

As personas ficam em `acervo/personas/<papel>.md` e aceitam `{nome}`, `{cargo}` e `{orgao}`. Mudar uma
persona não precisa de código. Um **papel novo** com IA precisa de código: um `Kit` com as ferramentas em
`agentes*.py`, a entrada em `PAPEIS_IA` (e em `TODOS`, `MODELOS_POR_PAPEL`) em `ia.py`, a ligação na política
do grupo e testes em `tests/simulacao/`.

## 9. Branches: onde cada correção vai

- **`main`** = só o GeCap. O simulador **não** vai para o `main`.
- **`simulacao`** = `main` + o simulador (`simulacao/`, `tests/simulacao/`, `requirements-simulacao.txt`). O CI
  roda nos pushes e PRs das duas branches.

| O achado é... | Exemplos | PR |
|---|---|---|
| Bug ou lacuna do GeCap | `apps/`, `commons/`, `workflows/`, templates, settings, migrações | Branch criada a partir do `main`, **PR pequeno para o `main`**, com teste de regressão em `tests/` que **não importa `simulacao`**. Merge feito pelo responsável pelo repositório |
| Bug ou ajuste do simulador | agentes, políticas, Balcão, corretor, personas, manual, casos, gabarito | Branch criada a partir da `simulacao`, **PR para a `simulacao`** |

Regras:

- **Nada de PR misto.** Uma rodada que acha as duas coisas gera dois PRs.
- **Depois que um PR entra no `main`, faça merge do `main` *para dentro* da `simulacao`** (`git merge
  origin/main` numa branch da simulação, PR para a `simulacao`). **Nunca o contrário**: merge da `simulacao` no
  `main` levaria o simulador junto.
- Não empilhe PRs: cada um parte da ponta atual da sua branch-alvo.
- As saídas das rodadas (`simulacao/saidas/`) não entram no git. As que valem guardar vão para a pasta do
  projeto, `simulacao/rodadas/`.

## 10. Testes do simulador

```bash
pytest tests/simulacao          # ~37 testes, ~1,5 min
```

Os testes não chamam a API: a conversa com o Claude é simulada com um transporte falso. Rodam no CI da branch
`simulacao` junto com o resto da suíte. Uma mudança no simulador deve vir com teste aqui; um bug do GeCap
achado pela simulação ganha teste em `tests/` fora de `tests/simulacao`.

## 11. Problemas comuns

| Sintoma | Causa e solução |
|---|---|
| `O banco já tem N processo(s) e M diária(s)` | O banco tem dados (ex.: do gerador de dados fictícios). Recrie: `rm db.sqlite3 && python manage.py migrate`, ou `--zerar-banco` (com `DEBUG=True`), ou `--aceitar-dados-existentes` |
| `O banco já tem uma simulação gravada` | Uma rodada anterior usou `--manter-banco`. Mesma solução acima |
| `--zerar-banco só é aceito com DEBUG=True` | Exporte `DEBUG=True` (só em desenvolvimento) |
| `Papel sem agente Claude: xyz` | Nome de papel errado em `--agente`/`--esforco`; a mensagem lista os válidos |
| `Instale o SDK` | `pip install -r requirements-simulacao.txt` |
| Parada "agentes Claude: a API falhou (HTTP ...)" | A mensagem da API vem junto. 401: chave ausente ou errada (seção 4). Saldo insuficiente: recarregue a conta do Console. O relatório parcial é gravado |
| Parada "gasto ... atingiu o limite" | Teto atingido. Use `--repetir-de` com teto novo, ou menos casos |
| Na nuvem, a chave não aparece | O ambiente remove `ANTHROPIC_*`: use `SIMULACAO_ANTHROPIC_API_KEY`, numa sessão criada depois de salvar a variável |
| Muitos "Bad Request" no terminal | Respostas 400 das views a ações recusadas (ex.: guarda de diária). É esperado; o que importa está no relatório |
| Caso travado na determinística que antes conferia | Regressão: compare `resumo.json` com a rodada anterior e veja a seção 4 |

## 12. Histórico e documentos de referência

Fases do plano: **0** simulador determinístico ✔ · **1** primeiros agentes Claude ✔ · **2** todos os
papéis e casos com desvios ✔ · **3** modo tela (Playwright) para usuários leigos, não iniciada · **4** rodada
noturna e agente adversário, não iniciada.

Na pasta do projeto (fora do repositório):

| Documento | Conteúdo |
|---|---|
| `relatorios/plano_agentes_setores.md` | Plano completo: Balcão, mesa, papéis, detecção, fases, riscos |
| `relatorios/frameworks_agentes_teste.md` | Por que o SDK `anthropic` (Tool Runner) dentro do Django, e não LangGraph, CrewAI etc. |
| `relatorios/lacunas_parametrizacao_gecap.md` | O que os agentes não acharam no GeCap e virou proposta de configuração |
| `simulacao/rodadas/` | Relatório, resumo, trace e avaliação de cada rodada guardada |
| `simulacao/acervo/` | Espelho do acervo (o canônico é o do repositório) |
