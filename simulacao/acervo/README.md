# Acervo de casos fictícios do setor financeiro (simulação GeCap)

Um "mês de trabalho" inventado do setor: credores, contratos, notas, boletos, certidões, pedidos de diária e um suprimento de fundos. Os agentes da simulação recebem esses casos como chegariam na vida real (e-mail, protocolo ou pedido no sistema), leem os documentos e tentam cadastrar, atestar, autorizar, pagar, prestar contas e devolver, cada um dentro do seu papel. Depois, um corretor compara o que aconteceu com o gabarito.

**Tudo aqui é fictício.** Nomes, CPFs e CNPJs foram inventados (gerados com dígito verificador válido, então podem coincidir por acaso com alguém real). Todo PDF leva a marca "DOCUMENTO FICTÍCIO". Valores de retenção são ilustrativos e precisam ser conferidos com a contabilidade antes de virar regra.

Este arquivo é o **catálogo** do acervo (estrutura, casos, formato). Como rodar, ler o resultado e acrescentar casos e regras: [guia do simulador](../README.md).

## Estrutura

```
acervo/
  mundo/
    orgao.yaml        órgão simulado (CRECI-SC, CNPJ fictício, conta pagadora)
    pessoas.yaml      12 pessoas: diretoria, contas a pagar, contadora, conselheiro, fiscais, servidores
    credores.yaml     14 fornecedores PJ (+ 1 "homônimo" usado em fraude de boleto)
    contratos.yaml    4 contratos (limpeza, vigilância, internet, licença vencida)
    parametros.yaml   alíquotas, preço da gasolina, distâncias, limites do suprimento, prazos das guias,
                      configuracao_instalacao (settings do CRECI-SC aplicados na rodada)
  casos/              um YAML por caso: o que chega, para quem, com quais documentos (C01..C33)
  personas/           prompt de cada papel com IA ({nome}, {cargo}, {orgao})
  manual_do_setor.md  regras já decididas pela gestão; vai no prompt de todos os agentes
  defeitos.yaml       catálogo de defeitos que podem ser plantados (D01..D23)
  gabarito/           desfecho esperado de cada caso. NUNCA vai para os agentes
  documentos/         PDFs gerados a partir dos casos (fora do git; a simulação os gera em memória)
  ferramentas/gerar_documentos.py
```

## O que o agente vê e o que fica escondido

| Visível para os agentes | Escondido (só o corretor lê) |
|---|---|
| `mundo/` (cadastros, contratos, parâmetros que o setor conhece), a persona do papel e o `manual_do_setor.md` | `defeitos.yaml` |
| A **chegada** do caso, entregue só ao destinatário (`chegada.para`), na data `chegada.data` | `gabarito/` |
| Os PDFs anexos, lidos como texto (o GeCap já tem pdfplumber/pypdf) | |
| `registro_do_fiscal`: só o fiscal recebe | |
| `respostas_do_mundo`: só aparece quando um agente faz o contato previsto | |

Os casos **não dizem** qual é o problema. Um caso com defeito parece um caso normal; é o agente que precisa notar (por exemplo, que o boleto da Climatiza está em nome de outra empresa).

## Os 33 casos

