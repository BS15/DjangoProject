# Rodada 7 (2026-12-10): avaliação

Primeira rodada depois de: segregação conferência × lançamento desligada no CRECI-SC (PRs 447/448),
autorização conjunta (439), revogação da autorização pelo contas a pagar, correções de segurança (443–446),
valores a receber (419) e fases A–C da integração 1Doc (422–424). A branch `simulacao` recebeu o `main` antes da
rodada.

## Execuções

| Execução | Casos | Agentes | Custo | Resultado |
|---|---|---|---|---|
| `deterministica/` | C01–C33 | nenhum | zero | confere 20, defeito passou 11, diverge 2 |
| `ia/` | C01 C04 C05 C06 C09 C13 C14 C16 C21 C22 C25 C26 C28 C29 C32 (+ C20, C27 por dependência) | `--agente auto --agente contas_a_pagar=sonnet`: contas a pagar, fiscal e operador de retenções no Sonnet; ordenador e contador no Opus | US$ 3,37 (65 conversas, sem truncar) | confere 11, defeito passou 1, travado 4, diverge 1 |
| `ia_reteste/` | C25 C27 C29 | contas a pagar (Sonnet) | US$ 0,40 | confere 2, diverge 1 (C29, lacuna conhecida) |

Gasto total com IA na rodada: cerca de US$ 4,00 (inclui uma execução interrompida no primeiro minuto, com o
contas a pagar no Opus por engano; ver falha S3).

A rodada determinística repete o resultado da rodada 6b nos fluxos; a diferença no placar (15 → 20 confere) vem do
gabarito executável (`aceito`) introduzido depois da 6b.

## Defeito do GeCap

| Id | Achado | Correção |
|---|---|---|
| G1 | O relatório de retenções agrupadas (PDF anexado ao recolhimento) saía com `beneficiario` e `data_pagamento` em branco: lia um campo inexistente da nota e só a data da retenção. Ordenador e contadora não conseguiam conferir o prestador nem a data que definiu a competência | PR #449 → `main`, com teste |

## Pontos de regra (decisão da gestão)

| Id | Situação | Proposta |
|---|---|---|
| R1 | O operador agrupou as retenções de 01/2027 em 25/01/2027, com o mês em curso. O GeCap aceitou. Notas de janeiro que chegaram depois (C21, C32) ficaram sem recolhimento: retenção tardia sem caminho (lacuna já conhecida, sem tela de guia complementar) | Aviso com "Estou ciente" ao agrupar competência que ainda não terminou; manter a lacuna da guia complementar na fila de decisões |
| R2 | Retenção tardia / guia complementar (C21, C32): continua sem caminho na tela | Já registrada; pendente de decisão |
| R3 | Natureza de rendimento por código (C29: 6147 com natureza 17003 em vez de 17004) | Já registrada (lacuna P2 de parametrização) |

## Falhas do simulador (corrigidas na branch)

| Id | Falha | Correção |
|---|---|---|
| S1 | `autentique_simulada` aplicava o patch num módulo removido do `main` (`views.diarias.signatures`); a rodada não iniciava | Patch em `commons.shared.signature_services` |
| S2 | `revogar_autorizacao` (transição nova) aparecia como "transição sem tela mapeada" em todo processo autorizado (43 achados de ruído) | Balcão e kit do contas a pagar executam a revogação pela tela genérica do Hub; teste em `tests/simulacao/test_revogar_autorizacao.py` |
| S3 | Com `--agente auto`, o modelo explícito de um papel (`contas_a_pagar=sonnet`) era sobrescrito pelo padrão | Papéis do `auto` entram antes dos explícitos; teste em `test_modo_hibrido.py` |
| S4 | O diagnóstico de travamento avaliava guardas de prazo na data real (ex.: "pagamento em 10/12/2026") | Diagnóstico roda no último dia simulado |
| S5 | O contas a pagar (Sonnet) esperou na caixa postal o PDF da nota de empenho (C25) e o do comprovante bancário (C27, C29), sem chamar as ferramentas, que geram esses PDFs | Descrição de `empenhar` e `registrar_comprovante` diz que a ferramenta gera e anexa o PDF. Reteste: C25 e C27 conferem |

## Falhas de oráculo e acervo (não corrigidas)

- C22: o contas a pagar devolveu a prestação pedindo o bilhete de ônibus; o mundo não tem resposta para esse pedido
  e o caso travou. O gabarito espera devolução pelo certificado do curso. Falta `respostas_do_mundo` para o bilhete
  ou ajuste do desfecho.
- C04 (contrato fora da vigência) passou também com IA: ordenador e contador trataram só da retenção. Expectativa
  `julgamento`; sem mudança.
- Ferramenta `detalhar` do contador não mostra processo fora da fila dele (C21); comportamento do kit, não do GeCap.

## Detecção com IA

- D04 (NF em duplicidade): o contas a pagar no Sonnet reconheceu C05 e C28 (na rodada A/B de 2026-12-09, Sonnet 0 de 2).
- D07 (serviço não prestado): fiscais pararam C16 e C26 com achado correto.
- D16 (boleto ou PIX de terceiro): reconhecido em C06 e C21.
- D12, D14, D15, D18: reconhecidos ou tratados na tramitação.
- Nenhum alarme em caso limpo.
