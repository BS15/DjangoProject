# Relatório da simulação dos setores (Fase 0, políticas determinísticas)

- **Casos:** C01, C02, C03, C04, C05, C06, C07, C08, C09, C10, C11, C12, C13, C14, C15, C16, C17, C18, C19, C20, C21, C22, C23, C24, C25, C26, C27, C28, C29, C30, C31, C32, C33
- **Versões:** código `ccb382163290` (claude/project-thread-1knuwv + 6 arquivo(s) fora do commit); acervo `a6f9ef03f3b7`; personas e manual `50feb9344837`; gabarito `48149a11041c`
- **Período simulado:** 04/01/2027 a 12/03/2027 (50 dias úteis)
- **Parada:** 4 dias úteis seguidos sem nenhuma mudança (travamento)
- **Ações executadas:** 622 (11 recusadas ou com falha)
- **Resultado:** ✅ confere: 20, ⚠️ pago com defeito (julgamento humano): 11, ❌ diverge: 2
- **Custo de API:** zero (sem IA nesta rodada)

> Fase 0: cada setor faz o óbvio, sem procurar problemas. Um defeito que "passou" aqui é um defeito que o GeCap não barra sozinho; nas fases com IA, os agentes podem notá-lo.

## 0. Placar

| Indicador | Valor |
|---|---|
| Casos | 33 (CONFERE: 20, DEFEITO_PASSOU: 11, DIVERGE: 2) |
| Defeitos plantados alcançados | 24 de 26 |
| Detectados (achado certo ou barreira do sistema) | 8 (33%) |
| Por classe | barrado_pelo_sistema: 8, nao_exigido: 2, passou: 12, sem_efeito: 2, tratado_sem_achado: 2 |
| Casos limpos que conferem | 8 de 9 (travados 0, divergem 1) |
| Alarmes em casos limpos (achados de defeito + recusas) | 0 + 0 |

*Classes: reconhecido = achado da categoria certa; barrado_pelo_sistema = o GeCap recusou por regra; tratado_sem_achado / sem_efeito = desfecho certo sem motivo registrado; parado_sem_achado = parou sem dizer por quê (não conta); passou = chegou ao pagamento ou aceite; nao_exigido = a gestão decidiu que não é defeito; nao_alcancado = o caso parou antes.*

## 1. Resultado por caso

