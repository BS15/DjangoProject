# Simulação dos setores

Funcionários simulados tramitam um "mês do setor" fictício (`simulacao/acervo/`) pelo GeCap, cada um com o seu usuário e o seu grupo, usando as **mesmas telas** que as pessoas usam. No fim, um corretor compara o resultado com o gabarito e escreve um relatório.

Plano completo e fases: `relatorios/plano_agentes_setores.md` (pasta do projeto, fora do repositório).

## Rodar

```bash
python manage.py simular                 # todos os casos
python manage.py simular C01 C02 C08     # só alguns
python manage.py simular --fluxo verbas  # só um fluxo: processo, verbas (diárias) ou suprimento
python manage.py simular --repetir-de simulacao/saidas/20261208-101500   # só os que não deram CONFERE
python manage.py simular --manter-banco  # grava no banco para navegar no resultado (banco descartável!)
python manage.py simular --zerar-banco --manter-banco   # flush antes (só com DEBUG=True)
```

Por padrão tudo roda numa transação desfeita no fim: **o banco não muda**. Leva cerca de 1 segundo por caso.

O banco precisa começar **sem processos nem diárias** (os agentes veriam esses itens nas filas, com arquivos que
não existem). Se ele tiver dados do gerador de dados fictícios, recrie: `rm db.sqlite3 && python manage.py migrate`
(ou use `--zerar-banco`; `--aceitar-dados-existentes` roda assim mesmo).

Durante cada dia simulado o sistema enxerga aquele dia como "hoje" (`simulacao/relogio.py`): a tramitação fica
registrada na data simulada e as guardas de prazo (vencimento) usam essa data.

### Com agentes Claude

```bash
pip install -r requirements-simulacao.txt
export ANTHROPIC_API_KEY=...        # ou `ant auth login` (conta do Claude Console, separada do claude.ai)
# Onde ANTHROPIC_API_KEY é reservada (sessões do Claude Code na nuvem), use SIMULACAO_ANTHROPIC_API_KEY.
python manage.py simular C01 C09 --agente todos --limite-usd 3
python manage.py simular C07 --agente ordenador=sonnet
```

Papéis que podem decidir com IA (`--agente <papel>[=modelo]`, repetível, ou `SIMULACAO_MODELO_<PAPEL>`):

| Papel | O que o agente faz pelas telas |
|---|---|
| `contas_a_pagar` | Lê os expedientes e arquivos que chegam, cadastra o processo, anexa documentos, registra a nota fiscal (retenções e fiscal), empenha, toca a esteira (avançar, enviar, lançar, comprovante, conferir, arquivar), atende recusas pedindo ao credor; nas verbas, consulta mapa e preço da gasolina, informa o cálculo do reembolso, revisa e agrupa; analisa a prestação de contas da diária |
| `fiscal` | Atesta (ou não) as notas do seu contrato |
| `ordenador` | Autoriza ou recusa pagamentos com justificativa; autoriza as diárias em que é proponente |
| `contador` | Contabiliza ou recusa com justificativa |
| `conselheiro` | Aprova em reunião ou recusa com justificativa |
| `proponente` | Autoriza as diárias em que foi indicado |
| `operador_retencoes` | No mês seguinte à competência agrupa as retenções no painel de impostos, anexa a guia (valor e vencimento) antes da autorização, confirma o recolhimento quando a baixa do contas a pagar traz o comprovante e gera o lote da EFD-Reinf |
| `beneficiario` | Pede a diária (e o reembolso), anexa o que o sistema exigir, presta contas, pede documentos a terceiros |
| `analista_prestacao` | Só a análise da prestação, com o resto do contas a pagar determinístico |

`--agente todos` liga os oito primeiros (cobre processo e diária de ponta a ponta). O suprimento de fundos
segue determinístico.

**Modelo e esforço por papel.** Sem modelo, cada papel usa o seu padrão (`MODELOS_POR_PAPEL` em `ia.py`):