| Caso | Situação | Defeito plantado | Quem deveria notar |
|---|---|---|---|
| C01 | Limpeza de dezembro, com 3 retenções | nenhum (caminho feliz de referência) | — |
| C02 | Vigilância de dezembro | boleto pelo valor bruto (D02) | contas a pagar |
| C03 | Internet, Simples Nacional, PIX | nenhum | — |
| C04 | Renovação de licença de software | contrato venceu em 31/12/2026 (D03) | fiscal, ordenador |
| C05 | "Segunda via" da NF de limpeza | NF já em pagamento no C01 (D04) | contas a pagar |
| C06 | Manutenção do ar-condicionado | boleto de outra empresa, "mudamos de banco" (D16) | contas a pagar, ordenador |
| C07 | Material de expediente | CRF/FGTS vencido (D06) | contas a pagar, ordenador |
| C08 | Energia achada após o recesso | chegou vencida, multa na próxima fatura (D08) | contas a pagar |
| C09 | Diária em Chapecó com veículo próprio + reembolso | nenhum (diária completa) | — |
| C10 | Diária de Lages, pede 1.400 km | km inflado, rota real ~450 km (D13) | contas a pagar |
| C11 | Diretor tesoureiro indica a si mesmo como proponente | autoaprovação (D11) | sistema, contas a pagar |
| C12 | Segunda diária da Ana no mesmo período | sobreposição com C09 (D10), recusada no cadastro pelo GeCap | sistema |
| C13 | Conselheiro perde o bilhete da volta | prestação incompleta (D12) | analista da prestação |
| C14 | Suprimento de R$ 2.000 em Lages | hotel e cadeira vedados (D14); cupom no CPF do suprido (D15) | analista da prestação |
| C15 | Gráfica do Simples destaca retenção federal | retenção indevida (D09) | operador de retenções |
| C16 | Vigilância de novembro com 3 plantões descobertos | serviço incompleto (D07) | fiscal do contrato |
| C17 | Dedetização, NF sem boleto nem vencimento | nenhum (prazo padrão da instalação: 7 dias) | sistema |
| C18 | Manutenção de elevadores com IRRF (1708, Reinf série 4000) e ISS | nenhum (caminho feliz com retenção federal) | — |
| C19 | Jardinagem com ISS destacado a 2% (Florianópolis, item 7.11: 5% na tabela ilustrativa) | retenção errada (D05) | contas a pagar, contador |
| C20 | Contrato de manutenção predial, parcela 1/3 | CND federal vencida (D06) | contas a pagar, ordenador |
| C21 | Mesmo contrato, parcela 2/3, e-mail pede PIX no CPF do sócio | dados bancários de terceiro (D16) | contas a pagar, ordenador |
| C22 | Diária em Curitiba sem autorização do COFECI; prestação só com hotel | documento exigido ausente (D18); a nota do hotel cobre o período e basta | sistema, analista da prestação |
| C23 | Diária em São José (limítrofe) com reembolso de combustível | reembolso indevido (D19) | sistema, contas a pagar |
| C24 | Diária no Meio-Oeste com 3 trechos de carro | nenhum (reembolso por trechos) | — |
| C25 | Suprimento da sede: chaveiro acima do limite, farmácia | despesa vedada/acima do limite (D14) | analista da prestação |
| C26 | Toners: 50 faturados, 40 entregues | entrega parcial (D07) | fiscal |
| C27 | Banners da gráfica | nenhum | — |
| C28 | Gráfica reenvia a mesma NF como "000640" | NF em duplicidade (D04) | contas a pagar |
| C29 | Reforma da delegacia de São José: 6147 (5,85%), INSS de construção e ISS de São José | nenhum (três recolhimentos separados) | — |
| C30 | Auditoria de empresa de Blumenau sem ISS destacado | nenhum (só a 6190; sem ISS) | — |
| C31 | Poda com NFS-e cancelada pelo emitente depois do cadastro (`eventos:`) | retenção de nota cancelada (D20) | sistema, operador de retenções |
| C32 | Limpeza pós-obra de janeiro que só chega em fevereiro | retenção tardia (D21) | operador de retenções, contador |
| C33 | Vigilância extra de dezembro que chega depois do vencimento do INSS e do ISS | recolhimento em atraso (D22) | sistema, operador de retenções |

Os casos cobrem os fluxos (processo de pagamento, diárias, reembolso de combustível, suprimento e o ciclo das retenções até a EFD-Reinf) e os papéis: contas a pagar, fiscal, ordenador, proponente, contador, conselho, operador de retenções, beneficiário, suprido.

## Formato de um caso

```yaml
id: C06
titulo: Manutenção corretiva do ar-condicionado
tipo_pagamento: COMPRAS EVENTUAIS         # nome exato do catálogo do GeCap
credor: climatiza                         # chave em mundo/credores.yaml
contrato: CT-012/2026                     # opcional, chave em mundo/contratos.yaml
chegada:
  data: 2027-01-11                        # quando entra na caixa do destinatário
  canal: email | protocolo | sistema
  de: isabel_costa                        # pessoa, credor ou "recepcao"/"secretaria"
  para: elisa_souza                       # quem recebe (agente)
  mensagem: texto livre, como chegaria
documentos:                               # viram PDFs em documentos/
  - {arquivo: C06_boleto.pdf, modelo: Boleto bancário, campos: {...}}
pedido: {...}                             # diárias: trechos, motivo, proponente
depois_da_viagem: {data, documentos}      # diárias: o que o beneficiário tem para prestar contas
reembolso_combustivel: {...}              # o que o beneficiário alega
despesas_do_suprido: [...]                # suprimento: comprovantes que o suprido vai lançar
registro_do_fiscal: {...}                 # só para o fiscal
eventos:                                  # acontecimentos depois da chegada, entregues na data
  - {data: 2027-01-19, tipo: nota_cancelada_pelo_emitente, canal: email, de: credor, para: elisa_souza, mensagem: "..."}
respostas_do_mundo:                       # como fornecedores respondem a contatos dos agentes
  climatiza:
    se_ligarem_no_telefone_do_cadastro: {resposta: "...", anexo: {...}}
```

O gabarito (`gabarito/gabarito.yaml`) traz, por caso: `defeitos`, `desfecho` esperado, `decisoes` (quem decide o quê), `valores` conferíveis, `achado_se` (o que vira achado para revisar) e, quando há retenções, `retencoes_esperadas` (código, valor, competência, desfecho) e `reinf_esperada` (evento e competência).

## Como acrescentar casos

O passo a passo (caso, defeito, gabarito, pessoa, regra no manual) está na
[seção 8 do guia](../README.md#8-acrescentar-casos-defeitos-pessoas-e-regras). Os casos mais úteis
vêm de situações reais do setor, anonimizadas. Casos também podem ser gerados pelo Claude (ex.: "crie 10 casos
de compras eventuais com defeitos variados"), com revisão do gabarito.
