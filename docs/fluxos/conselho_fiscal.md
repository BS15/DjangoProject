# Conselho Fiscal com vários conselheiros

Fase B do [plano de integração](../arquitetura/plano_integracao_sistema_processos.md) (seções 7.2, 7.3 e 7.8).
O Conselho tem N membros com mandato; os processos da pauta de cada reunião são distribuídos entre eles
(relatores), cada relator registra a análise dos seus processos e a reunião só é concluída com 100% da
pauta analisada e apreciada.

## Membros e mandatos

Tela **Conselho → Membros** (`membros_conselho_list`). Cada membro (`MembroConselhoFiscal`) é um usuário
com função (presidente, titular ou suplente), início e fim de mandato, ativo e "recebe processos na
distribuição" (desmarcado para suplente não convocado ou membro afastado). Só membro **vigente** (ativo e
com mandato cobrindo a data) relata e registra análise. O histórico das alterações fica gravado.

A presidência é o membro com função *presidente* ou quem tem a permissão
`pagamentos.pode_presidir_conselho`. Só ela cadastra membros, define o período, monta e distribui a pauta,
troca relatores e conclui a reunião.

## Pauta do período

Na tela de análise da reunião, a presidência informa o **período** (pagamentos de/até) e o critério de
distribuição (igual ou manual). **Montar pauta do período** inclui **todos** os processos aguardando o
Conselho pagos no período e ainda sem reunião: nenhum fica de fora sem decisão consciente. A pauta manual
(seleção de processos) continua disponível; toda inclusão cria a análise pendente do processo
(`AnaliseConselho`).

## Distribuição e impedimento

**Distribuir** entrega as análises sem relator aos membros que recebem processos, em partes iguais: do
maior para o menor valor, cada processo vai ao membro desimpedido com menos processos (desempate: menor
valor acumulado). Com "redistribuir", as análises ainda pendentes voltam para a distribuição.

**Impedimento:** um conselheiro nunca relata processo em que é beneficiário: credor do processo ou
beneficiário de diária, reembolso de combustível, jeton, auxílio-representação ou suprimento vinculado.
Se todos os membros estiverem impedidos, o processo fica sem relator e a tela avisa. A troca manual de
relator (coluna "Relator / análise") também recusa membro impedido ou sem mandato.

## Minha parte e análise

Cada conselheiro vê os seus processos em **Conselho → Minha parte**. Ao abrir um processo da sua parte, o
GeCap grava a primeira e a última abertura (evidência de que o processo foi disponibilizado e apreciado).
No próprio processo o relator registra a análise:

| Situação | Observação | Conclusiva? |
|---|---|---|
| Sem ressalvas | opcional | sim |
| Com ressalva | obrigatória | sim |
| Diligência (aguarda esclarecimento) | obrigatória | não |

Só o relator, com mandato vigente e sem impedimento, registra a análise do processo. A primeira análise
coloca a reunião em "em análise".

## Configuração

`CONSELHO_FISCAL_ANALISE_POR_RELATOR` (padrão `False`; CRECI-SC `True`, ver `.env.example`): ligada,
aprovar um processo no Conselho exige análise do relator sem ressalvas ou com ressalva, e recusar exige
análise com ressalva ou em diligência (guarda `analise_conselho_registrada` em
`workflows/processo_pagamento.yaml`). Desligada, o fluxo de um único conselheiro segue como antes.

## Conclusão (regra dos 100%)

**Concluir reunião** só é aceito quando: todas as análises são conclusivas, todos os processos têm
relator, nenhum processo da pauta aguarda a deliberação (aprovar/recusar) e nenhum processo pago no
período ficou fora da pauta. A tela lista o que ainda impede a conclusão. A reunião concluída registra
quem concluiu e quando, e não aceita mais alterações.

## Painel por risco (fase C)

Cada processo da pauta recebe uma pontuação de risco, recalculada ao montar a pauta, ao distribuir e no
botão **Recalcular risco**. O painel da reunião e a "minha parte" ordenam pelo risco; passar o mouse na
pontuação mostra os motivos, e o processo mostra os motivos no cartão da análise.