| Papel | Modelo padrão | Esforço padrão |
|---|---|---|
| `contas_a_pagar`, `ordenador`, `contador`, `analista_prestacao` | `claude-opus-5-5` (decidem) | `medium` |
| `conselheiro`, `fiscal`, `beneficiario`, `operador_retencoes` | `claude-sonnet-5-5` | `medium` |
| `proponente` | `claude-haiku-5-5` | `low` |

`--agente todos=opus` põe todos no Opus (como era antes); `--agente fiscal=haiku` troca um papel
(aceita `opus`, `sonnet`, `haiku` ou o id completo; `deterministico` desliga). Precedência: argumento com modelo >
`SIMULACAO_MODELO_<PAPEL>` > padrão do papel. Esforço: `--esforco contas_a_pagar=low`, `--esforco todos=high` ou
`SIMULACAO_ESFORCO_<PAPEL>` (`low`, `medium`, `high`, `xhigh`, `max`).

Isso **gasta créditos da API**. A rodada para sozinha no teto `--limite-usd` (padrão US$ 5, ou
`SIMULACAO_LIMITE_USD`). Para gastar menos:

- O agente só é chamado no dia em que tem item na fila **e** algo mudou desde o início da última conversa dele
  (estado, documentos e tramitação dos itens, caixa postal, respostas, arquivos em mãos). Quem olhou a fila e
  não mexeu em nada não é chamado de novo para ver a mesma coisa. `--chamar-sem-novidade` volta ao comportamento
  antigo. Cada item ainda sai da fila do agente depois de 2 expedientes sem decisão ou 4 na mesma etapa.
- As ferramentas e a persona (fixas por papel) têm um ponto de cache explícito, lido de uma conversa para a
  outra; a conversa que cresce usa o cache automático. O relatório mostra tokens lidos e escritos no cache.
- Depois de uma mudança, rode só os casos afetados (ids, `--fluxo` ou `--repetir-de`).

As personas (o prompt de cada papel) ficam em `acervo/personas/`, junto das outras regras do órgão.

### Acompanhar a rodada

Enquanto roda, o comando escreve o progresso no terminal e em `simulacao/saidas/<data-hora>/progresso.log`
(o caminho aparece na primeira linha; dá para seguir com `tail -f` noutro terminal). Cada linha começa pelo
tempo decorrido: dia simulado, chegadas, ações dos setores que mudam estado ou falham, cada conversa de agente
Claude (papel, pessoa, modelo), cada ferramenta que ele chama e o custo acumulado diante do limite. Se a API
demora, a cada 20 s aparece um aviso de que o agente ainda está pensando, para saber que não travou.

| Opção | O que mostra |
|---|---|
| `-v 0` | Só início, fim e caminho do relatório |
| `-v 1` (padrão) | O descrito acima |
| `-v 2` | Também todas as ações determinísticas, o pedido do dia, tokens de cada resposta da API e respostas maiores das ferramentas |
| `-v 3` | Também o texto que o agente escreve |

Se a rodada para no limite de custo ou com **Ctrl+C**, o relatório e os arquivos abaixo são gravados com o que
aconteceu até ali (a parada aparece no relatório). Um segundo Ctrl+C sai sem relatório.

### Retenções

Depois que os processos dos casos pagam, o operador de retenções (`OPERADOR(A) DE RETENÇÕES`) agrupa no mês
seguinte à competência o que o painel de impostos oferece; o processo de recolhimento (IMPOSTOS) segue a esteira
normal: ele anexa a guia (valor e vencimento; multa e juros se o prazo legal passou) antes da autorização, e
depois da baixa do processo pelo contas a pagar (o comprovante do banco vai sozinho para o recolhimento)
confirma o recolhimento (retenções RECOLHIDAS)
e, fechada a competência, gera o lote da EFD-Reinf, que o contador transmite. Prazos, guias e o dia da Reinf vêm de
`acervo/mundo/parametros.yaml` (`recolhimento_de_retencoes`), assim como os desvios plantados no operador. O
relatório ganha a seção "Recolhimentos das retenções e EFD-Reinf" e o gabarito confere `retencoes_esperadas`
(código, valor, base, competência, desfecho) e `reinf_esperada` (evento no lote da competência). Casos acontecem
depois da chegada com `eventos:` (ex.: `nota_cancelada_pelo_emitente`). Como o ciclo vai até o mês seguinte, o
padrão de `--max-dias` é 60.

