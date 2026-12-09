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

## Código

- Modelos: `apps/pagamentos/domain_models/conselho.py`; período e conclusão em `ReuniaoConselhoFiscal`.
- Regras: `apps/pagamentos/services/conselho_fiscal.py`.
- Telas: `apps/pagamentos/views/post_payment/conselho/colegiado.py`.
- Testes: `tests/fluxos/test_conselho_fiscal_colegiado.py`.

Próximo passo (fase C): painel por risco (ordem e destaque, sem dispensar a análise integral),
distribuição por risco e dossiê trimestral.