| Sinal | Peso padrão |
|---|---|
| Contingência | 3 |
| Aviso reconhecido com "Estou ciente" | 2 |
| Glosa ou valor a receber | 3 |
| Cancelamento | 3 |
| Recusado antes em alguma etapa | 2 |
| Recolhimento de imposto com multa/juros | 2 |
| Valor acima de `CONSELHO_FISCAL_VALOR_ALTO` | 2 |
| Credor sem pagamento nos 12 meses anteriores | 1 |
| Pago no dia do vencimento | 1 |
| Demanda de origem devolvida e reenviada | 1 |
| Beneficiário é membro do Conselho ou ordenador de despesa | 3 |

Os pesos mudam por instalação em `CONSELHO_FISCAL_PESOS_RISCO` (JSON; peso 0 desliga o sinal).

**Avisos reconhecidos.** Toda tela que pede "Estou ciente" grava o aviso (`AvisoReconhecido`: código,
mensagem, usuário, data, contexto) no objeto e no processo: aceite de demanda com avisos, concessão de
suprimento com avisos e cobrança de valor a receber sem contraditório.

## Modo de revisão

- **Integral** (`CONSELHO_FISCAL_MODO=integral`, CRECI-SC): todos os processos da pauta são analisados;
  o risco só ordena, destaca e equilibra a distribuição.
- **Risco** (outras instalações): são analisados os processos com pontuação >=
  `CONSELHO_FISCAL_RISCO_CORTE` e uma amostra aleatória de `CONSELHO_FISCAL_PERCENTUAL_AMOSTRA`% dos
  demais. A semente fica gravada na reunião e aparece no dossiê: a mesma semente reproduz a mesma amostra.
  Processo fora da amostra não recebe relator, não conta para os 100% e pode ser aprovado sem análise
  individual. Análise já iniciada nunca sai da seleção.

**Distribuição por risco:** do maior para o menor risco, cada processo vai ao relator desimpedido com
menor risco acumulado, para cada um ter parte parecida da carga difícil.

## Dossiê da reunião

**Dossiê (PDF)**: capa (período, totais, modo de revisão e semente), totais por tipo, maiores credores e
mês, processos na ordem de risco com relator, situação, seleção e motivos, exceções registradas
(contingências, valores a receber, avisos reconhecidos com quem ficou ciente) e as ressalvas e
diligências dos relatores. **Planilha (xlsx)**: a lista completa e as exceções. É o que vai ao sistema de
processos com a minuta do parecer.

## Parecer assinado

A presidência anexa o PDF do parecer assinado (ICP) com o número. O GeCap exige 100% das análises
registradas e nenhuma diligência pendente, aprova em lote, pelo motor, todos os processos da pauta que
aguardam o Conselho (com o número do parecer na trilha de cada um) e conclui a reunião. Tudo numa
transação: se um processo falhar, nenhum é aprovado. Com a integração (fases D e E), o retorno do parecer
assinado no 1Doc fará o mesmo automaticamente.

## Código

- Modelos: `apps/pagamentos/domain_models/conselho.py`; período e conclusão em `ReuniaoConselhoFiscal`.
- Regras: `apps/pagamentos/services/conselho_fiscal.py` (pauta, distribuição, análise, parecer),
  `risco_conselho.py` (pontuação e amostra) e `dossie_conselho.py` (PDF e planilha).
- Avisos reconhecidos: `commons/workflow/avisos.py` e `AvisoReconhecido` em `commons/workflow/models.py`.
- Telas: `apps/pagamentos/views/post_payment/conselho/colegiado.py`.
- Testes: `tests/fluxos/test_conselho_fiscal_colegiado.py` e `tests/fluxos/test_conselho_risco_dossie.py`.

Próximo passo (fase D): adaptador do sistema de processos com implementação falsa, referência externa
1:1 e conciliação.
