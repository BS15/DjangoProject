# Simulação dos setores

Funcionários simulados tramitam um "mês do setor" fictício (`simulacao/acervo/`) pelo GeCap, cada um com o seu usuário e o seu grupo, usando as **mesmas telas** que as pessoas usam. No fim, um corretor compara o resultado com o gabarito e escreve um relatório.

Plano completo e fases: `relatorios/plano_agentes_setores.md` (pasta do projeto, fora do repositório).

## Rodar

```bash
python manage.py simular                 # todos os casos
python manage.py simular C01 C02 C08     # só alguns
python manage.py simular --manter-banco  # grava no banco para navegar no resultado (banco descartável!)
python manage.py simular --zerar-banco --manter-banco   # flush antes (só com DEBUG=True)
```

Por padrão tudo roda numa transação desfeita no fim: **o banco não muda**. Leva cerca de 1 segundo por caso.

### Com agentes Claude (Fase 1)

```bash
pip install -r requirements-simulacao.txt
ant auth login            # conta do Claude Console (separada do claude.ai), ou exporte ANTHROPIC_API_KEY
python manage.py simular C07 C13 --agente ordenador --agente beneficiario --agente analista_prestacao
python manage.py simular --agente ordenador=sonnet --limite-usd 2
```

Três papéis podem decidir com IA: `ordenador` (autoriza ou recusa pagamentos com justificativa; autoriza as
diárias em que é proponente), `beneficiario` (pede a diária, anexa o que o sistema exigir, presta contas e pode
pedir documentos a terceiros) e `analista_prestacao` (aceita ou devolve a prestação de contas da diária). Os
demais papéis seguem as políticas determinísticas. Modelo padrão `claude-opus-5-5` (aceita `opus`, `sonnet`,
`haiku` ou o id completo); também por variável `SIMULACAO_MODELO_<PAPEL>` (`deterministico` desliga).

Isso **gasta créditos da API**. A rodada para sozinha no teto `--limite-usd` (padrão US$ 5, ou
`SIMULACAO_LIMITE_USD`); cada item sai da caixa do agente depois de 2 expedientes sem decisão ou 4 no total.
As personas (o prompt de cada papel) ficam em `acervo/personas/`, junto das outras regras do órgão.

## O que sai (por rodada, em `simulacao/saidas/<data-hora>/`)

| Arquivo | Para quê |
|---|---|
| `relatorio.md` | Para ler. Resultado por caso (confere / diverge / travado), defeitos plantados que o sistema barrou ou deixou passar, achados (erros 500, ações sem tela, documentos sem tipo...), diagnóstico de onde cada processo parou e linha do tempo de cada caso |
| `resumo.json` | Para comparar rodadas (antes e depois de uma mudança no GeCap) |
| `trace.jsonl` | Cada ação de cada agente: dia simulado, quem, o quê, estado antes/depois e a resposta da tela (mensagens, JSON, traceback) |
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
| `agentes.py` | Fase 1: as ferramentas de cada papel (só o que a tela daquela pessoa mostra) e quando cada agente é chamado |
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
