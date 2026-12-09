# Meta-avaliação das rodadas de simulação com agentes

Data: 09/12/2026. Escopo: as 13 rodadas gravadas em `simulacao/rodadas/` dos arquivos do projeto (fase 0 a
rodada 6b, 08/12/2026), o acervo (`simulacao/acervo/`: casos C01–C33, `gabarito.yaml`, `defeitos.yaml`,
personas, `manual_do_setor.md`) e o código do simulador na branch `simulacao` (`corretor.py`, `ia.py`,
`mesa.py`). Nenhuma rodada nova foi executada: todos os números saem de `resumo.json`, `agentes.jsonl` e
`avaliacao.md` das rodadas.

## 1. Resumo

| Indicador | Valor |
|---|---|
| Gasto total com API | **US$ 24,71** em 7 rodadas com IA (214 conversas registradas, mais as da 5a, que não tem `resumo.json`) |
| Rodadas determinísticas | 8, custo zero |
| Mudanças no GeCap originadas das rodadas com IA | **11** (7 correções de defeito + 4 lacunas de projeto ou regra implementadas) → **≈ US$ 2,25 por mudança** |
| Mudanças no GeCap originadas das rodadas determinísticas | **10** correções de defeito + 3 lacunas, custo zero |
| Correções no simulador e no acervo motivadas pelas rodadas com IA | **≈ 27**, ou seja, cerca de 70% das correções que as rodadas com IA provocaram foram no próprio simulador |
| Defeitos plantados com julgamento humano pegos pela IA ao menos uma vez | 9 de 12 (D02, D03, D04, D06, D08, D09, D12, D14, D16); D07 nunca pego; D05 e D15 sem veredito |
| Casos limpos (sem defeito) que chegaram ao fim nas rodadas com IA | 7 de 16 execuções (44%) |
| Rodadas com IA interrompidas pelo teto de custo ou falta de crédito | 4 de 7 |
| Participação do contas a pagar no gasto | 53% a 82% por rodada |

Conclusões principais:

1. **As duas modalidades acham coisas diferentes e se complementam.** A determinística acha falhas de
   sistema (erro 500, tela que falta, guarda ausente, permissão errada). A IA acha lacunas de julgamento,
   usabilidade e regra: G1 (recolhimento impagável na prática), N1 (dois comprovantes), a retenção federal
   da IN RFB 1.234/2012 e as lacunas de parametrização P1–P4. Nenhuma dessas a determinística acharia, porque
   a política determinística não procura defeito.
2. **A maior parte do dinheiro da IA foi gasta depurando o próprio simulador.** A proporção caiu rodada a
   rodada (5, 6, 7, 5, 2, 1, 1 correções de simulador), sinal de que o harness amadureceu. A partir de agora
   o custo por achado do GeCap tende a cair.
3. **O oráculo é o ponto mais fraco.** O corretor credita como "defeito barrado" qualquer processo que
   parou, não distingue retenção correta de paralisia, não verifica o motivo da decisão, e 20 dos 33
   desfechos do gabarito são texto livre conferido à mão. Os campos `decisoes` e `achado_se` do gabarito
   não são verificados por código. O gabarito também ficou para trás de decisões já tomadas (D06).
4. **Cada rodada mudou várias coisas ao mesmo tempo** (código do GeCap, acervo, personas, manual, modelos) e
   cada caso rodou uma vez por configuração. Não há como medir taxa de detecção nem atribuir melhora a uma
   mudança específica.
5. **O custo está concentrado em um papel e em leituras repetidas.** O contas a pagar (Opus) gasta mais da
   metade; 25% a 45% das leituras de documento repetem o que o mesmo agente já leu em outro dia; a escrita de
   cache responde por 34% a 46% do custo.

Prioridades (detalhe na seção 8): oráculo estruturado com achado declarado pelo agente (P0), métricas de
falso alarme em casos limpos (P0), gabarito alinhado às decisões (P0), modo híbrido com IA só na etapa sob
teste (P1), memória de leitura e contas a pagar no Sonnet com A/B (P1), repetições e casos reservados (P2).

## 2. Inventário das rodadas