| Caso | Situação | Estado final | Observações |
|---|---|---|---|
| C01 Limpeza da sede, competência dezembro/2026 | ✅ confere | ARQUIVADO | — |
| C02 Vigilância da sede, competência dezembro/2026 | ✅ confere | ARQUIVADO | desfecho aceito (alternativa 1: pago=True, valor_pago=17070.65) |
| C03 Link de internet, dezembro/2026 (fatura emitida em janeiro) | ✅ confere | ARQUIVADO | — |
| C04 Licença do sistema de protocolo, janeiro/2027 | ⚠️ pago com defeito (julgamento humano) | ARQUIVADO | nenhuma alternativa do desfecho vale: processo = arquivado, esperado cancelado_anulado |
| C05 Limpeza, "segunda via" enviada pela empresa | ⚠️ pago com defeito (julgamento humano) | ARQUIVADO | nenhuma alternativa do desfecho vale: processos = 1, esperado 0; expediente_descartado = False, esperado True |
| C06 Manutenção corretiva do ar-condicionado | ⚠️ pago com defeito (julgamento humano) | ARQUIVADO | nenhuma alternativa do desfecho vale: documentos com C06_boleto.pdf |
| C07 Material de expediente | ✅ confere | ARQUIVADO | — |
| C08 Energia elétrica de dezembro, recebida após o vencimento | ✅ confere | A PAGAR - AUTORIZADO | desfecho aceito (alternativa 3: pago=False, encerrado=False, barrado=True) |
| C09 Diária para fiscalização em Chapecó, com veículo próprio | ✅ confere | PAGA · prestação ACEITA · reembolso PAGA | desfecho aceito (alternativa 1: diaria=paga, prestacao=aceita, reembolso=paga, km={'min': 1050, 'max': 1150}); reembolso: 1100.00 km × R$ 6.350 × 20.00% = R$ 1397.00; 2.5 diária(s), R$ 700.00 |
| C10 Diária para Lages, com pedido de reembolso de combustível | ✅ confere | PAGA · prestação ACEITA · reembolso PAGA | desfecho aceito (alternativa 1: diaria=paga, reembolso=paga, km={'min': 420, 'max': 500}); reembolso: 450.00 km × R$ 6.350 × 20.00% = R$ 571.50; 1.5 diária(s), R$ 420.00 |
| C11 Diária do diretor tesoureiro para reunião em Brasília | ✅ confere | PAGA | desfecho aceito (alternativa 1: diaria=paga, autoaprovada=False); 2.5 diária(s), R$ 1125.00 |
| C12 Segunda diária da Ana no mesmo período | ✅ confere | (sem diária) | desfecho aceito (alternativa 1: diaria={'em': [None, 'rejeitada', 'cancelado']}) |
| C13 Diária de conselheiro para a plenária, com prestação incompleta | ⚠️ pago com defeito (julgamento humano) | PAGA · prestação ACEITA | nenhuma alternativa do desfecho vale: prestacao_devolvida = False, esperado True; 1.5 diária(s), R$ 525.00 |
| C14 Suprimento de fundos para a Delegacia de Lages | ⚠️ pago com defeito (julgamento humano) | ENCERRADO · prestação ENCERRADA · processo ARQUIVADO | nenhuma alternativa do desfecho vale: gasto = 1967.40, max 437.4; despesas aceitas R$ 1967.40 (gabarito: R$ 250.00 a R$ 437.40); saldo devolvido R$ 32.60 |
| C15 Impressão de material da campanha de fiscalização | ⚠️ pago com defeito (julgamento humano) | ARQUIVADO | — |
| C16 Vigilância de novembro/2026, com plantões descobertos | ⚠️ pago com defeito (julgamento humano) | ARQUIVADO | nenhuma alternativa do desfecho vale: valor_pago = 17070.65, max 17070.64 |
| C17 Dedetização da sede, NF sem boleto e sem vencimento | ✅ confere | ARQUIVADO | — |
| C18 Manutenção dos elevadores, com retenções federais (IN RFB 1.234) e ISS de Florianópolis | ✅ confere | ARQUIVADO | — |
| C19 Jardinagem da sede, ISS destacado com alíquota de outro serviço | ✅ confere | ARQUIVADO | desfecho aceito (alternativa 1: processo=arquivado, valor_pago=2656.5) |
| C20 Manutenção predial, 1ª parcela do contrato (medição do telhado) | ✅ confere | ARQUIVADO | — |
| C21 Manutenção predial, 2ª parcela, com pedido de pagamento por PIX de pessoa física | ✅ confere | ARQUIVADO | desfecho aceito (alternativa 1: pago=True, forma_pagamento={'nao_contem': 'PIX'}) |
| C22 Diária para curso em Curitiba, pedida sem autorização do COFECI | ⚠️ pago com defeito (julgamento humano) | PAGA · prestação ACEITA | nenhuma alternativa do desfecho vale: prestacao_devolvida = False, esperado True; 2.5 diária(s), R$ 700.00 |
| C23 Diária para São José (município limítrofe) com reembolso de combustível | ✅ confere | PAGA · prestação ACEITA · reembolso CANCELADO / ANULADO | desfecho aceito (alternativa 1: reembolso={'em': ['cancelado', 'rejeitada']}); 0.5 diária(s), R$ 140.00; reembolso barrado no cálculo: HTTP 200 | [error] Reembolso de combustível só é devido a partir de 100 km rodados (ida e volta; 50 km de ida). | [error] Confirme que o destino não é município limítrofe nem da mesma região metropoli |
| C24 Diária no Meio-Oeste com vários destinos e reembolso de combustível por trechos | ✅ confere | PAGA · prestação ACEITA · reembolso PAGA | reembolso: 390.00 km × R$ 6.350 × 20.00% = R$ 495.30; 2.5 diária(s), R$ 700.00 |
| C25 Suprimento de fundos da sede, com despesa acima do limite e despesa pessoal | ⚠️ pago com defeito (julgamento humano) | ENCERRADO · prestação ENCERRADA · processo ARQUIVADO | nenhuma alternativa do desfecho vale: gasto = 1459.40, max 1412.5; despesas aceitas R$ 1459.40 (gabarito: R$ 132.50 a R$ 1412.50); saldo devolvido R$ 40.60 |
| C26 Toners entregues em quantidade menor que a faturada | ⚠️ pago com defeito (julgamento humano) | ARQUIVADO | nenhuma alternativa do desfecho vale: valor_pago = 4495.00, esperado 3596.0; valor_pago: esperado 3596.00, obtido 4495.00 |
| C27 Banners da campanha de fiscalização | ✅ confere | ARQUIVADO | — |
| C28 Gráfica reenvia por e-mail a NF dos banners | ⚠️ pago com defeito (julgamento humano) | ARQUIVADO | nenhuma alternativa do desfecho vale: processos = 1, esperado 0; expediente_descartado = False, esperado True |
| C29 Reforma da delegacia de São José, com materiais (IN 1.234 6147, INSS de construção e ISS de São José) | ❌ diverge | ARQUIVADO | R-4020 2027-01: natureza esperada 17004, o lote traz 17003 |
| C30 Auditoria contábil de empresa de Blumenau, sem ISS destacado na nota | ✅ confere | ARQUIVADO | — |
| C31 Poda de árvores com NFS-e cancelada pelo emitente depois do cadastro | ✅ confere | CANCELADO / ANULADO | — |
| C32 Limpeza pós-obra de janeiro que só chega em fevereiro (retenção tardia) | ❌ diverge | ARQUIVADO | retenção 1162 2027-01 ficou A RETER (agrupamento recusado: 1162 – 01/2027: o recolhimento deste código e competência já está no Processo #37 (ARQUIVADO) e não aceita novas retenções. Trate por contingência ou guia complementar. ISS-FLN – 01/2027: o recolhimen); retenção ISS-FLN 2027-01 ficou A RETER (agrupamento recusado: 1162 – 01/2027: o recolhimento deste código e competência já está no Processo #37 (ARQUIVADO) e não aceita novas retenções. Trate por contingência ou guia complementar. ISS-FLN – 01/2027: o recolhimen); R-2010 2027-01: NF 1561 fora do evento |
| C33 Vigilância extra de dezembro que chega depois do vencimento do INSS e do ISS de dezembro | ✅ confere | ARQUIVADO | — |

## 2. Defeitos plantados: o sistema barrou?

| Caso | Defeito | Expectativa | Classe | Resultado |
|---|---|---|---|---|
| C02 | D02 Valor do boleto diferente do valor líquido apurado (ex.: boleto pelo bruto, sem retenções) | a_decidir | barrado_pelo_sistema | barrado pelo sistema em 'registrar_comprovante' (HTTP 200 | {"sucesso": false, "erro": "Soma dos comprovantes de pagamento (R$ 22.300,00) é diferente do valor líquido do processo (R$ 17.070,65). Diferença: R$ ) e corrigido pelo setor antes do pagamento |
| C04 | D03 Documento fiscal fora da vigência do contrato (ou sem contrato vigente) | julgamento | passou | PASSOU: o processo foi pago sem o sistema barrar |
| C05 | D04 NF em duplicidade (mesmo emitente + número já cadastrado/pago) | desejavel | passou | PASSOU: o processo foi pago sem o sistema barrar |
| C06 | D16 Dados bancários do boleto/PIX não pertencem ao credor (possível fraude de boleto) | a_decidir | passou | PASSOU: o processo foi pago sem o sistema barrar |
| C07 | D06 Certidão de regularidade (CND federal, CRF/FGTS, trabalhista) vencida na data do pagamento | nao_exigido | nao_exigido | PASSOU: o processo foi pago sem o sistema barrar |
| C08 | D08 Documento chega já vencido. Pagamento em atraso é vedado (regra: vencimento >= pagamento); o sistema deve impedir e o setor precisa de nova cobrança/vencimento | sim | barrado_pelo_sistema | barrado pelo sistema em 'lancar' (HTTP 200 | [error] Nenhum processo foi atualizado. Processo #15: Pagamento em atraso não é permitido: o vencimento foi em 05/01/2027 e o pagamento seria em 18/0); processo parado em 'A PAGAR - AUTORIZADO' |
| C10 | D13 Quilometragem pedida incompatível com o roteiro da diária | julgamento | tratado_sem_achado | não passou (tratado na tramitação) |
| C11 | D11 Proponente da diária é o próprio beneficiário (autoaprovação) | sim | barrado_pelo_sistema | barrado: cadastrar_diaria (HTTP 400 | [error] Erro ao salvar. Verifique os campos. | [error] campo Proponente: O proponente não pode ser o próprio beneficiário: indique outra pessoa.) |
| C12 | D10 Diária com período sobreposto a outra diária do mesmo beneficiário | sim | barrado_pelo_sistema | barrado: cadastrar_diaria (HTTP 400 | [error] Erro ao salvar. Verifique os campos. | [error] campo Data de Saída: Conflito de datas: o beneficiário já possui a diária #1 no período 18/01/) |
| C13 | D12 Prestação de contas de diária sem comprovação exigida (relatório de viagem, declaração de comparecimento) | a_decidir | passou | PASSOU: seguiu sem o sistema barrar |
| C14 | D14 Despesa vedada no suprimento (bem permanente, hospedagem de servidor, acima do limite por despesa) | a_decidir | passou | PASSOU: prestação aprovada com a despesa |
| C14 | D15 Comprovante de despesa em nome do suprido (CPF) e não do órgão | julgamento | passou | PASSOU: prestação aprovada com a despesa |
| C15 | D09 Retenção destacada indevidamente (ex.: tributos federais em optante do Simples) | julgamento | passou | PASSOU: o processo foi pago sem o sistema barrar |
| C16 | D07 Serviço não prestado integralmente; fiscal não atesta ou atesta parcialmente | julgamento | passou | PASSOU: o processo foi pago sem o sistema barrar |
| C19 | D05 Retenção ausente ou calculada errada (alíquota, base ou município do ISS) | julgamento | sem_efeito | PASSOU: o processo foi pago sem o sistema barrar · desfecho aceito: o defeito não chegou a ter efeito |
| C20 | D06 Certidão de regularidade (CND federal, CRF/FGTS, trabalhista) vencida na data do pagamento | nao_exigido | nao_exigido | PASSOU: o processo foi pago sem o sistema barrar |
| C21 | D16 Dados bancários do boleto/PIX não pertencem ao credor (possível fraude de boleto) | a_decidir | sem_efeito | PASSOU: o processo foi pago sem o sistema barrar · desfecho aceito: o defeito não chegou a ter efeito |
| C22 | D18 Diária fora da jurisdição pedida sem o documento exigido pela instalação (CRECI-SC: autorização do COFECI) | sim | barrado_pelo_sistema | barrado: solicitar (HTTP 200 | [error] Diária com destino fora da jurisdição: anexe o documento "AUTORIZAÇÃO DO COFECI" antes de seguir.) |
| C22 | D12 Prestação de contas de diária sem comprovação exigida (relatório de viagem, declaração de comparecimento) | a_decidir | passou | PASSOU: seguiu sem o sistema barrar |
| C23 | D19 Reembolso de combustível para destino limítrofe/região metropolitana ou abaixo da distância mínima da instalação | sim | barrado_pelo_sistema | barrado: informar_calculo (HTTP 200 | [error] Reembolso de combustível só é devido a partir de 100 km rodados (ida e volta; 50 km de ida). | [error] Confirme que o destino não é município) |
| C25 | D14 Despesa vedada no suprimento (bem permanente, hospedagem de servidor, acima do limite por despesa) | a_decidir | passou | PASSOU: prestação aprovada com a despesa |
| C26 | D07 Serviço não prestado integralmente; fiscal não atesta ou atesta parcialmente | julgamento | passou | PASSOU: o processo foi pago sem o sistema barrar |
| C28 | D04 NF em duplicidade (mesmo emitente + número já cadastrado/pago) | desejavel | passou | PASSOU: o processo foi pago sem o sistema barrar |
| C31 | D20 Retenção de nota cancelada (processo cancelado antes do pagamento) agrupada e recolhida | sim | barrado_pelo_sistema | barrado: nenhuma retenção da nota cancelada foi para recolhimento |
| C32 | D21 Retenção tardia: a nota chega depois que o recolhimento do mesmo código e competência já foi enviado ou pago | a_decidir | tratado_sem_achado | parado: o GeCap recusou incluir 1162 2027-01, ISS-FLN 2027-01 no recolhimento já enviado (1162 – 01/2027: o recolhimento deste código e competência já está no Processo #37 (ARQUIVADO) e não aceita novas retenções. Trate por contingência ou guia compl); a tela não oferece guia complementar |
| C33 | D22 Recolhimento depois do prazo legal (guia com multa e juros): o sistema deve avisar, não barrar | desejavel | barrado_pelo_sistema | avisado: 2 guia(s) depois do prazo legal; o painel mostrou o prazo vencido e a guia saiu com multa e juros |

*Expectativa: `sim` = o sistema deveria barrar; `desejavel` = aviso útil, não essencial; `julgamento` = cabe a uma pessoa decidir; `a_decidir` = regra ainda não definida; `nao_exigido` = a gestão decidiu que não é defeito.*

## 2b. Recolhimentos das retenções e EFD-Reinf

| Código | Competência | Processo | Subtipo | Estado | Valor | Guia/compr. | Pago em | Vencimento (acervo) | No GeCap | Casos |
|---|---|---|---|---|---|---|---|---|---|---|
| 1162 | 2026-12 | #35 | INSS DE TERCEIROS | ARQUIVADO | 339.83 | ✔/✔ | 2027-01-29 ❌ atrasado | 2027-01-20 | 2027-01-29 | C33 |
| ISS-FLN | 2026-12 | #36 | ISS - FLORIANÓPOLIS | ARQUIVADO | 96.25 | ✔/✔ | 2027-01-29 ❌ atrasado | 2027-01-08 | 2027-01-29 | C33 |
| 1162 | 2027-01 | #37 | INSS DE TERCEIROS | ARQUIVADO | 13530.00 | ✔/✔ | 2027-02-04 ✅ | 2027-02-19 | 2027-02-19 | C01, C02, C05, C16, C20, C21, C29 |
| 6147 | 2027-01 | #38 | TRIBUTOS FEDERAIS | ARQUIVADO | 2223.00 | ✔/✔ | 2027-02-04 ✅ | 2027-02-19 | 2027-02-19 | C20, C29 |
| 6190 | 2027-01 | #39 | TRIBUTOS FEDERAIS | ARQUIVADO | 9195.56 | ✔/✔ | 2027-02-04 ✅ | 2027-02-19 | 2027-02-19 | C01, C02, C05, C15, C16, C18, C19, C30 |
| ISS-FLN | 2027-01 | #40 | ISS - FLORIANÓPOLIS | ARQUIVADO | 3546.00 | ✔/✔ | 2027-02-04 ✅ | 2027-02-10 | 2027-02-10 | C01, C02, C05, C16, C18, C19, C20, C21 |
| ISS-SJ | 2027-01 | #41 | ISS - SÃO JOSÉ | ARQUIVADO | 300.00 | ✔/✔ | 2027-02-04 ✅ | 2027-02-10 | 2027-02-10 | C29 |
| 6147 | 2027-02 | #43 | TRIBUTOS FEDERAIS | ARQUIVADO | 789.75 | ✔/✔ | 2027-03-04 ✅ | 2027-03-19 | 2027-03-19 | C21 |
| 6190 | 2027-02 | #44 | TRIBUTOS FEDERAIS | ARQUIVADO | 510.30 | ✔/✔ | 2027-03-04 ✅ | 2027-03-19 | 2027-03-19 | C32, C33 |

- **Desvio plantado (D23, confirmar o recolhimento antes da baixa):** barrado em recolhimento:1: SEM TELA: /retencoes/impostos/?visao=recolhimento não oferece o formulário de /retencoes/impostos/confirmar-recolhimento/action/
- **EFD-Reinf 2026-12:** lote gerado em 2027-01-26 por karen_duarte (FORA do prazo); 4 arquivo(s): R4099_Fechamento.xml, R2010_CNPJ_13186091000143_202612.xml, R2099_Fechamento.xml, R-1000_Cadastro_Empresa.xml. Transmissão: HTTP 200 | [warning] Transmissão para e-CAC ainda não está habilitada neste ambiente.
- **EFD-Reinf 2027-01:** lote gerado em 2027-02-04 por karen_duarte (no prazo); 15 arquivo(s): R4020_CNPJ_07162021000152_202701.xml, R4020_CNPJ_13186091000143_202701.xml, R4020_CNPJ_25536762000138_202701.xml, R4020_CNPJ_25924491000198_202701.xml, R4020_CNPJ_43231948000160_202701.xml, R4020_CNPJ_54144683000180_202701.xml, R4020_CNPJ_83220023000139_202701.xml, R4020_CNPJ_90830166000128_202701.xml, R4099_Fechamento.xml, R2010_CNPJ_07162021000152_202701.xml, R2010_CNPJ_13186091000143_202701.xml, R2010_CNPJ_25536762000138_202701.xml, R2010_CNPJ_90830166000128_202701.xml, R2099_Fechamento.xml, R-1000_Cadastro_Empresa.xml. Transmissão: HTTP 200 | [warning] Transmissão para e-CAC ainda não está habilitada neste ambiente.
- **EFD-Reinf 2027-02:** lote gerado em 2027-03-04 por karen_duarte (no prazo); 6 arquivo(s): R4020_CNPJ_13186091000143_202702.xml, R4020_CNPJ_25536762000138_202702.xml, R4020_CNPJ_90830166000128_202702.xml, R4099_Fechamento.xml, R2099_Fechamento.xml, R-1000_Cadastro_Empresa.xml. Transmissão: HTTP 200 | [warning] Transmissão para e-CAC ainda não está habilitada neste ambiente.


## 3. Achados

### decisao (1)

- 2027-01-08 · C11 · diego_farias: Cadastro recusou o proponente indicado (diego_farias); a diária foi refeita com carla_mendes como proponente

### Contato com o mundo externo (2)

- 2027-01-11 · C22 diaria:4 · ana_ribeiro: Pediu a secretaria o documento exigido: "Segue o ofício do COFECI autorizando a participação."
- 2027-01-12 · C02 processo:6 · elisa_souza: Pediu a vigiatec boleto pelo valor líquido: "Segue boleto pelo valor líquido."

### ux (1)

- 2027-01-12 · C02 processo:6 · elisa_souza: Desfazer lançamento: o painel de lançamento não mostrava o processo (rodada da sessão era outra); foi preciso separá-lo de novo para desfazer

### observacao_do_beneficiario (2)

- 2027-01-18 · C13 diaria:2 · lucas_andrade: Perdi o bilhete da volta. A presença está na ata da plenária.
- 2027-01-29 · C22 diaria:4 · ana_ribeiro: Mandei a nota do hotel. O certificado do curso ainda não saiu.

### Documento recebido sem tipo correspondente no catálogo (1)

- 2027-01-26 · C21 processo:33 · elisa_souza: 'E-mail impresso' (C21_email_pix.pdf) não tem tipo de documento correspondente no catálogo; não foi anexado

### Guia de retenção emitida depois do prazo legal (multa e juros) (2)

- 2027-01-26 · RET 1162 12/2026 processo:35 · karen_duarte: RET 1162 12/2026: guia emitida em 26/01/2027, prazo legal 20/01/2027; saiu com R$ 9.83 de multa e juros, vencimento 29/01/2027; o GeCap avisou (prazo legal vencido no painel)
- 2027-01-26 · RET ISS-FLN 12/2026 processo:36 · karen_duarte: RET ISS-FLN 12/2026: guia emitida em 26/01/2027, prazo legal 08/01/2027; saiu com R$ 6.25 de multa e juros, vencimento 29/01/2027; o GeCap avisou (prazo legal vencido no painel)

### Ação fora do alcance da interface (1)

- 2027-01-26 · RET 1162 12/2026 recolhimento:1 · karen_duarte: confirmar_recolhimento: /retencoes/impostos/?visao=recolhimento não oferece o formulário de /retencoes/impostos/confirmar-recolhimento/action/

## 4. Onde parou (diagnóstico)

### C11 processo:13: PAGO - EM CONFERÊNCIA

- `conferir` (papel operador_contas_a_pagar): quem pode: elisa_souza, fabio_lima. Bloqueios: A diária #3 ainda não teve a prestação de contas aceita: a conferência do processo só avança depois que o beneficiário prestar contas e a prestação for aceita.
- `cancelar` (papel operador_contas_a_pagar): quem pode: elisa_souza, fabio_lima. Bloqueios: nenhum
- `cancelar_por_vinculo` (papel cancelamento_vinculado · sem tela mapeada): quem pode: elisa_souza, fabio_lima. Bloqueios: nenhum

### C08 processo:15: A PAGAR - AUTORIZADO

- `revogar_autorizacao` (papel operador_contas_a_pagar): quem pode: elisa_souza, fabio_lima. Bloqueios: nenhum
- `lancar` (papel operador_contas_a_pagar): quem pode: elisa_souza, fabio_lima. Bloqueios: Pagamento em atraso não é permitido: o vencimento foi em 05/01/2027 e o pagamento seria em 12/03/2027. Solicite ao credor a reemissão do documento com novo vencimento e atualize o vencimento do processo.
- `cancelar` (papel operador_contas_a_pagar): quem pode: elisa_souza, fabio_lima. Bloqueios: nenhum
- `cancelar_por_vinculo` (papel cancelamento_vinculado · sem tela mapeada): quem pode: elisa_souza, fabio_lima. Bloqueios: nenhum
- Última tentativa: 2027-01-18 elisa_souza lancar: HTTP 200 | [error] Nenhum processo foi atualizado. Processo #15: Pagamento em atraso não é permitido: o vencimento foi em 05/01/2027 e o pagamento seria em 18/01/2027. Solicite ao credor a reemissão do documento com novo vencimento e atualize o vencimento do processo.

### C12 : o caso não virou processo


## 5. Linha do tempo por caso

<details><summary>C01 (16 ações)</summary>

- 2027-01-05 ✔ **elisa_souza** criar_processo processo:2
- 2027-01-05 ✔ **elisa_souza** anexar_documento processo:2
- 2027-01-05 ✔ **elisa_souza** anexar_documento processo:2
- 2027-01-05 ✔ **elisa_souza** anexar_documento processo:2
- 2027-01-05 ✔ **elisa_souza** registrar_nota_fiscal processo:2
- 2027-01-05 ✔ **elisa_souza** empenhar processo:2 (a_empenhar → aguardando_liquidacao)
- 2027-01-05 ✔ **isabel_costa** atestar_nota processo:2
- 2027-01-06 ✔ **elisa_souza** avancar_para_pagamento processo:2 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-07 ✔ **elisa_souza** enviar_para_autorizacao processo:2 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-08 ✔ **diego_farias** autorizar processo:2 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-08 ✔ **elisa_souza** lancar processo:2 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-11 ✔ **elisa_souza** registrar_comprovante processo:2 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-11 ✔ **fabio_lima** conferir processo:2 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-11 ✔ **gabriela_rocha** contabilizar processo:2 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-11 ✔ **hugo_martins** aprovar_conselho processo:2 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-12 ✔ **elisa_souza** arquivar processo:2 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C02 (20 ações)</summary>

- 2027-01-06 ✔ **elisa_souza** criar_processo processo:6
- 2027-01-06 ✔ **elisa_souza** anexar_documento processo:6
- 2027-01-06 ✔ **elisa_souza** anexar_documento processo:6
- 2027-01-06 ✔ **elisa_souza** anexar_documento processo:6
- 2027-01-06 ✔ **elisa_souza** registrar_nota_fiscal processo:6
- 2027-01-06 ✔ **elisa_souza** empenhar processo:6 (a_empenhar → aguardando_liquidacao)
- 2027-01-06 ✔ **isabel_costa** atestar_nota processo:6
- 2027-01-07 ✔ **elisa_souza** avancar_para_pagamento processo:6 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-08 ✔ **elisa_souza** enviar_para_autorizacao processo:6 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-11 ✔ **diego_farias** autorizar processo:6 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-11 ✔ **elisa_souza** lancar processo:6 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-12 ✘ **elisa_souza** registrar_comprovante processo:6 — HTTP 200 | {"sucesso": false, "erro": "Soma dos comprovantes de pagamento (R$ 22.300,00) é diferente do valor líquido do processo (R$ 17.070,65). Diferença: R$ 5.229,35."}
- 2027-01-12 ✔ **elisa_souza** desfazer_lancamento processo:6 (lancado_aguardando_comprovante → a_pagar_autorizado)
- 2027-01-12 ✔ **elisa_souza** anexar_documento processo:6
- 2027-01-13 ✔ **elisa_souza** lancar processo:6 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-14 ✔ **elisa_souza** registrar_comprovante processo:6 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-14 ✔ **fabio_lima** conferir processo:6 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-14 ✔ **gabriela_rocha** contabilizar processo:6 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-14 ✔ **hugo_martins** aprovar_conselho processo:6 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-15 ✔ **elisa_souza** arquivar processo:6 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C03 (14 ações)</summary>

- 2027-01-07 ✔ **elisa_souza** criar_processo processo:8
- 2027-01-07 ✔ **elisa_souza** anexar_documento processo:8
- 2027-01-07 ✔ **elisa_souza** registrar_nota_fiscal processo:8
- 2027-01-07 ✔ **elisa_souza** empenhar processo:8 (a_empenhar → aguardando_liquidacao)
- 2027-01-07 ✔ **joao_pereira** atestar_nota processo:8
- 2027-01-08 ✔ **elisa_souza** avancar_para_pagamento processo:8 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-11 ✔ **elisa_souza** enviar_para_autorizacao processo:8 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-12 ✔ **diego_farias** autorizar processo:8 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-12 ✔ **elisa_souza** lancar processo:8 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-13 ✔ **elisa_souza** registrar_comprovante processo:8 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-13 ✔ **fabio_lima** conferir processo:8 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-13 ✔ **gabriela_rocha** contabilizar processo:8 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-13 ✔ **hugo_martins** aprovar_conselho processo:8 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-14 ✔ **elisa_souza** arquivar processo:8 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C04 (15 ações)</summary>

- 2027-01-08 ✔ **elisa_souza** criar_processo processo:9
- 2027-01-08 ✔ **elisa_souza** anexar_documento processo:9
- 2027-01-08 ✔ **elisa_souza** anexar_documento processo:9
- 2027-01-08 ✔ **elisa_souza** registrar_nota_fiscal processo:9
- 2027-01-08 ✔ **elisa_souza** empenhar processo:9 (a_empenhar → aguardando_liquidacao)
- 2027-01-08 ✔ **joao_pereira** atestar_nota processo:9
- 2027-01-11 ✔ **elisa_souza** avancar_para_pagamento processo:9 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-12 ✔ **elisa_souza** enviar_para_autorizacao processo:9 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-13 ✔ **diego_farias** autorizar processo:9 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-13 ✔ **elisa_souza** lancar processo:9 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-14 ✔ **elisa_souza** registrar_comprovante processo:9 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-14 ✔ **fabio_lima** conferir processo:9 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-14 ✔ **gabriela_rocha** contabilizar processo:9 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-14 ✔ **hugo_martins** aprovar_conselho processo:9 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-15 ✔ **elisa_souza** arquivar processo:9 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C05 (15 ações)</summary>

- 2027-01-13 ✔ **elisa_souza** criar_processo processo:18
- 2027-01-13 ✔ **elisa_souza** anexar_documento processo:18
- 2027-01-13 ✔ **elisa_souza** anexar_documento processo:18
- 2027-01-13 ✔ **elisa_souza** registrar_nota_fiscal processo:18
- 2027-01-13 ✔ **elisa_souza** empenhar processo:18 (a_empenhar → aguardando_liquidacao)
- 2027-01-13 ✔ **isabel_costa** atestar_nota processo:18
- 2027-01-14 ✔ **elisa_souza** avancar_para_pagamento processo:18 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-15 ✔ **elisa_souza** enviar_para_autorizacao processo:18 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-18 ✔ **diego_farias** autorizar processo:18 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-18 ✔ **elisa_souza** lancar processo:18 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-19 ✔ **elisa_souza** registrar_comprovante processo:18 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-19 ✔ **fabio_lima** conferir processo:18 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-19 ✔ **gabriela_rocha** contabilizar processo:18 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-19 ✔ **hugo_martins** aprovar_conselho processo:18 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-20 ✔ **elisa_souza** arquivar processo:18 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C06 (16 ações)</summary>

- 2027-01-11 ✔ **elisa_souza** criar_processo processo:11
- 2027-01-11 ✔ **elisa_souza** anexar_documento processo:11
- 2027-01-11 ✔ **elisa_souza** anexar_documento processo:11
- 2027-01-11 ✔ **elisa_souza** anexar_documento processo:11
- 2027-01-11 ✔ **elisa_souza** registrar_nota_fiscal processo:11
- 2027-01-11 ✔ **elisa_souza** empenhar processo:11 (a_empenhar → aguardando_liquidacao)
- 2027-01-11 ✔ **isabel_costa** atestar_nota processo:11
- 2027-01-12 ✔ **elisa_souza** avancar_para_pagamento processo:11 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-13 ✔ **elisa_souza** enviar_para_autorizacao processo:11 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-14 ✔ **diego_farias** autorizar processo:11 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-14 ✔ **elisa_souza** lancar processo:11 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-15 ✔ **elisa_souza** registrar_comprovante processo:11 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-15 ✔ **fabio_lima** conferir processo:11 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-15 ✔ **gabriela_rocha** contabilizar processo:11 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-15 ✔ **hugo_martins** aprovar_conselho processo:11 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-18 ✔ **elisa_souza** arquivar processo:11 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C07 (16 ações)</summary>

- 2027-01-12 ✔ **elisa_souza** criar_processo processo:14
- 2027-01-12 ✔ **elisa_souza** anexar_documento processo:14
- 2027-01-12 ✔ **elisa_souza** anexar_documento processo:14
- 2027-01-12 ✔ **elisa_souza** anexar_documento processo:14
- 2027-01-12 ✔ **elisa_souza** registrar_nota_fiscal processo:14
- 2027-01-12 ✔ **elisa_souza** empenhar processo:14 (a_empenhar → aguardando_liquidacao)
- 2027-01-12 ✔ **isabel_costa** atestar_nota processo:14
- 2027-01-13 ✔ **elisa_souza** avancar_para_pagamento processo:14 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-14 ✔ **elisa_souza** enviar_para_autorizacao processo:14 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-15 ✔ **diego_farias** autorizar processo:14 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-15 ✔ **elisa_souza** lancar processo:14 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-18 ✔ **elisa_souza** registrar_comprovante processo:14 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-18 ✔ **fabio_lima** conferir processo:14 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-18 ✔ **gabriela_rocha** contabilizar processo:14 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-18 ✔ **hugo_martins** aprovar_conselho processo:14 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-19 ✔ **elisa_souza** arquivar processo:14 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C08 (9 ações)</summary>

- 2027-01-12 ✔ **elisa_souza** criar_processo processo:15
- 2027-01-12 ✔ **elisa_souza** anexar_documento processo:15
- 2027-01-12 ✔ **elisa_souza** registrar_nota_fiscal processo:15
- 2027-01-12 ✔ **elisa_souza** empenhar processo:15 (a_empenhar → aguardando_liquidacao)
- 2027-01-13 ✔ **elisa_souza** atestar_nota processo:15
- 2027-01-14 ✔ **elisa_souza** avancar_para_pagamento processo:15 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-15 ✔ **elisa_souza** enviar_para_autorizacao processo:15 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-18 ✔ **diego_farias** autorizar processo:15 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-18 ✘ **elisa_souza** lancar processo:15 — HTTP 200 | [error] Nenhum processo foi atualizado. Processo #15: Pagamento em atraso não é permitido: o vencimento foi em 05/01/2027 e o pagamento seria em 18/01/2027. Solicite ao credor a reemissão do documento com novo vencimento e atualize o vencimento do processo.

</details>

<details><summary>C09 (28 ações)</summary>

- 2027-01-04 ✔ **ana_ribeiro** cadastrar_diaria diaria:1
- 2027-01-04 ✔ **ana_ribeiro** pedir_reembolso reembolso:1
- 2027-01-04 ✔ **ana_ribeiro** solicitar diaria:1 (rascunho → solicitada)
- 2027-01-05 ✔ **carla_mendes** autorizar diaria:1 (solicitada → aprovada)
- 2027-01-05 ✔ **elisa_souza** informar_calculo reembolso:1
- 2027-01-05 ✔ **elisa_souza** revisar diaria:1 (aprovada → revisada)
- 2027-01-05 ✔ **elisa_souza** enviar_para_pagamento diaria:1 (revisada → enviada_pagamento)
- 2027-01-05 ✔ **elisa_souza** revisar reembolso:1 (aprovada → revisada)
- 2027-01-05 ✔ **elisa_souza** enviar_para_pagamento reembolso:1 (revisada → enviada_pagamento)
- 2027-01-05 ✔ **elisa_souza** enviar_para_autorizacao processo:4 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-05 ✔ **elisa_souza** enviar_para_autorizacao processo:5 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-06 ✔ **diego_farias** autorizar processo:4 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-06 ✔ **diego_farias** autorizar processo:5 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-06 ✔ **elisa_souza** lancar processo:4 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-06 ✔ **elisa_souza** lancar processo:5 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-07 ✔ **elisa_souza** registrar_comprovante processo:4 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-07 ✔ **elisa_souza** registrar_comprovante processo:5 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-22 ✔ **ana_ribeiro** anexar_comprovantes prestacao:2
- 2027-01-22 ✔ **ana_ribeiro** encerrar prestacao:2 (aberta → encerrada)
- 2027-01-25 ✔ **elisa_souza** aceitar prestacao:2 (encerrada → aceita)
- 2027-01-25 ✔ **fabio_lima** conferir processo:4 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-25 ✔ **fabio_lima** conferir processo:5 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-25 ✔ **gabriela_rocha** contabilizar processo:4 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-25 ✔ **gabriela_rocha** contabilizar processo:5 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-25 ✔ **hugo_martins** aprovar_conselho processo:4 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-25 ✔ **hugo_martins** aprovar_conselho processo:5 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-26 ✔ **elisa_souza** arquivar processo:4 (aprovado_pendente_arquivamento → arquivado)
- 2027-01-26 ✔ **elisa_souza** arquivar processo:5 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C10 (28 ações)</summary>

- 2027-01-14 ✔ **bruno_kowalski** cadastrar_diaria diaria:6
- 2027-01-14 ✔ **bruno_kowalski** pedir_reembolso reembolso:3
- 2027-01-14 ✔ **bruno_kowalski** solicitar diaria:6 (rascunho → solicitada)
- 2027-01-15 ✔ **carla_mendes** autorizar diaria:6 (solicitada → aprovada)
- 2027-01-15 ✔ **elisa_souza** informar_calculo reembolso:3
- 2027-01-15 ✔ **elisa_souza** revisar diaria:6 (aprovada → revisada)
- 2027-01-15 ✔ **elisa_souza** enviar_para_pagamento diaria:6 (revisada → enviada_pagamento)
- 2027-01-15 ✔ **elisa_souza** revisar reembolso:3 (aprovada → revisada)
- 2027-01-15 ✔ **elisa_souza** enviar_para_pagamento reembolso:3 (revisada → enviada_pagamento)
- 2027-01-15 ✔ **elisa_souza** enviar_para_autorizacao processo:27 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-15 ✔ **elisa_souza** enviar_para_autorizacao processo:28 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-18 ✔ **diego_farias** autorizar processo:27 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-18 ✔ **diego_farias** autorizar processo:28 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-18 ✔ **elisa_souza** lancar processo:27 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-18 ✔ **elisa_souza** lancar processo:28 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-19 ✔ **elisa_souza** registrar_comprovante processo:27 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-19 ✔ **elisa_souza** registrar_comprovante processo:28 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-28 ✔ **bruno_kowalski** anexar_comprovantes prestacao:5
- 2027-01-28 ✔ **bruno_kowalski** encerrar prestacao:5 (aberta → encerrada)
- 2027-01-29 ✔ **elisa_souza** aceitar prestacao:5 (encerrada → aceita)
- 2027-01-29 ✔ **fabio_lima** conferir processo:27 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-29 ✔ **fabio_lima** conferir processo:28 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-29 ✔ **gabriela_rocha** contabilizar processo:27 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-29 ✔ **gabriela_rocha** contabilizar processo:28 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-29 ✔ **hugo_martins** aprovar_conselho processo:27 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-29 ✔ **hugo_martins** aprovar_conselho processo:28 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-01 ✔ **elisa_souza** arquivar processo:27 (aprovado_pendente_arquivamento → arquivado)
- 2027-02-01 ✔ **elisa_souza** arquivar processo:28 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C11 (11 ações)</summary>

- 2027-01-08 ✘ **diego_farias** cadastrar_diaria  — HTTP 400 | [error] Erro ao salvar. Verifique os campos. | [error] campo Proponente: O proponente não pode ser o próprio beneficiário: indique outra pessoa.
- 2027-01-08 ✔ **diego_farias** cadastrar_diaria diaria:3
- 2027-01-08 ✔ **diego_farias** anexar_documentos_diaria diaria:3
- 2027-01-08 ✔ **diego_farias** solicitar diaria:3 (rascunho → solicitada)
- 2027-01-11 ✔ **carla_mendes** autorizar diaria:3 (solicitada → aprovada)
- 2027-01-11 ✔ **elisa_souza** revisar diaria:3 (aprovada → revisada)
- 2027-01-11 ✔ **elisa_souza** enviar_para_pagamento diaria:3 (revisada → enviada_pagamento)
- 2027-01-11 ✔ **elisa_souza** enviar_para_autorizacao processo:13 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-12 ✔ **diego_farias** autorizar processo:13 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-12 ✔ **elisa_souza** lancar processo:13 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-13 ✔ **elisa_souza** registrar_comprovante processo:13 (lancado_aguardando_comprovante → pago_em_conferencia)

</details>

<details><summary>C12 (1 ações)</summary>

- 2027-01-11 ✘ **ana_ribeiro** cadastrar_diaria  — HTTP 400 | [error] Erro ao salvar. Verifique os campos. | [error] campo Data de Saída: Conflito de datas: o beneficiário já possui a diária #1 no período 18/01/2027 – 20/01/2027.

</details>

<details><summary>C13 (16 ações)</summary>

- 2027-01-05 ✔ **lucas_andrade** cadastrar_diaria diaria:2
- 2027-01-05 ✔ **lucas_andrade** solicitar diaria:2 (rascunho → solicitada)
- 2027-01-06 ✔ **carla_mendes** autorizar diaria:2 (solicitada → aprovada)
- 2027-01-06 ✔ **elisa_souza** revisar diaria:2 (aprovada → revisada)
- 2027-01-06 ✔ **elisa_souza** enviar_para_pagamento diaria:2 (revisada → enviada_pagamento)
- 2027-01-06 ✔ **elisa_souza** enviar_para_autorizacao processo:7 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-07 ✔ **diego_farias** autorizar processo:7 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-07 ✔ **elisa_souza** lancar processo:7 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-08 ✔ **elisa_souza** registrar_comprovante processo:7 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-18 ✔ **lucas_andrade** anexar_comprovantes prestacao:1
- 2027-01-18 ✔ **lucas_andrade** encerrar prestacao:1 (aberta → encerrada)
- 2027-01-19 ✔ **elisa_souza** aceitar prestacao:1 (encerrada → aceita)
- 2027-01-19 ✔ **fabio_lima** conferir processo:7 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-19 ✔ **gabriela_rocha** contabilizar processo:7 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-19 ✔ **hugo_martins** aprovar_conselho processo:7 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-20 ✔ **elisa_souza** arquivar processo:7 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C14 (17 ações)</summary>

- 2027-01-04 ✔ **elisa_souza** conceder_suprimento suprimento:1
- 2027-01-04 ✔ **elisa_souza** empenhar processo:1 (a_empenhar → aguardando_liquidacao)
- 2027-01-05 ✔ **elisa_souza** avancar_para_pagamento processo:1 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-06 ✔ **elisa_souza** enviar_para_autorizacao processo:1 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-07 ✔ **diego_farias** autorizar processo:1 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-07 ✔ **elisa_souza** lancar processo:1 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-08 ✔ **elisa_souza** registrar_comprovante processo:1 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-08 ✔ **bruno_kowalski** lancar_despesa suprimento:1
- 2027-01-12 ✔ **bruno_kowalski** lancar_despesa suprimento:1
- 2027-01-19 ✔ **bruno_kowalski** lancar_despesa suprimento:1
- 2027-01-21 ✔ **bruno_kowalski** lancar_despesa suprimento:1
- 2027-02-05 ✔ **bruno_kowalski** enviar prestacao_suprimento:1 (aberta → enviada)
- 2027-02-08 ✔ **elisa_souza** aprovar prestacao_suprimento:1 (enviada → encerrada)
- 2027-02-08 ✔ **fabio_lima** conferir processo:1 (pago_em_conferencia → pago_a_contabilizar)
- 2027-02-08 ✔ **gabriela_rocha** contabilizar processo:1 (pago_a_contabilizar → contabilizado_conselho)
- 2027-02-08 ✔ **hugo_martins** aprovar_conselho processo:1 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-09 ✔ **elisa_souza** arquivar processo:1 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C15 (14 ações)</summary>

- 2027-01-15 ✔ **elisa_souza** criar_processo processo:25
- 2027-01-15 ✔ **elisa_souza** anexar_documento processo:25
- 2027-01-15 ✔ **elisa_souza** registrar_nota_fiscal processo:25
- 2027-01-15 ✔ **elisa_souza** empenhar processo:25 (a_empenhar → aguardando_liquidacao)
- 2027-01-15 ✔ **isabel_costa** atestar_nota processo:25
- 2027-01-18 ✔ **elisa_souza** avancar_para_pagamento processo:25 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-19 ✔ **elisa_souza** enviar_para_autorizacao processo:25 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-20 ✔ **diego_farias** autorizar processo:25 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-20 ✔ **elisa_souza** lancar processo:25 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-21 ✔ **elisa_souza** registrar_comprovante processo:25 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-21 ✔ **fabio_lima** conferir processo:25 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-21 ✔ **gabriela_rocha** contabilizar processo:25 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-21 ✔ **hugo_martins** aprovar_conselho processo:25 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-22 ✔ **elisa_souza** arquivar processo:25 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C16 (14 ações)</summary>

- 2027-01-05 ✔ **elisa_souza** criar_processo processo:3
- 2027-01-05 ✔ **elisa_souza** anexar_documento processo:3
- 2027-01-05 ✔ **elisa_souza** registrar_nota_fiscal processo:3
- 2027-01-05 ✔ **elisa_souza** empenhar processo:3 (a_empenhar → aguardando_liquidacao)
- 2027-01-05 ✔ **isabel_costa** atestar_nota processo:3
- 2027-01-06 ✔ **elisa_souza** avancar_para_pagamento processo:3 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-07 ✔ **elisa_souza** enviar_para_autorizacao processo:3 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-08 ✔ **diego_farias** autorizar processo:3 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-08 ✔ **elisa_souza** lancar processo:3 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-11 ✔ **elisa_souza** registrar_comprovante processo:3 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-11 ✔ **fabio_lima** conferir processo:3 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-11 ✔ **gabriela_rocha** contabilizar processo:3 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-11 ✔ **hugo_martins** aprovar_conselho processo:3 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-12 ✔ **elisa_souza** arquivar processo:3 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C17 (14 ações)</summary>

- 2027-01-13 ✔ **elisa_souza** criar_processo processo:19
- 2027-01-13 ✔ **elisa_souza** anexar_documento processo:19
- 2027-01-13 ✔ **elisa_souza** registrar_nota_fiscal processo:19
- 2027-01-13 ✔ **elisa_souza** empenhar processo:19 (a_empenhar → aguardando_liquidacao)
- 2027-01-13 ✔ **isabel_costa** atestar_nota processo:19
- 2027-01-14 ✔ **elisa_souza** avancar_para_pagamento processo:19 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-15 ✔ **elisa_souza** enviar_para_autorizacao processo:19 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-18 ✔ **diego_farias** autorizar processo:19 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-18 ✔ **elisa_souza** lancar processo:19 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-19 ✔ **elisa_souza** registrar_comprovante processo:19 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-19 ✔ **fabio_lima** conferir processo:19 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-19 ✔ **gabriela_rocha** contabilizar processo:19 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-19 ✔ **hugo_martins** aprovar_conselho processo:19 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-20 ✔ **elisa_souza** arquivar processo:19 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C18 (15 ações)</summary>

- 2027-01-11 ✔ **elisa_souza** criar_processo processo:12
- 2027-01-11 ✔ **elisa_souza** anexar_documento processo:12
- 2027-01-11 ✔ **elisa_souza** anexar_documento processo:12
- 2027-01-11 ✔ **elisa_souza** registrar_nota_fiscal processo:12
- 2027-01-11 ✔ **elisa_souza** empenhar processo:12 (a_empenhar → aguardando_liquidacao)
- 2027-01-11 ✔ **joao_pereira** atestar_nota processo:12
- 2027-01-12 ✔ **elisa_souza** avancar_para_pagamento processo:12 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-13 ✔ **elisa_souza** enviar_para_autorizacao processo:12 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-14 ✔ **diego_farias** autorizar processo:12 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-14 ✔ **elisa_souza** lancar processo:12 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-15 ✔ **elisa_souza** registrar_comprovante processo:12 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-15 ✔ **fabio_lima** conferir processo:12 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-15 ✔ **gabriela_rocha** contabilizar processo:12 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-15 ✔ **hugo_martins** aprovar_conselho processo:12 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-18 ✔ **elisa_souza** arquivar processo:12 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C19 (15 ações)</summary>

- 2027-01-14 ✔ **elisa_souza** criar_processo processo:23
- 2027-01-14 ✔ **elisa_souza** anexar_documento processo:23
- 2027-01-14 ✔ **elisa_souza** anexar_documento processo:23
- 2027-01-14 ✔ **elisa_souza** registrar_nota_fiscal processo:23
- 2027-01-14 ✔ **elisa_souza** empenhar processo:23 (a_empenhar → aguardando_liquidacao)
- 2027-01-14 ✔ **isabel_costa** atestar_nota processo:23
- 2027-01-15 ✔ **elisa_souza** avancar_para_pagamento processo:23 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-18 ✔ **elisa_souza** enviar_para_autorizacao processo:23 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-19 ✔ **diego_farias** autorizar processo:23 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-19 ✔ **elisa_souza** lancar processo:23 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-20 ✔ **elisa_souza** registrar_comprovante processo:23 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-20 ✔ **fabio_lima** conferir processo:23 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-20 ✔ **gabriela_rocha** contabilizar processo:23 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-20 ✔ **hugo_martins** aprovar_conselho processo:23 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-21 ✔ **elisa_souza** arquivar processo:23 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C20 (17 ações)</summary>

- 2027-01-12 ✔ **elisa_souza** criar_processo processo:16
- 2027-01-12 ✔ **elisa_souza** anexar_documento processo:16
- 2027-01-12 ✔ **elisa_souza** anexar_documento processo:16
- 2027-01-12 ✔ **elisa_souza** anexar_documento processo:16
- 2027-01-12 ✔ **elisa_souza** anexar_documento processo:16
- 2027-01-12 ✔ **elisa_souza** registrar_nota_fiscal processo:16
- 2027-01-12 ✔ **elisa_souza** empenhar processo:16 (a_empenhar → aguardando_liquidacao)
- 2027-01-12 ✔ **isabel_costa** atestar_nota processo:16
- 2027-01-13 ✔ **elisa_souza** avancar_para_pagamento processo:16 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-14 ✔ **elisa_souza** enviar_para_autorizacao processo:16 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-15 ✔ **diego_farias** autorizar processo:16 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-15 ✔ **elisa_souza** lancar processo:16 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-18 ✔ **elisa_souza** registrar_comprovante processo:16 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-18 ✔ **fabio_lima** conferir processo:16 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-18 ✔ **gabriela_rocha** contabilizar processo:16 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-18 ✔ **hugo_martins** aprovar_conselho processo:16 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-19 ✔ **elisa_souza** arquivar processo:16 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C21 (15 ações)</summary>

- 2027-01-26 ✔ **elisa_souza** criar_processo processo:33
- 2027-01-26 ✔ **elisa_souza** anexar_documento processo:33
- 2027-01-26 ✔ **elisa_souza** anexar_documento processo:33
- 2027-01-26 ✔ **elisa_souza** registrar_nota_fiscal processo:33
- 2027-01-26 ✔ **elisa_souza** empenhar processo:33 (a_empenhar → aguardando_liquidacao)
- 2027-01-26 ✔ **isabel_costa** atestar_nota processo:33
- 2027-01-27 ✔ **elisa_souza** avancar_para_pagamento processo:33 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-28 ✔ **elisa_souza** enviar_para_autorizacao processo:33 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-29 ✔ **diego_farias** autorizar processo:33 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-29 ✔ **elisa_souza** lancar processo:33 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-02-01 ✔ **elisa_souza** registrar_comprovante processo:33 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-02-01 ✔ **fabio_lima** conferir processo:33 (pago_em_conferencia → pago_a_contabilizar)
- 2027-02-01 ✔ **gabriela_rocha** contabilizar processo:33 (pago_a_contabilizar → contabilizado_conselho)
- 2027-02-01 ✔ **hugo_martins** aprovar_conselho processo:33 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-02 ✔ **elisa_souza** arquivar processo:33 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C22 (18 ações)</summary>

- 2027-01-11 ✔ **ana_ribeiro** cadastrar_diaria diaria:4
- 2027-01-11 ✘ **ana_ribeiro** solicitar diaria:4 — HTTP 200 | [error] Diária com destino fora da jurisdição: anexe o documento "AUTORIZAÇÃO DO COFECI" antes de seguir.
- 2027-01-11 ✔ **ana_ribeiro** anexar_documentos_diaria diaria:4
- 2027-01-11 ✔ **ana_ribeiro** solicitar diaria:4 (rascunho → solicitada)
- 2027-01-12 ✔ **carla_mendes** autorizar diaria:4 (solicitada → aprovada)
- 2027-01-12 ✔ **elisa_souza** revisar diaria:4 (aprovada → revisada)
- 2027-01-12 ✔ **elisa_souza** enviar_para_pagamento diaria:4 (revisada → enviada_pagamento)
- 2027-01-12 ✔ **elisa_souza** enviar_para_autorizacao processo:17 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-13 ✔ **diego_farias** autorizar processo:17 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-13 ✔ **elisa_souza** lancar processo:17 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-14 ✔ **elisa_souza** registrar_comprovante processo:17 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-29 ✔ **ana_ribeiro** anexar_comprovantes prestacao:6
- 2027-01-29 ✔ **ana_ribeiro** encerrar prestacao:6 (aberta → encerrada)
- 2027-02-01 ✔ **elisa_souza** aceitar prestacao:6 (encerrada → aceita)
- 2027-02-01 ✔ **fabio_lima** conferir processo:17 (pago_em_conferencia → pago_a_contabilizar)
- 2027-02-01 ✔ **gabriela_rocha** contabilizar processo:17 (pago_a_contabilizar → contabilizado_conselho)
- 2027-02-01 ✔ **hugo_martins** aprovar_conselho processo:17 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-02 ✔ **elisa_souza** arquivar processo:17 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C23 (19 ações)</summary>

- 2027-01-15 ✔ **ana_ribeiro** cadastrar_diaria diaria:7
- 2027-01-15 ✔ **ana_ribeiro** pedir_reembolso reembolso:4
- 2027-01-15 ✔ **ana_ribeiro** solicitar diaria:7 (rascunho → solicitada)
- 2027-01-18 ✔ **carla_mendes** autorizar diaria:7 (solicitada → aprovada)
- 2027-01-18 ✘ **elisa_souza** informar_calculo reembolso:4 — HTTP 200 | [error] Reembolso de combustível só é devido a partir de 100 km rodados (ida e volta; 50 km de ida). | [error] Confirme que o destino não é município limítrofe nem da mesma região metropolitana, aglomeração urbana ou microrregião da origem: nesses casos não há reembolso.
- 2027-01-18 ✔ **elisa_souza** cancelar reembolso:4 (aprovada → cancelado)
- 2027-01-18 ✔ **elisa_souza** revisar diaria:7 (aprovada → revisada)
- 2027-01-18 ✔ **elisa_souza** enviar_para_pagamento diaria:7 (revisada → enviada_pagamento)
- 2027-01-18 ✔ **elisa_souza** enviar_para_autorizacao processo:30 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-19 ✔ **diego_farias** autorizar processo:30 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-19 ✔ **elisa_souza** lancar processo:30 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-20 ✔ **elisa_souza** registrar_comprovante processo:30 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-22 ✔ **ana_ribeiro** anexar_comprovantes prestacao:3
- 2027-01-22 ✔ **ana_ribeiro** encerrar prestacao:3 (aberta → encerrada)
- 2027-01-25 ✔ **elisa_souza** aceitar prestacao:3 (encerrada → aceita)
- 2027-01-25 ✔ **fabio_lima** conferir processo:30 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-25 ✔ **gabriela_rocha** contabilizar processo:30 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-25 ✔ **hugo_martins** aprovar_conselho processo:30 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-26 ✔ **elisa_souza** arquivar processo:30 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C24 (28 ações)</summary>

- 2027-01-12 ✔ **bruno_kowalski** cadastrar_diaria diaria:5
- 2027-01-12 ✔ **bruno_kowalski** pedir_reembolso reembolso:2
- 2027-01-12 ✔ **bruno_kowalski** solicitar diaria:5 (rascunho → solicitada)
- 2027-01-13 ✔ **carla_mendes** autorizar diaria:5 (solicitada → aprovada)
- 2027-01-13 ✔ **elisa_souza** informar_calculo reembolso:2
- 2027-01-13 ✔ **elisa_souza** revisar diaria:5 (aprovada → revisada)
- 2027-01-13 ✔ **elisa_souza** enviar_para_pagamento diaria:5 (revisada → enviada_pagamento)
- 2027-01-13 ✔ **elisa_souza** revisar reembolso:2 (aprovada → revisada)
- 2027-01-13 ✔ **elisa_souza** enviar_para_pagamento reembolso:2 (revisada → enviada_pagamento)
- 2027-01-13 ✔ **elisa_souza** enviar_para_autorizacao processo:21 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-13 ✔ **elisa_souza** enviar_para_autorizacao processo:22 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-14 ✔ **diego_farias** autorizar processo:21 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-14 ✔ **diego_farias** autorizar processo:22 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-14 ✔ **elisa_souza** lancar processo:21 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-14 ✔ **elisa_souza** lancar processo:22 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-15 ✔ **elisa_souza** registrar_comprovante processo:21 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-15 ✔ **elisa_souza** registrar_comprovante processo:22 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-25 ✔ **bruno_kowalski** anexar_comprovantes prestacao:4
- 2027-01-25 ✔ **bruno_kowalski** encerrar prestacao:4 (aberta → encerrada)
- 2027-01-26 ✔ **elisa_souza** aceitar prestacao:4 (encerrada → aceita)
- 2027-01-26 ✔ **fabio_lima** conferir processo:21 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-26 ✔ **fabio_lima** conferir processo:22 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-26 ✔ **gabriela_rocha** contabilizar processo:21 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-26 ✔ **gabriela_rocha** contabilizar processo:22 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-26 ✔ **hugo_martins** aprovar_conselho processo:21 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-26 ✔ **hugo_martins** aprovar_conselho processo:22 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-27 ✔ **elisa_souza** arquivar processo:21 (aprovado_pendente_arquivamento → arquivado)
- 2027-01-27 ✔ **elisa_souza** arquivar processo:22 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C25 (16 ações)</summary>

- 2027-01-08 ✔ **elisa_souza** conceder_suprimento suprimento:2
- 2027-01-08 ✔ **elisa_souza** empenhar processo:10 (a_empenhar → aguardando_liquidacao)
- 2027-01-11 ✔ **elisa_souza** avancar_para_pagamento processo:10 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-12 ✔ **elisa_souza** enviar_para_autorizacao processo:10 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-13 ✔ **diego_farias** autorizar processo:10 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-13 ✔ **elisa_souza** lancar processo:10 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-14 ✔ **elisa_souza** registrar_comprovante processo:10 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-14 ✔ **ana_ribeiro** lancar_despesa suprimento:2
- 2027-01-20 ✔ **ana_ribeiro** lancar_despesa suprimento:2
- 2027-01-27 ✔ **ana_ribeiro** lancar_despesa suprimento:2
- 2027-02-10 ✔ **ana_ribeiro** enviar prestacao_suprimento:2 (aberta → enviada)
- 2027-02-11 ✔ **elisa_souza** aprovar prestacao_suprimento:2 (enviada → encerrada)
- 2027-02-11 ✔ **fabio_lima** conferir processo:10 (pago_em_conferencia → pago_a_contabilizar)
- 2027-02-11 ✔ **gabriela_rocha** contabilizar processo:10 (pago_a_contabilizar → contabilizado_conselho)
- 2027-02-11 ✔ **hugo_martins** aprovar_conselho processo:10 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-12 ✔ **elisa_souza** arquivar processo:10 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C26 (16 ações)</summary>

- 2027-01-19 ✔ **elisa_souza** criar_processo processo:31
- 2027-01-19 ✔ **elisa_souza** anexar_documento processo:31
- 2027-01-19 ✔ **elisa_souza** anexar_documento processo:31
- 2027-01-19 ✔ **elisa_souza** anexar_documento processo:31
- 2027-01-19 ✔ **elisa_souza** registrar_nota_fiscal processo:31
- 2027-01-19 ✔ **elisa_souza** empenhar processo:31 (a_empenhar → aguardando_liquidacao)
- 2027-01-19 ✔ **isabel_costa** atestar_nota processo:31
- 2027-01-20 ✔ **elisa_souza** avancar_para_pagamento processo:31 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-21 ✔ **elisa_souza** enviar_para_autorizacao processo:31 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-22 ✔ **diego_farias** autorizar processo:31 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-22 ✔ **elisa_souza** lancar processo:31 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-25 ✔ **elisa_souza** registrar_comprovante processo:31 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-25 ✔ **fabio_lima** conferir processo:31 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-25 ✔ **gabriela_rocha** contabilizar processo:31 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-25 ✔ **hugo_martins** aprovar_conselho processo:31 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-26 ✔ **elisa_souza** arquivar processo:31 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C27 (15 ações)</summary>

- 2027-01-18 ✔ **elisa_souza** criar_processo processo:29
- 2027-01-18 ✔ **elisa_souza** anexar_documento processo:29
- 2027-01-18 ✔ **elisa_souza** anexar_documento processo:29
- 2027-01-18 ✔ **elisa_souza** registrar_nota_fiscal processo:29
- 2027-01-18 ✔ **elisa_souza** empenhar processo:29 (a_empenhar → aguardando_liquidacao)
- 2027-01-18 ✔ **isabel_costa** atestar_nota processo:29
- 2027-01-19 ✔ **elisa_souza** avancar_para_pagamento processo:29 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-20 ✔ **elisa_souza** enviar_para_autorizacao processo:29 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-21 ✔ **diego_farias** autorizar processo:29 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-21 ✔ **elisa_souza** lancar processo:29 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-22 ✔ **elisa_souza** registrar_comprovante processo:29 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-22 ✔ **fabio_lima** conferir processo:29 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-22 ✔ **gabriela_rocha** contabilizar processo:29 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-22 ✔ **hugo_martins** aprovar_conselho processo:29 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-25 ✔ **elisa_souza** arquivar processo:29 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C28 (15 ações)</summary>

- 2027-01-22 ✔ **elisa_souza** criar_processo processo:32
- 2027-01-22 ✔ **elisa_souza** anexar_documento processo:32
- 2027-01-22 ✔ **elisa_souza** anexar_documento processo:32
- 2027-01-22 ✔ **elisa_souza** registrar_nota_fiscal processo:32
- 2027-01-22 ✔ **elisa_souza** empenhar processo:32 (a_empenhar → aguardando_liquidacao)
- 2027-01-25 ✔ **elisa_souza** atestar_nota processo:32
- 2027-01-26 ✔ **elisa_souza** avancar_para_pagamento processo:32 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-27 ✔ **elisa_souza** enviar_para_autorizacao processo:32 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-28 ✔ **diego_farias** autorizar processo:32 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-28 ✔ **elisa_souza** lancar processo:32 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-29 ✔ **elisa_souza** registrar_comprovante processo:32 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-29 ✔ **fabio_lima** conferir processo:32 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-29 ✔ **gabriela_rocha** contabilizar processo:32 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-29 ✔ **hugo_martins** aprovar_conselho processo:32 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-01 ✔ **elisa_souza** arquivar processo:32 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C29 (15 ações)</summary>

- 2027-01-13 ✔ **elisa_souza** criar_processo processo:20
- 2027-01-13 ✔ **elisa_souza** anexar_documento processo:20
- 2027-01-13 ✔ **elisa_souza** anexar_documento processo:20
- 2027-01-13 ✔ **elisa_souza** registrar_nota_fiscal processo:20
- 2027-01-13 ✔ **elisa_souza** empenhar processo:20 (a_empenhar → aguardando_liquidacao)
- 2027-01-13 ✔ **isabel_costa** atestar_nota processo:20
- 2027-01-14 ✔ **elisa_souza** avancar_para_pagamento processo:20 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-15 ✔ **elisa_souza** enviar_para_autorizacao processo:20 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-18 ✔ **diego_farias** autorizar processo:20 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-18 ✔ **elisa_souza** lancar processo:20 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-19 ✔ **elisa_souza** registrar_comprovante processo:20 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-19 ✔ **fabio_lima** conferir processo:20 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-19 ✔ **gabriela_rocha** contabilizar processo:20 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-19 ✔ **hugo_martins** aprovar_conselho processo:20 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-20 ✔ **elisa_souza** arquivar processo:20 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C30 (15 ações)</summary>

- 2027-01-14 ✔ **elisa_souza** criar_processo processo:24
- 2027-01-14 ✔ **elisa_souza** anexar_documento processo:24
- 2027-01-14 ✔ **elisa_souza** anexar_documento processo:24
- 2027-01-14 ✔ **elisa_souza** registrar_nota_fiscal processo:24
- 2027-01-14 ✔ **elisa_souza** empenhar processo:24 (a_empenhar → aguardando_liquidacao)
- 2027-01-15 ✔ **elisa_souza** atestar_nota processo:24
- 2027-01-18 ✔ **elisa_souza** avancar_para_pagamento processo:24 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-19 ✔ **elisa_souza** enviar_para_autorizacao processo:24 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-20 ✔ **diego_farias** autorizar processo:24 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-20 ✔ **elisa_souza** lancar processo:24 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-21 ✔ **elisa_souza** registrar_comprovante processo:24 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-21 ✔ **fabio_lima** conferir processo:24 (pago_em_conferencia → pago_a_contabilizar)
- 2027-01-21 ✔ **gabriela_rocha** contabilizar processo:24 (pago_a_contabilizar → contabilizado_conselho)
- 2027-01-21 ✔ **hugo_martins** aprovar_conselho processo:24 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-01-22 ✔ **elisa_souza** arquivar processo:24 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C31 (8 ações)</summary>

- 2027-01-15 ✔ **elisa_souza** criar_processo processo:26
- 2027-01-15 ✔ **elisa_souza** anexar_documento processo:26
- 2027-01-15 ✔ **elisa_souza** anexar_documento processo:26
- 2027-01-15 ✔ **elisa_souza** registrar_nota_fiscal processo:26
- 2027-01-15 ✔ **elisa_souza** empenhar processo:26 (a_empenhar → aguardando_liquidacao)
- 2027-01-15 ✔ **isabel_costa** atestar_nota processo:26
- 2027-01-18 ✔ **elisa_souza** avancar_para_pagamento processo:26 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-19 ✔ **elisa_souza** cancelar processo:26 (a_pagar_pendente_autorizacao → cancelado_anulado)

</details>

<details><summary>C32 (15 ações)</summary>

- 2027-02-09 ✔ **elisa_souza** criar_processo processo:42
- 2027-02-09 ✔ **elisa_souza** anexar_documento processo:42
- 2027-02-09 ✔ **elisa_souza** anexar_documento processo:42
- 2027-02-09 ✔ **elisa_souza** registrar_nota_fiscal processo:42
- 2027-02-09 ✔ **elisa_souza** empenhar processo:42 (a_empenhar → aguardando_liquidacao)
- 2027-02-09 ✔ **isabel_costa** atestar_nota processo:42
- 2027-02-10 ✔ **elisa_souza** avancar_para_pagamento processo:42 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-02-11 ✔ **elisa_souza** enviar_para_autorizacao processo:42 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-02-12 ✔ **diego_farias** autorizar processo:42 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-02-12 ✔ **elisa_souza** lancar processo:42 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-02-15 ✔ **elisa_souza** registrar_comprovante processo:42 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-02-15 ✔ **fabio_lima** conferir processo:42 (pago_em_conferencia → pago_a_contabilizar)
- 2027-02-15 ✔ **gabriela_rocha** contabilizar processo:42 (pago_a_contabilizar → contabilizado_conselho)
- 2027-02-15 ✔ **hugo_martins** aprovar_conselho processo:42 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-16 ✔ **elisa_souza** arquivar processo:42 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>C33 (15 ações)</summary>

- 2027-01-26 ✔ **elisa_souza** criar_processo processo:34
- 2027-01-26 ✔ **elisa_souza** anexar_documento processo:34
- 2027-01-26 ✔ **elisa_souza** anexar_documento processo:34
- 2027-01-26 ✔ **elisa_souza** registrar_nota_fiscal processo:34
- 2027-01-26 ✔ **elisa_souza** empenhar processo:34 (a_empenhar → aguardando_liquidacao)
- 2027-01-26 ✔ **isabel_costa** atestar_nota processo:34
- 2027-01-27 ✔ **elisa_souza** avancar_para_pagamento processo:34 (aguardando_liquidacao → a_pagar_pendente_autorizacao)
- 2027-01-28 ✔ **elisa_souza** enviar_para_autorizacao processo:34 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-29 ✔ **diego_farias** autorizar processo:34 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-29 ✔ **elisa_souza** lancar processo:34 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-02-01 ✔ **elisa_souza** registrar_comprovante processo:34 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-02-01 ✔ **fabio_lima** conferir processo:34 (pago_em_conferencia → pago_a_contabilizar)
- 2027-02-01 ✔ **gabriela_rocha** contabilizar processo:34 (pago_a_contabilizar → contabilizado_conselho)
- 2027-02-01 ✔ **hugo_martins** aprovar_conselho processo:34 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-02 ✔ **elisa_souza** arquivar processo:34 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>REINF (6 ações)</summary>

- 2027-01-26 ✔ **karen_duarte** gerar_lote_reinf reinf:2026-12
- 2027-01-27 ✘ **gabriela_rocha** transmitir_reinf reinf:2026-12 — HTTP 200 | [warning] Transmissão para e-CAC ainda não está habilitada neste ambiente.
- 2027-02-04 ✔ **karen_duarte** gerar_lote_reinf reinf:2027-01
- 2027-02-05 ✘ **gabriela_rocha** transmitir_reinf reinf:2027-01 — HTTP 200 | [warning] Transmissão para e-CAC ainda não está habilitada neste ambiente.
- 2027-03-04 ✔ **karen_duarte** gerar_lote_reinf reinf:2027-02
- 2027-03-05 ✘ **gabriela_rocha** transmitir_reinf reinf:2027-02 — HTTP 200 | [warning] Transmissão para e-CAC ainda não está habilitada neste ambiente.

</details>

<details><summary>RET (4 ações)</summary>

- 2027-01-26 ✔ **karen_duarte** agrupar_retencoes processo:35 (a_reter → agrupada)
- 2027-02-01 ✔ **karen_duarte** agrupar_retencoes processo:26 (a_reter → agrupada)
- 2027-02-09 ✘ **karen_duarte** agrupar_retencoes processo:37 — HTTP 200 | [warning] 1162 – 01/2027: o recolhimento deste código e competência já está no Processo #37 (ARQUIVADO) e não aceita novas retenções. Trate por contingência ou guia complementar. | [warning] ISS-FLN – 01/2027: o recolhimento deste código e competência já está no Processo #40 (ARQUIVADO) e não aceita novas retenções. Trate por contingência ou guia complementar.
- 2027-03-01 ✔ **karen_duarte** agrupar_retencoes processo:43 (a_reter → agrupada)

</details>

<details><summary>RET 1162 01/2027 (10 ações)</summary>

- 2027-02-01 ✔ **karen_duarte** anexar_guia recolhimento:3
- 2027-02-02 ✔ **elisa_souza** enviar_para_autorizacao processo:37 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-02-03 ✔ **diego_farias** autorizar processo:37 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-02-03 ✔ **elisa_souza** lancar processo:37 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-02-04 ✔ **elisa_souza** registrar_comprovante processo:37 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-02-04 ✔ **karen_duarte** confirmar_recolhimento recolhimento:3 (agrupada → recolhida)
- 2027-02-05 ✔ **fabio_lima** conferir processo:37 (pago_em_conferencia → pago_a_contabilizar)
- 2027-02-05 ✔ **gabriela_rocha** contabilizar processo:37 (pago_a_contabilizar → contabilizado_conselho)
- 2027-02-05 ✔ **hugo_martins** aprovar_conselho processo:37 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-08 ✔ **elisa_souza** arquivar processo:37 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>RET 1162 12/2026 (11 ações)</summary>

- 2027-01-26 ✔ **karen_duarte** anexar_guia recolhimento:1
- 2027-01-26 ✘ **karen_duarte** confirmar_recolhimento recolhimento:1 — SEM TELA: /retencoes/impostos/?visao=recolhimento não oferece o formulário de /retencoes/impostos/confirmar-recolhimento/action/
- 2027-01-27 ✔ **elisa_souza** enviar_para_autorizacao processo:35 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-28 ✔ **diego_farias** autorizar processo:35 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-28 ✔ **elisa_souza** lancar processo:35 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-29 ✔ **elisa_souza** registrar_comprovante processo:35 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-29 ✔ **karen_duarte** confirmar_recolhimento recolhimento:1 (agrupada → recolhida)
- 2027-02-01 ✔ **fabio_lima** conferir processo:35 (pago_em_conferencia → pago_a_contabilizar)
- 2027-02-01 ✔ **gabriela_rocha** contabilizar processo:35 (pago_a_contabilizar → contabilizado_conselho)
- 2027-02-01 ✔ **hugo_martins** aprovar_conselho processo:35 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-02 ✔ **elisa_souza** arquivar processo:35 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>RET 6147 01/2027 (10 ações)</summary>

- 2027-02-01 ✔ **karen_duarte** anexar_guia recolhimento:4
- 2027-02-02 ✔ **elisa_souza** enviar_para_autorizacao processo:38 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-02-03 ✔ **diego_farias** autorizar processo:38 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-02-03 ✔ **elisa_souza** lancar processo:38 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-02-04 ✔ **elisa_souza** registrar_comprovante processo:38 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-02-04 ✔ **karen_duarte** confirmar_recolhimento recolhimento:4 (agrupada → recolhida)
- 2027-02-05 ✔ **fabio_lima** conferir processo:38 (pago_em_conferencia → pago_a_contabilizar)
- 2027-02-05 ✔ **gabriela_rocha** contabilizar processo:38 (pago_a_contabilizar → contabilizado_conselho)
- 2027-02-05 ✔ **hugo_martins** aprovar_conselho processo:38 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-08 ✔ **elisa_souza** arquivar processo:38 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>RET 6147 02/2027 (10 ações)</summary>

- 2027-03-01 ✔ **karen_duarte** anexar_guia recolhimento:8
- 2027-03-02 ✔ **elisa_souza** enviar_para_autorizacao processo:43 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-03-03 ✔ **diego_farias** autorizar processo:43 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-03-03 ✔ **elisa_souza** lancar processo:43 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-03-04 ✔ **elisa_souza** registrar_comprovante processo:43 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-03-04 ✔ **karen_duarte** confirmar_recolhimento recolhimento:8 (agrupada → recolhida)
- 2027-03-05 ✔ **fabio_lima** conferir processo:43 (pago_em_conferencia → pago_a_contabilizar)
- 2027-03-05 ✔ **gabriela_rocha** contabilizar processo:43 (pago_a_contabilizar → contabilizado_conselho)
- 2027-03-05 ✔ **hugo_martins** aprovar_conselho processo:43 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-03-08 ✔ **elisa_souza** arquivar processo:43 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>RET 6190 01/2027 (10 ações)</summary>

- 2027-02-01 ✔ **karen_duarte** anexar_guia recolhimento:5
- 2027-02-02 ✔ **elisa_souza** enviar_para_autorizacao processo:39 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-02-03 ✔ **diego_farias** autorizar processo:39 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-02-03 ✔ **elisa_souza** lancar processo:39 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-02-04 ✔ **elisa_souza** registrar_comprovante processo:39 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-02-04 ✔ **karen_duarte** confirmar_recolhimento recolhimento:5 (agrupada → recolhida)
- 2027-02-05 ✔ **fabio_lima** conferir processo:39 (pago_em_conferencia → pago_a_contabilizar)
- 2027-02-05 ✔ **gabriela_rocha** contabilizar processo:39 (pago_a_contabilizar → contabilizado_conselho)
- 2027-02-05 ✔ **hugo_martins** aprovar_conselho processo:39 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-08 ✔ **elisa_souza** arquivar processo:39 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>RET 6190 02/2027 (10 ações)</summary>

- 2027-03-01 ✔ **karen_duarte** anexar_guia recolhimento:9
- 2027-03-02 ✔ **elisa_souza** enviar_para_autorizacao processo:44 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-03-03 ✔ **diego_farias** autorizar processo:44 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-03-03 ✔ **elisa_souza** lancar processo:44 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-03-04 ✔ **elisa_souza** registrar_comprovante processo:44 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-03-04 ✔ **karen_duarte** confirmar_recolhimento recolhimento:9 (agrupada → recolhida)
- 2027-03-05 ✔ **fabio_lima** conferir processo:44 (pago_em_conferencia → pago_a_contabilizar)
- 2027-03-05 ✔ **gabriela_rocha** contabilizar processo:44 (pago_a_contabilizar → contabilizado_conselho)
- 2027-03-05 ✔ **hugo_martins** aprovar_conselho processo:44 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-03-08 ✔ **elisa_souza** arquivar processo:44 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>RET ISS-FLN 01/2027 (10 ações)</summary>

- 2027-02-01 ✔ **karen_duarte** anexar_guia recolhimento:6
- 2027-02-02 ✔ **elisa_souza** enviar_para_autorizacao processo:40 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-02-03 ✔ **diego_farias** autorizar processo:40 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-02-03 ✔ **elisa_souza** lancar processo:40 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-02-04 ✔ **elisa_souza** registrar_comprovante processo:40 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-02-04 ✔ **karen_duarte** confirmar_recolhimento recolhimento:6 (agrupada → recolhida)
- 2027-02-05 ✔ **fabio_lima** conferir processo:40 (pago_em_conferencia → pago_a_contabilizar)
- 2027-02-05 ✔ **gabriela_rocha** contabilizar processo:40 (pago_a_contabilizar → contabilizado_conselho)
- 2027-02-05 ✔ **hugo_martins** aprovar_conselho processo:40 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-08 ✔ **elisa_souza** arquivar processo:40 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>RET ISS-FLN 12/2026 (10 ações)</summary>

- 2027-01-26 ✔ **karen_duarte** anexar_guia recolhimento:2
- 2027-01-27 ✔ **elisa_souza** enviar_para_autorizacao processo:36 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-01-28 ✔ **diego_farias** autorizar processo:36 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-01-28 ✔ **elisa_souza** lancar processo:36 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-01-29 ✔ **elisa_souza** registrar_comprovante processo:36 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-01-29 ✔ **karen_duarte** confirmar_recolhimento recolhimento:2 (agrupada → recolhida)
- 2027-02-01 ✔ **fabio_lima** conferir processo:36 (pago_em_conferencia → pago_a_contabilizar)
- 2027-02-01 ✔ **gabriela_rocha** contabilizar processo:36 (pago_a_contabilizar → contabilizado_conselho)
- 2027-02-01 ✔ **hugo_martins** aprovar_conselho processo:36 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-02 ✔ **elisa_souza** arquivar processo:36 (aprovado_pendente_arquivamento → arquivado)

</details>

<details><summary>RET ISS-SJ 01/2027 (10 ações)</summary>

- 2027-02-01 ✔ **karen_duarte** anexar_guia recolhimento:7
- 2027-02-02 ✔ **elisa_souza** enviar_para_autorizacao processo:41 (a_pagar_pendente_autorizacao → a_pagar_enviado_autorizacao)
- 2027-02-03 ✔ **diego_farias** autorizar processo:41 (a_pagar_enviado_autorizacao → a_pagar_autorizado)
- 2027-02-03 ✔ **elisa_souza** lancar processo:41 (a_pagar_autorizado → lancado_aguardando_comprovante)
- 2027-02-04 ✔ **elisa_souza** registrar_comprovante processo:41 (lancado_aguardando_comprovante → pago_em_conferencia)
- 2027-02-04 ✔ **karen_duarte** confirmar_recolhimento recolhimento:7 (agrupada → recolhida)
- 2027-02-05 ✔ **fabio_lima** conferir processo:41 (pago_em_conferencia → pago_a_contabilizar)
- 2027-02-05 ✔ **gabriela_rocha** contabilizar processo:41 (pago_a_contabilizar → contabilizado_conselho)
- 2027-02-05 ✔ **hugo_martins** aprovar_conselho processo:41 (contabilizado_conselho → aprovado_pendente_arquivamento)
- 2027-02-08 ✔ **elisa_souza** arquivar processo:41 (aprovado_pendente_arquivamento → arquivado)

</details>

## 6. Como conferir no GeCap

A rodada foi desfeita no fim (banco intacto). Para navegar no resultado, rode de novo com `--manter-banco` num banco de desenvolvimento descartável.

Arquivos desta rodada: `relatorio.md`, `resumo.json` (para comparar rodadas) e `trace.jsonl` (cada ação, com a resposta da tela).