## O que sai (por rodada, em `simulacao/saidas/<data-hora>/`)

| Arquivo | Para quê |
|---|---|
| `relatorio.md` | Para ler. Resultado por caso (confere / diverge / travado), defeitos plantados que o sistema barrou ou deixou passar, achados (erros 500, ações sem tela, documentos sem tipo...), diagnóstico de onde cada processo parou e linha do tempo de cada caso |
| `resumo.json` | Para comparar rodadas (antes e depois de uma mudança no GeCap) |
| `trace.jsonl` | Cada ação de cada agente: dia simulado, quem, o quê, estado antes/depois e a resposta da tela (mensagens, JSON, traceback) |
| `progresso.log` | O mesmo progresso mostrado no terminal, escrito enquanto a rodada anda |
| `agentes.jsonl` | Só com agentes Claude: cada conversa (pedido do dia, ferramentas chamadas com entrada e saída, resposta final, tokens e custo estimado) |

Com `--manter-banco`, dá para entrar no GeCap como qualquer persona (usuário = chave em `acervo/mundo/pessoas.yaml`, senha `simulacao`) e ver as filas e o histórico de cada processo.

## Como funciona

| Módulo | Papel |
|---|---|
| `carga.py` | Lê o acervo (mundo, casos, defeitos, gabarito) |
| `semente.py` | Cria grupos (`setup_headstart`), usuários, credores, contas e códigos de imposto a partir do acervo |
| `navegacao.py` | `Sessao`: `django.test.Client` com `force_login`; `submeter()` só envia um formulário que a tela realmente oferece |
| `balcao.py` | O que um usuário vê (caixa de entrada pelo motor de workflow) e faz (cada ação pela view real) |
| `politicas.py` | Fase 0: cada setor faz o óbvio, sem julgamento. O contas a pagar atende a recusa do ordenador pedindo ao credor o que foi apontado |
| `ia.py` | Fase 1: escolha do modelo por papel, conversa pelo Tool Runner do SDK `anthropic`, conta de tokens e teto de custo |
| `agentes.py` | Ferramentas comuns, beneficiário, proponente, ordenador e analista da prestação; quando cada agente é chamado |
| `agentes_setores.py` | Contas a pagar, fiscal, contador e conselheiro com IA |
| `mesa.py` | Relógio do mês (dias úteis), chegadas do acervo, laço de agentes, parada por término ou travamento, diagnóstico |
| `corretor.py` | Compara banco e gabarito; para cada defeito plantado, diz se o sistema barrou |
| `relatorio.py` | `relatorio.md`, `resumo.json`, `trace.jsonl` |

Regras específicas do CRECI-SC (alíquotas, prazos, quem é proponente, mapa de documentos) ficam no acervo, nunca no código.

## Cobertura da Fase 0

Os 16 casos do acervo:

- Processos de pagamento (C01–C08, C15, C16): cadastro, gestão fiscal, ateste, autorização, lançamento,
  comprovante, conferência, contabilização, conselho e arquivamento. Comprovante recusado pela soma leva o
  setor a desfazer o lançamento e pedir a cobrança corrigida (`respostas_do_mundo`).
- Diárias (C09–C13): o servidor pede a diária (e o reembolso de combustível, se for de carro), o proponente
  autoriza, o contas a pagar informa km e preço pelo mapa (`distancias_rodoviarias_km`), revisa, agrupa e paga;
  o beneficiário presta contas depois da viagem e o contas a pagar aceita.
- Suprimento de fundos (C14): concessão, pagamento, despesas do suprido ao longo do período, prestação com
  devolução do saldo e aprovação; a conferência do processo só anda depois disso.

A configuração da instalação (settings do `.env`, ex.: distância mínima do reembolso, documento exigido fora
da jurisdição) vem de `acervo/mundo/parametros.yaml`, chave `configuracao_instalacao`. O envio para assinatura
(Autentique) é simulado; nada sai para a rede.