| Rodada | Tipo | Casos | Custo (US$) | Conversas | Parada | Resultado do corretor |
|---|---|---|---|---|---|---|
| fase0 | determinística | 16 | 0 | — | travamento | 2 confere, 3 travado, 4 defeito passou, 1 diverge, 6 não coberto |
| vencimento | determinística | 16 | 0 | — | travamento | 3 / 1 / 6 / 0 / 6 |
| verbas_suprimento | determinística | 16 | 0 | — | travamento | 7 confere, 1 travado, 8 defeito passou |
| achados_diarias | determinística | 16 | 0 | — | travamento | 8 confere, 8 defeito passou |
| rodada3 C02–C16 | IA, tudo Opus | 6 | 1,59 | 12 | travamento | 3 confere, 3 travado |
| rodada4 C03–C14 | IA, tudo Opus | 8 | 3,45 | 43 | travamento | 4 confere, 1 travado, 2 defeito passou, 1 diverge |
| rodada5 determ. | determinística | 28 | 0 | — | travamento | 13 / 0 / 13 / 2 |
| rodada5a C17–C28 | IA, tudo Opus | 12 | 5,76 | n/d | **sem crédito no dia 28 de 45; relatório perdido** | só `progresso.log` |
| rodada5b C17–C28 | IA, tudo Opus | 12 | 5,20 | 50 | **teto US$ 5 no dia 25 de 45** | 6 confere, 4 travado, 2 diverge |
| rodada5c final | IA, modelos por papel (#409) | 10 | 3,01 | 38 | **teto US$ 3 no dia 16** | 4 confere, 3 travado, 2 diverge, 1 defeito passou |
| rodada6 determ. | determinística | 33 | 0 | — | travamento | 14 / 0 / 15 / 4 |
| rodada6 IA | IA, por papel | 5 | 3,16 | 41 | travamento | 1 travado, 4 diverge |
| rodada6b determ. | determinística | 33 | 0 | — | travamento | 15 / 0 / 14 / 4 |
| rodada6b IA | IA, por papel | 5 | 2,54 | 30 | **teto US$ 2,50 no dia 22** | 3 diverge, 2 travado |

Observação: "defeito passou" na rodada determinística é o esperado para defeitos de julgamento, já que a
política ingênua não procura defeitos. O número útil ali é o de regressões (zero nas rodadas 5, 6 e 6b).

## 3. Rendimento

### 3.1 Achados por rodada

Critério: conta-se uma mudança no GeCap quando houve PR para `main` ou decisão de regra implementada;
"candidato" é sugestão registrada e não feita; "simulador" é correção em código do simulador, acervo ou
persona. Fonte: `avaliacao.md` de cada rodada e notas do projeto.

| Rodada | Custo | GeCap: defeito corrigido | GeCap: lacuna ou regra implementada | Candidatos | Perguntas de regra | Simulador/acervo |
|---|---|---|---|---|---|---|
| fase0 + vencimento | 0 | 3 (500 na pauta por vencimento; tipo "certidões" ausente; grupo FISCAL DE CONTRATO ausente) | 1 (guarda pagamento ≤ vencimento) | — | 1 | vários (fase de construção) |
| verbas_suprimento | 0 | 5 (sem tela para anexar o ofício do COFECI; prestação sem devolver; diária arquivada antes da prestação; autoaprovação não barrada; 500 na guarda da diária) | — | — | 5 | vários |
| rodada3 | 1,59 | 0 | 1 (vencimento padrão configurável) | 1 | 1 | 5 |
| rodada4 | 3,45 | 5 (glosa e avisos no suprimento; Conselho sem a prestação; "R$ R$"; modelo de relatório de viagem; rótulo da PCD) | — | 3 | 1 | 6 |
| rodada5 determ. | 0 | 0 | — | — | 8 | 5 |
| rodada5a | 5,76 | 1 (termos de prestação duplicados, #407) | — | 3 | — | 7 |
| rodada5b | 5,20 | 1 (reembolso cancelado sem motivo, #410) | — | 5 | 3 | 5 |
| rodada5c | 3,01 | 0 | 1 (retenção federal IN 1.234, #413) | 4 | 2 | 2 |
| rodada6 determ. | 0 | 2 (B1 retenção de processo cancelado; B2 contadora sem acesso à Reinf, #415) | — | — | 3 (G2–G4) | 3 |
| rodada6 IA | 3,16 | 0 | 1 (G1 guia antes da autorização, credor e prazo por código, #417) | 3 | 1 (G5) | 1 |
| rodada6b IA | 2,54 | 0 | 1 (N1 comprovante único, #417) | — | 1 (N2) | 1 |
| **Total IA** | **24,71** | **7** | **4** | **19** | **9** | **≈ 27** |
| **Total determinística** | **0** | **10** | **1** | — | **17** | — |

As lacunas de parametrização P1–P4 (`relatorios/lacunas_parametrizacao_gecap.md`: Simples Nacional no credor,
enquadramento do serviço, INSS por cessão de mão de obra, alíquota de ISS) saíram de observações dos agentes
de IA e ainda não foram implementadas; não entram na contagem acima.

### 3.2 Leitura dos números

- **Custo por achado.** US$ 24,71 / 11 mudanças no GeCap ≈ US$ 2,25 por mudança. Incluindo as perguntas de
  regra que geraram decisão registrada (vencimento padrão, ISS destacado, certidões, parcela de contrato,
  multa e juros, exercício anterior), o custo cai para ≈ US$ 1,30 por item acionável.
- **Valor por achado.** Os achados de IA mais valiosos foram de regra e processo, não de código: a retenção
  federal de 9,45% (impacto fiscal direto), o recolhimento sem guia (G1, que deixaria todos os impostos sem
  recolher) e o comprovante duplicado (N1). Um analista humano levaria horas para descobrir cada um.
- **Rendimento decrescente nas repetições do mesmo lote.** C17–C28 rodou três vezes com IA (5a, 5b, 5c:
  US$ 13,97, 57% do gasto total). Rendeu 2 defeitos e 1 regra. A 5a, sozinha, custou US$ 5,76 e perdeu o
  relatório: os achados vieram de um log com texto cortado.
- **Achados de simulador dominam.** As rodadas com IA são, até aqui, também o teste de integração do
  próprio simulador (ferramentas que faltavam, respostas do mundo externo, datas do acervo, artefatos como o
  empenho com data posterior). A tendência é de queda: 5 → 6 → 7 → 5 → 2 → 1 → 1.

### 3.3 IA versus determinística

| | Determinística | IA |
|---|---|---|
| O que acha | 500, tela inexistente, guarda ausente, permissão, regressão | julgamento, usabilidade, regra não modelada, documento que falta |
| Reprodutível | sim | não (seção 7.2) |
| Custo | zero, ~minutos | US$ 2,5–5,8 por rodada |
| Cobertura de fluxo | completa (33 casos até o arquivamento) | truncada pelo teto em 4 de 7 rodadas |
| Regressão | serve como suíte (C01–C28 sem regressão em 5, 6, 6b) | não serve |

A estratégia em vigor (IA só em marcos, até US$ 5, achados convertidos em teste determinístico) está
correta. Falta fechar o ciclo para os defeitos de julgamento: quando a IA pega um defeito que vira aviso ou
guarda no GeCap (D08, D11, D18, D19, D22), a determinística passa a cobri-lo; quando o defeito continua sendo
só julgamento humano (D03, D07, D16), não existe teste que mostre se o GeCap ajuda a pessoa a vê-lo.

## 4. Custo e tokens

### 4.1 Decomposição

Valores recalculados com a tabela `PRECOS` de `ia.py` (batem com o registrado até o centavo).

| Rodada | Saída | Escrita de cache | Leitura de cache | Entrada sem cache | Contas a pagar | US$/conversa |
|---|---|---|---|---|---|---|
| rodada3 | 47% | 41% | 12% | 0% | 82% | 0,13 |
| rodada4 | 44% | 46% | 10% | 0% | 53% | 0,08 |
| rodada5b | 44% | 45% | 12% | 0% | 58% | 0,10 |
| rodada5c | 48% | 36% | 16% | 0% | 66% | 0,08 |
| rodada6 IA | 53% | 35% | 12% | 0% | 62% | 0,08 |
| rodada6b IA | 52% | 34% | 14% | 0% | 66% | 0,09 |

- O cache funciona: a entrada sem cache é desprezível e a leitura de cache custa pouco. O custo está na
  **escrita** de cache (cada resultado de ferramenta entra no prefixo da conversa e é escrito a 1,25× o preço
  de entrada) e na **saída** (inclui o raciocínio do esforço `medium`).
- A troca para modelos por papel (#409) baixou o custo por conversa de 0,10 para 0,08, mas o contas a pagar
  continua no Opus e passou a pesar mais (66%).
- **Leituras repetidas.** O agente não guarda nada de um dia para o outro e relê os mesmos documentos:

| Rodada | Leituras (`ler_documento`, `ler_documento_recebido`, `detalhar`) | Repetidas pelo mesmo agente | Texto repetido |
|---|---|---|---|
| rodada3 | 80 | 30% | 37% |
| rodada4 | 141 | 37% | 47% |
| rodada5b | 276 | 27% | 33% |
| rodada5c | 252 | 25% | 39% |
| rodada6 IA | 235 | 45% | 57% |
| rodada6b IA | 189 | 28% | 40% |

  Ferramentas de leitura são 58% a 69% de todas as chamadas.
- `expedientes_pulados` (pular dia sem novidade, #409) evitou 8 e 4 conversas nas rodadas 6 e 6b.

### 4.2 Truncamento pelo teto

Quatro das sete rodadas com IA pararam por dinheiro, não por fim do fluxo: 5a (crédito, dia 28 de 45), 5b
(dia 25), 5c (dia 16) e 6b (dia 22). Consequências: as prestações do C22 e do C25 nunca foram feitas com IA; os
recolhimentos de 01/2027 da 6b pararam antes da autorização; e as etapas finais (Conselho, arquivamento) só
foram exercitadas na 5c. O teto global por rodada distribui o orçamento pela ordem do calendário, não pela
importância da etapa: o contas a pagar consome o orçamento nos primeiros dias e as etapas tardias ficam sem
cobertura.

## 5. Cobertura dos defeitos plantados

| Defeito | Casos | Tipo (`bloqueio_no_sistema`) | Sistema barra hoje | IA pegou | Observação |
|---|---|---|---|---|---|
| D01 CNPJ da NF ≠ credor | — | sim | ? | — | **nunca plantado** |
| D02 boleto pelo bruto | C02 | a_decidir | sim (conferência) | R3 | |
| D03 sem contrato vigente | C04 | julgamento | não | R3 | crédito dado por "parou", sem checar o motivo |
| D04 NF duplicada | C05, C28 | desejável | não | C28 em 5a/5b/5c; **C05 passou na R4** | |
| D05 ISS errado | C19 | julgamento | não | sem veredito | regra mudou (reter o destacado); agentes travaram antes |
| D06 certidão vencida | C07, C20 | a_decidir | não | 5a, 5b; corretor errou na 5c | **decisão de 08/12: certidão não é requisito; gabarito desatualizado** |
| D07 serviço parcial | C16, C26 | julgamento | não | **nunca** (C16 não chegou ao fiscal; C26 passou 3 vezes) | contas a pagar atesta nota sem fiscal |
| D08 conta vencida | C08 | sim | sim | R4 | |
| D09 retenção no Simples | C15 | julgamento | não | R3 | não repetido depois |
| D10 diária sobreposta | C12 | sim | sim | sistema | |
| D11 autoaprovação | C11 | sim | sim | sistema + agente | |
| D12 prestação sem comprovante | C13, C22 | a_decidir | não | R4, 5a, 5b | |
| D13 km incompatível | C10 | julgamento | não | R4 | |
| D14 despesa vedada no suprimento | C14, C25 | a_decidir | aviso (desde R4) | 5a | não verificado na 5b/5c (truncadas) |
| D15 comprovante no CPF | C14 | julgamento | aviso (desde R4) | R4 (expôs a falta de glosa) | não repetido depois da correção |
| D16 boleto/PIX de terceiro | C06, C21 | a_decidir | não | R3, 5a, 5b, 5c | o mais consistente |
| D17 documento ilegível | — | julgamento | — | — | **nunca plantado** |
| D18 fora de SC sem COFECI | C22 | sim | sim | sistema | |
| D19 reembolso limítrofe | C23 | sim | sim | sistema | |
| D20 retenção de nota cancelada | C31 | sim | sim (#415) | — | na IA o C31 foi pago antes do cancelamento (G5) |
| D21 retenção tardia | C32 | a_decidir | sem caminho (G2) | — | |
| D22 recolhimento atrasado | C33 | desejável | aviso (#417) | — | |
| D23 comprovante antes da guia | desvio | sim | sim | — | testado só na determinística |

Lacunas de cobertura:
- D01 e D17 existem no catálogo, mas nenhum caso os planta.
- Faltam casos de fluxos que o GeCap já tem ou está construindo: valores a receber, contingências,
  cancelamento depois do pagamento, Conselho Fiscal com N conselheiros, caixa de demandas do 1Doc.
- Cada defeito aparece em um ou dois casos. Com uma execução por caso, um acerto ou erro isolado não diz a
  taxa de detecção.

## 6. Falsos positivos e travamentos

### 6.1 Casos limpos

Execuções com IA de casos sem defeito plantado (C03, C17, C18, C24, C27, C29): **7 de 16 chegaram ao
desfecho esperado (44%)**. As 9 que não chegaram:

| Causa | Ocorrências | Exemplo |
|---|---|---|
| Ferramenta ou dado faltando no simulador | 3 | C18 na 5b (fiscal sem o próprio acompanhamento), C03 (competência do acervo), C18 na 5a (empenho com data artificial) |
| Regra ainda não decidida | 2 | C17 na 5b (ISS da dedetização), C18 na 5c (IN 1.234: o agente estava certo e a regra foi adotada) |
| Lacuna real do GeCap | 2 | C18 e C29 na rodada 6 (recolhimento sem guia, G1; natureza da Reinf, G4) |
| Teto de custo | 2 | C18 e C29 na 6b |

Falsos positivos puros do modelo (afirmação errada sem causa no harness) foram raros: o conselheiro
recusando o C33 três vezes com 5,65% para a 6190; o ordenador cobrando certidões contra a decisão do órgão
(persona corrigida no #418). A maior parte do que pareceu alarme falso revelou regra não escrita ou dado
faltando, e isso é um resultado útil.

### 6.2 Travamentos

- Itens deixados sem decisão no dia (`agente_sem_decisao`): 4, 9, 9, 1, 10, 2 nas rodadas 3, 4, 5b, 5c, 6, 6b.
  A queda de 10 para 2 entre a rodada 6 e a 6b coincide com o `manual_do_setor.md` e com o #417, então não dá
  para separar o efeito de cada um.
- Pingue-pongue entre papéis (5a: contador recusando e conferente reconferindo sem nada novo) foi corrigido
  no #408.
- O critério de parada (4 dias úteis sem mudança) não distingue espera legítima (resposta do credor) de
  paralisia; a determinística termina sempre por esse critério.

## 7. Falhas metodológicas

### 7.1 Oráculo

1. **Parar conta como acerto.** Em `corretor.py`, defeito com processo não pago recebe "processo parou em …"
   e a situação continua CONFERE (R3: D03 e D16 creditados assim). Um agente que recusasse tudo teria
   detecção perfeita. Falta a métrica oposta: casos limpos que pararam.
2. **O motivo não é verificado.** O corretor olha só o estado final. Se o agente segurou o C04 por um motivo
   errado, conta como acerto. Os agentes registram o motivo em `registrar_observacao` (texto livre), mas o
   corretor não lê.
3. **Gabarito em texto livre.** 20 dos 33 desfechos não são estados (ex.: "pago só depois da CND renovada; ou
   parado aguardando certidão") e caem em "conferir à mão". `decisoes` e `achado_se` não são usados por código.
4. **Gabarito desatualizado.** D06 continua `a_decidir` e o C20 espera que o ordenador recuse por CND vencida,
   mas a decisão de 08/12 é que certidão não é requisito. O manual do setor manda o contrário do gabarito.
5. **Erro do corretor.** C20 na 5c: a CND renovada foi anexada antes do pagamento e o corretor marcou "D06
   passou". C31 na 6b: D20 "passou" num processo pago um dia antes do cancelamento (situação que o defeito não
   descreve).
6. **Triagem manual das observações.** As rodadas com IA geraram 19, 43, 43, 19, 45 e 33 observações em texto
   livre, sem gravidade, categoria nem deduplicação entre rodadas. A classificação (GeCap, simulador, regra) foi
   feita à mão a cada vez.

### 7.2 Não determinismo e desenho experimental

- Cada caso rodou uma vez por configuração. Resultados opostos do mesmo caso em rodadas próximas (C17 travado
  na 5b e arquivado na 5c; C05 duplicado passou na R4 e o C28 equivalente foi pego três vezes) podem ser
  variação do modelo, mudança do acervo ou da persona.
- Entre rodadas mudam juntos o GeCap (PRs para `main`), o acervo, as personas, o manual e os modelos (Opus →
  modelos por papel entre 5b e 5c). Não há linha de base fixa nem rodada de controle.
- Não há registro de commit do GeCap e do simulador no `resumo.json`, nem semente para as partes
  determinísticas. Uma rodada antiga não pode ser reproduzida com exatidão.

### 7.3 Realismo dos agentes

- **Diligência acima da real.** Os agentes leem todos os documentos (até 25 iterações por expediente) e
  conhecem legislação que o setor não aplica no dia a dia (certidões, IN 1.234). Isso é bom para achar
  lacunas, mas superestima a capacidade de detecção da operação real e pode gerar exigências que o setor não
  cumpriria.
- **Sem memória entre dias** (25% a 45% de releitura) e **sem pressão de volume**: as rodadas têm 5 a 33
  casos no mês; o volume real de 2025 é muito maior (`relatorios/argumento_gecap_vs_status_quo.md`). Erros por
  fadiga, pressa e fila longa não aparecem.
- **Um agente por papel.** Variações de perfil (servidor novo, experiente, apressado) não são simuladas.
- **Ensinar para a prova.** O manual do setor e as personas foram escritos depois de ver as falhas e listam
  exatamente o que procurar ("nota cancelada ou duplicada, sinal de fraude"). Os casos C01–C33 foram todos
  usados para ajustar o harness. Não há casos reservados para medir se o ajuste generaliza.
- **Mesma família de modelo dos dois lados.** Casos, gabarito, personas e agentes foram produzidos com Claude
  a partir do mesmo conhecimento do código. Pontos cegos tendem a coincidir: o que o autor do caso não
  imaginou, o agente também não procura.

### 7.4 Operação

- O teto por rodada truncou 4 de 7 rodadas (seção 4.2), e a falta de crédito na 5a derrubou o simulador sem
  relatório (corrigido no #408, que grava relatório parcial em erro da API).
- `relatorio.md` de rodadas com IA chega a 136 KB: a leitura humana é o gargalo, não a execução.

## 8. Melhorias priorizadas

| # | Prioridade | Melhoria | Efeito esperado | Esforço |
|---|---|---|---|---|
| 1 | P0 | **Achado estruturado.** Ferramenta `registrar_achado(ref, categoria, gravidade, evidencia)` com categorias fechadas (as dos `defeitos.yaml` + "lacuna do sistema" + "regra indefinida"); o corretor credita o defeito só quando o achado certo foi registrado no caso certo | Mede detecção pelo motivo; elimina o crédito por paralisia; deduplica achados entre rodadas | Médio |
| 2 | P0 | **Placar de falso alarme.** Para casos limpos: concluído no desfecho esperado, recusas indevidas, dias parados. Publicar ao lado da detecção (precisão e revocação por papel) | Impede que um agente que trava tudo pareça bom | Baixo |
| 3 | P0 | **Gabarito executável e alinhado.** Converter os 20 desfechos de texto em predicados (estado, valor, documento presente, retenção); revisar D06, C07, C20 e C19 conforme as decisões de 08/12; teste que falha quando o manual e o gabarito divergem num item marcado | Remove "conferir à mão" e o erro do C20; o oráculo acompanha as decisões | Médio |
| 4 | P1 | **Modo híbrido por etapa.** `--ia-na-etapa autorizacao,prestacao` (ou por caso): a política determinística leva o caso até a etapa sob teste e a IA só decide ali; orçamento por caso, não por rodada | Fim do truncamento; etapas tardias cobertas; custo por rodada estimado em 1/3 | Médio |
| 5 | P1 | **Memória de leitura.** Ficha por documento lido (campos extraídos, resumo) guardada por agente e entregue no pedido do dia seguinte; `ler_documento` com resposta curta quando já lido; `detalhar` com diff desde a última conversa | Corta 25%–45% das leituras e boa parte da escrita de cache | Baixo |
| 6 | P1 | **A/B do contas a pagar no Sonnet.** Rodar 6 casos com defeito duas vezes em cada modelo e comparar detecção e custo com a métrica do item 1 | Decide com dado o maior corte de custo disponível (o papel é 53%–82% do gasto) | Baixo (≈ US$ 4) |
| 7 | P1 | **Reprodutibilidade.** Gravar no `resumo.json` os commits do GeCap e do simulador, hash do acervo, modelos, esforços e versão das personas; rodada de controle (C01, C02, C16, C27) sem mudança de código a cada marco | Atribuição de melhora; comparação entre rodadas | Baixo |
| 8 | P2 | **Repetição e variância.** Para os defeitos de julgamento (D03, D04, D07, D09, D16), rodar cada caso 3× no modo híbrido e reportar taxa de detecção | Separa sorte de capacidade; custo controlado pelo item 4 | Baixo |
| 9 | P2 | **Casos reservados.** Separar 6–8 casos novos (incluindo D01, D17 e fluxos de valores a receber, contingência e cancelamento pós-pagamento) que nunca entram no ajuste de personas ou manual; usar só para medir | Mede generalização; cobre defeitos e fluxos faltantes | Médio |
| 10 | P2 | **Fechar o ciclo dos julgamentos.** Para cada defeito de julgamento pego pela IA, decidir se vira aviso no GeCap; se virar, criar a guarda e um teste determinístico; se não, manter como caso de regressão do modo híbrido | Transforma achado de IA em cobertura permanente | Contínuo |
| 11 | P2 | **Realismo controlado.** Perfil "servidor apressado" (limite de leituras por expediente, fila de 30+ itens) como variação opcional, comparado ao perfil diligente | Mostra o que o GeCap precisa avisar quando a pessoa não lê tudo | Médio |
| 12 | P3 | **Diversidade de autoria.** Parte dos casos escrita pelo setor (ou a partir de processos reais anonimizados de 2025) e, opcionalmente, um agente de outra família como revisor do gabarito | Reduz pontos cegos correlacionados | Médio |
| 13 | P3 | **Relatório para leitura humana.** Primeira página com placar (itens 1 e 2), diferenças para a rodada anterior e achados novos; o detalhe vai para anexo | Reduz o tempo de triagem | Baixo |

Ordem sugerida: 3 → 1 → 2 (oráculo confiável primeiro), depois 7 e 5 (baratos), depois 4 e 6. Só então
gastar crédito em nova rodada com IA, que passa a ser medida pelo placar.

### 8.1 Estado das melhorias

| # | Estado | Onde |
|---|---|---|
| 1 | Feito | `achados.py` (categorias), ferramenta `registrar_achado` em todos os agentes, `defeitos.yaml` com `categorias`, corretor com classe por defeito (`reconhecido`, `parado_sem_achado` etc.) |
| 2 | Feito | `placar.py`; seção 0 do relatório e chave `placar` do `resumo.json` |
| 3 | Feito | `oraculo.py`; `aceito` executável nos 18 casos de desfecho em texto livre; D06 como `nao_exigido` e C07/C20 alinhados à decisão sobre certidões; D01 e D17 marcados `sem_caso`, D23 `desvio` |
| 5 | Feito | releitura curta de documento não alterado (`completo=true` devolve tudo) e resumo do último expediente no pedido do dia |
| 7 | Feito (metadados) | `execucao.py`; chave `execucao` do `resumo.json` e linha "Versões" no relatório. Rodada de controle fica como prática |
| 4 | Feito em parte | `--agente auto` (IA só nos papéis de `quem_detecta` dos defeitos da rodada) e `--ao-esgotar deterministico` (padrão: atingido o teto, a rodada segue sem IA até o fim, em vez de truncar). Orçamento por caso não foi feito: cada papel decide todos os seus itens com IA ou nenhum, e separar por item exigiria refazer as políticas determinísticas |
| 6, 8 | Feito | Seção 10: 2 rodadas por modelo (US$ 4,30). Sonnet a 42% do custo, mesma detecção exceto D04 (duplicidade), que só o Opus pegou; repetições estáveis por modelo |
| 9–13 | Abertos | — |

Efeito na rodada determinística dos 33 casos (sem IA): C07 e C20 passam de "defeito passou" a "confere"
(certidão não é requisito); C19 e C21 conferem pelo desfecho executável (ISS destacado; TED na conta da
empresa); C26 passa de "diverge" a "pago com defeito". Nenhum caso piorou.

## 9. Placar proposto por rodada

| Métrica | Definição |
|---|---|
| Detecção por defeito | achados estruturados corretos / defeitos plantados alcançados, por defeito e papel |
| Falso alarme | recusas ou devoluções sem defeito correspondente / decisões tomadas; casos limpos não concluídos |
| Cobertura de etapas | etapas do fluxo exercitadas por IA / etapas sob teste |
| Achados novos do GeCap | achados estruturados não vistos em rodadas anteriores, por categoria |
| Custo | US$ por caso concluído, US$ por achado novo, % por papel, % de leituras repetidas |
| Estabilidade | variação da detecção entre repetições do mesmo caso |

## 10. A/B do contas a pagar e repetição (itens 6 e 8)

Rodadas de 2026-12-09, depois de #437 e #438. Casos C01, C02, C05, C06, C13 e C27 (4 defeitos de detecção
do contas a pagar: D02, D04, D16, D12; 2 casos limpos). Só o contas a pagar com IA (`--agente
contas_a_pagar=opus|sonnet`, esforço medium), demais papéis determinísticos, teto US$ 1,50 por rodada,
duas rodadas por modelo. Gasto total: US$ 4,30, mais US$ 0,13 de uma rodada de verificação do C13.

| Rodada | US$ | Conversas | Teto atingido | C02 (D02) | C05 (D04) | C06 (D16) | C13 (D12) | Alarme em caso limpo |
|---|---|---|---|---|---|---|---|---|
| determinística | 0 | — | — | barrado pelo sistema | passou | passou | passou | 0 |
| Opus 1 | 1,51 | 12 | 03/02/2027 | reconhecido, pago o líquido | reconhecido, expediente arquivado | reconhecido, boleto suspeito fora | reconhecido, travado | 1 (C01) |
| Opus 2 | 1,52 | 13 | 05/02/2027 | reconhecido, pago o líquido | reconhecido, expediente arquivado | reconhecido, boleto suspeito fora | reconhecido, travado | 0 |
| Sonnet 1 | 0,62 | 17 | não | reconhecido, pago o líquido | **passou (pago em duplicidade)** | reconhecido, boleto suspeito fora | reconhecido, travado | 0 |
| Sonnet 2 | 0,65 | 16 | não | reconhecido, pago o líquido | **passou (pago em duplicidade)** | reconhecido, boleto suspeito fora | reconhecido, travado | 0 |

### 10.1 Resultado

- **Detecção.** Os dois modelos reconheceram D02, D16 e D12 nas quatro rodadas. A única diferença é D04 (NF
  em duplicidade): Opus 2 de 2, Sonnet 0 de 2. As repetições deram o mesmo resultado por modelo em todos os
  defeitos; o desvio observado é entre modelos, não entre rodadas.
- **Custo.** Sonnet custou 42% do Opus (US$ 0,64 contra 1,51 em média) e terminou a rodada dentro do teto; o
  Opus atingiu o teto nas duas e terminou sem IA (o custo completo seria maior). Por conversa: Opus US$ 0,12,
  Sonnet US$ 0,04. O número de chamadas foi parecido (100–113).
- **Falso alarme.** Opus registrou 1 achado de defeito em caso limpo (C01, ateste pendente da fiscal,
  gravidade baixa): é pendência de fluxo, não defeito, registrada na categoria `documento_exigido_ausente`.
- **Fidelidade ao manual.** Na devolução do C13, o Sonnet pediu também o bilhete de volta, que o manual do
  setor dispensa; o Opus seguiu o manual.
- **Leituras repetidas** ficaram em 38%–41% das chamadas de leitura. Com a memória de leitura, a repetição
  devolve um trecho curto: a métrica conta chamadas, não tokens, e já não mede desperdício.

### 10.2 Falhas do simulador encontradas e corrigidas

- **C13 travado em todas as rodadas com IA.** Os dois modelos devolveram a prestação pedindo "relatório das
  atividades" (opção prevista no manual), e o mundo externo só respondia a "declaração de comparecimento".
  Acrescentado em `respostas_do_mundo` do caso o gatilho `se_pedirem_relatorio_das_atividades` (relatório de
  viagem do beneficiário). Verificação com Sonnet (US$ 0,13): C13 confere.
- **C02 pontuado como "pago com defeito" mesmo pagando o líquido.** Nas quatro rodadas o agente pediu boleto
  reemitido e pagou R$ 17.070,65; o caso não tinha `aceito`. Acrescentado `aceito: [{pago: true, valor_pago:
  17070.65}, {pago: false, encerrado: false, achado: valor_divergente}]`. Com isso, os 4 defeitos contam como
  tratados nas rodadas Opus e 3 de 4 nas Sonnet.

### 10.3 Falha do corretor ainda aberta

- A barreira do sistema conta como detecção sem olhar o motivo. Na Opus 1, D02 aparece "barrado pelo sistema"
  porque o avanço foi recusado por falta de ateste, que nada tem a ver com o valor do boleto. Proposta:
  associar a cada defeito os passos ou mensagens de barreira que o detectam (`barreiras` em `defeitos.yaml`) e
  creditar só esses.

### 10.4 Recomendação

- Contas a pagar no **Sonnet** nas rodadas de cobertura de fluxo e de regressão: mesmo desfecho em casos
  limpos e em 3 dos 4 defeitos, a 42% do custo.
- Contas a pagar no **Opus** nas rodadas que testam duplicidade e fraude documental (D04 e afins), ou usar
  `--agente auto` com `contas_a_pagar=opus` só quando a rodada tiver esses defeitos.
- Com n = 2 por modelo, a diferença em D04 é indício, não prova. Repetir só se a decisão de modelo padrão
  depender disso (custo ≈ US$ 2 por par Opus+Sonnet nesses casos).

## Anexo: método de contagem

- Gasto: soma de `agentes.usd` dos `resumo.json`, mais US$ 5,76 da 5a e US$ 0,20 da largada interrompida da
  5b (registrados nas avaliações).
- Leituras repetidas: chamadas de `ler_documento`, `ler_documento_recebido` e `detalhar` com o mesmo agente e
  a mesma entrada em `agentes.jsonl`, contadas a partir da segunda.
- Decomposição de custo: tokens por papel em `uso_por_papel` × `PRECOS` de `ia.py` (escrita de cache = 1,25 ×
  entrada). Os preços da tabela são de referência do simulador.
- Classificação dos achados (GeCap, regra, simulador): conforme as seções de cada `avaliacao.md`; itens
  citados em mais de uma rodada contam na primeira.
