# Plano de Integração com o Sistema de Processos (1Doc) e Revisão do Conselho Fiscal

> **Status:** proposta para decisão (2026-12-08). Nenhum código escrito ainda.
> **Escopo:** caixa de entrada de demandas, adaptador para o sistema de processos da instituição
> (1Doc, Softplan, Contrato 037/2026), envio dos processos concluídos para registro, Conselho
> Fiscal com N conselheiros e painel por risco, e gancho para a triagem assistida por IA.
> **Relacionados:** [Plano de Reestruturação do Workflow](plano_reestruturacao_workflow.md),
> [Motor de workflow](../desenvolvedor/motor_workflow.md),
> [Gestão de Documentos](gestao_documentos_armazenamento.md),
> [Integração de Processos](integracao_processos.md).

## 1. Resumo

O 1Doc passa a ser **a porta de entrada e o arquivo oficial** da instituição; o GeCap continua
sendo **onde o trabalho financeiro acontece**. A demanda de pagamento nasce no 1Doc, chega a uma
**caixa de entrada** do GeCap, é aceita (vira processo) ou devolvida com justificativa, tramita
dentro do setor financeiro no GeCap e, quando o processo termina, volta ao 1Doc como **PDF
consolidado com metadados**, para registro. O Conselho Fiscal passa a revisar **por risco**, com
**N conselheiros** e distribuição dos processos entre eles, e assina o **parecer trimestral** no
1Doc (assinatura ICP).

Quatro regras guiam o desenho:

1. **Cada etapa é decidida em um único sistema.** Aprovações que dependem de números (autorização
   do ordenador, conferência, contabilização) ficam no GeCap; atos institucionais (protocolo,
   despacho, parecer assinado, arquivo oficial) ficam no 1Doc. Nada é aprovado duas vezes.
2. **O 1Doc vê só o começo e o fim.** O fluxo interno do GeCap não depende do 1Doc estar no ar:
   a integração é assíncrona, com fila de saída e reenvio, e falhas nunca travam um pagamento.
3. **O código-base não conhece o 1Doc.** Ele conhece um "sistema de processos externo"
   (interface). O 1Doc é uma implementação escolhida por configuração (`.env`), como toda regra
   específica do CRECI-SC. Outra instalação pode usar SEI, outro produto ou nenhum.
4. **Correspondência unívoca.** Todo processo do GeCap corresponde a exatamente um processo do
   1Doc e vice-versa: identificadores cruzados gravados dos dois lados, unicidade garantida pelo
   banco, sincronização que não duplica ao repetir, hash dos PDFs e conciliação diária (5.5).

Tudo o que for útil **antes** de a integração existir entra primeiro: a caixa de entrada funciona
com demandas cadastradas à mão (e-mail, protocolo em papel), e o Conselho Fiscal com N membros e o
painel por risco não dependem do 1Doc.

## 2. Divisão de responsabilidades

| Etapa | Onde é feita | O que o outro sistema recebe |
|---|---|---|
| Protocolo da demanda (nota, fatura, requerimento) | 1Doc (ou à mão no GeCap, antes da integração) | GeCap recebe a demanda na caixa de entrada |
| Triagem: aceitar, juntar a processo existente ou devolver | GeCap (caixa de entrada) | 1Doc recebe o aceite (com nº do processo GeCap) ou a devolução com justificativa |
| Empenho, liquidação, retenções, autorização, pagamento, conferência, contabilização | GeCap | nada durante a tramitação |
| Registro oficial do processo concluído | 1Doc | GeCap envia PDF consolidado + metadados, recebe o protocolo |
| Análise dos processos pelo Conselho Fiscal | GeCap (painel por risco, anotações por relator) | — |
| Parecer do Conselho Fiscal e assinaturas | 1Doc (ICP) | GeCap envia dossiê + minuta do parecer, recebe o parecer assinado |
| Achados posteriores (glosa, valor a receber, contingência) | GeCap | 1Doc recebe documento complementar no processo já registrado |

**Assinaturas internas do GeCap.** Os termos que o GeCap já gera (autorização, contabilização,
auditoria) continuam sendo do GeCap, como registro do ato feito nele. Se a instituição exigir
assinatura ICP nesses termos, a assinatura é feita pelo 1Doc **no momento do registro do processo
concluído**, e não a cada etapa (pergunta aberta Q6). O modelo `AssinaturaEletronica` (Autentique)
fica como alternativa para instalações sem 1Doc.

## 3. O que existe hoje (base do plano)

- **Workflow do processo** (`workflows/processo_pagamento.yaml`): `a_empenhar` →
  `aguardando_liquidacao` → `a_pagar_*` → `lancado_aguardando_comprovante` → `pago_em_conferencia`
  → `pago_a_contabilizar` → `contabilizado_conselho` → `aprovado_pendente_arquivamento` →
  `arquivado`. Efeitos registrados por `@efeito` em `apps/pagamentos/workflow_regras.py`;
  transições `automatica: true` permitidas pelo motor (só o sistema executa).
- **PDF consolidado**: `gerar_pdf_consolidado_processo` (`apps/pagamentos/services/processo_documentos.py`)
  mescla os documentos na ordem; `arquivamento.py` grava em `Processo.arquivo_final` ao arquivar.
- **Conselho Fiscal**: `ReuniaoConselhoFiscal` (número, data, `trimestre_referencia` em texto,
  status AGENDADA/EM_ANALISE/CONCLUIDA); `Processo.reuniao_conselho` (FK); pauta montada à mão
  (`montar_pauta_reuniao_action`); fila de revisão na sessão; `aprovar_conselho`/`recusar_conselho`
  exigem reunião ativa; parecer por processo (`gerar_parecer_conselho_view`). Um único papel
  `conselho_fiscal` (permissão `pode_auditar_conselho`): **não há membros, relatoria nem
  distribuição**, e a recusa devolve o processo para `pago_a_contabilizar`.
- **Integrações externas**: só `commons/shared/integracoes/autentique.py`. Não há fila de tarefas
  (Celery/RQ); há comandos `manage.py` e `requests`.
- **Trilha**: `TransicaoRegistro` (usuário, papel, justificativa, `dados` JSON) para toda transição;
  `ContingenciaProcessual`, `PendenciaProcessual`, `CancelamentoProcessual`, `ValorAReceber`.
- **"Estou ciente"**: hoje só existe em `valores_receber` (dispensa de contraditório). Avisos
  reconhecidos nas demais telas **não são gravados** de forma consultável; o painel por risco
  precisa disso (seção 7.4).

## 4. Caixa de entrada de demandas (vestibular)

### 4.1 Conceito

Uma **demanda** é um pedido de pagamento que chegou ao setor e ainda não é processo: uma nota
fiscal com boleto, uma fatura de concessionária, um requerimento de reembolso, uma segunda via.
A caixa de entrada é a fila de quem faz a triagem em contas a pagar. Cada demanda termina de um
destes jeitos:

- **aceita, criando processo** (tipo/subtipo escolhidos, documentos copiados na ordem certa);
- **aceita, juntada a processo existente** (documento que complementa um processo em andamento,
  como a nota substituta ou o boleto corrigido; o operador escolhe o processo);
- **devolvida ao remetente** com justificativa obrigatória (o remetente corrige e reenvia; a
  demanda reenviada volta à caixa ligada à anterior);
- **descartada** com justificativa (duplicada, enviada ao setor errado, sem objeto).

A caixa funciona **sem o 1Doc**: o operador cadastra à mão a demanda que chegou por e-mail ou
protocolo em papel (origem `manual`). Com a integração, as demandas chegam sozinhas (origem
`sistema_processos`). As duas passam pela mesma tela.

### 4.2 Workflow `demanda_entrada.yaml`

```yaml
workflow: demanda_entrada
versao: 1
modelo: demandas.Demanda

papeis:
  triagem:
    descricao: Recebe, aceita, junta ou devolve demandas (contas a pagar).
    permissoes: [demandas.pode_triar_demandas]

paineis:
  caixa_entrada:
    titulo: Caixa de entrada
    estados: [recebida, em_triagem, reenviada]
    papel: triagem
    url: demandas:caixa_entrada
    icone: bi-inbox-fill
    secao: pre_pagamento
  devolvidas:
    titulo: Demandas devolvidas
    estados: [devolvida]
    papel: triagem
    url: demandas:devolvidas

estados:
  recebida:     {rotulo: RECEBIDA, inicial: true, etiquetas: [editavel], cor: info}
  em_triagem:   {rotulo: EM TRIAGEM, etiquetas: [editavel], cor: warning}
  reenviada:    {rotulo: REENVIADA PELO REMETENTE, etiquetas: [editavel], cor: info}
  devolvida:    {rotulo: DEVOLVIDA AO REMETENTE, cor: secondary}
  aceita:       {rotulo: ACEITA, final: true, cor: success}
  descartada:   {rotulo: DESCARTADA, final: true, cor: dark}

transicoes:
  assumir:          {de: [recebida, reenviada], para: em_triagem, papel: triagem}
  aceitar_novo:
    de: em_triagem
    para: aceita
    papel: triagem
    acao: aceitar
    guardas:
      - demanda_com_processo: {}          # o serviço cria o processo e liga antes da transição
    efeitos:
      - copiar_documentos_para_processo: {}
      - avisar_origem: {evento: aceite}   # enfileira o aceite para o sistema externo
  juntar_a_processo:
    de: em_triagem
    para: aceita
    papel: triagem
    guardas: [{demanda_com_processo: {}}]
    efeitos:
      - copiar_documentos_para_processo: {}
      - avisar_origem: {evento: aceite}
  devolver:
    de: [recebida, em_triagem, reenviada]
    para: devolvida
    papel: triagem
    exige_justificativa: true
    efeitos: [{avisar_origem: {evento: devolucao}}]
  receber_reenvio:
    de: devolvida
    para: reenviada
    automatica: true                       # chegada da correção pelo sistema externo
  registrar_reenvio:
    de: devolvida
    para: reenviada
    papel: triagem                         # correção chegou por e-mail/papel
  descartar:
    de: [recebida, em_triagem, reenviada, devolvida]
    para: descartada
    papel: triagem
    exige_justificativa: true
    efeitos: [{avisar_origem: {evento: descarte}}]
```

Prazos de devolução (quantos dias a demanda pode ficar devolvida antes de ser descartada) e quem
mais pode triar são configuração da instalação.

### 4.3 Avisos da triagem (nunca bloqueiam)

Na tela de triagem o GeCap mostra avisos com "Estou ciente" (gravados, seção 7.4), seguindo o
princípio de bloquear só o ilegal ou irreversível:

- **possível duplicidade**: mesmo hash de arquivo, ou mesmo CNPJ + número de nota, em outra
  demanda ou em documento fiscal de processo existente (casos C05/C28 do acervo);
- **vencimento próximo ou passado** (pagamento em atraso é vedado; a guarda do lançamento continua
  bloqueando, aqui é só alerta antecipado);
- **credor não cadastrado** (oferece cadastrar);
- **documento ilegível ou não-PDF** (falha de leitura do `pdfplumber`).

### 4.4 Gancho para triagem assistida por IA (fase posterior)

A demanda tem um campo `dados_extraidos` (JSON) e um registro de **sugestões**. Na fase da IA, um
serviço `triar_demanda(demanda)` lê os PDFs, extrai CNPJ, número e valor da nota, vencimento,
destaque de ISS, tipo de serviço, sugere tipo/subtipo e processo existente, e lista pendências
(retenções, certidões, divergências). A tela mostra **cada campo extraído ao lado da página de
onde veio**, e a pessoa confirma ou corrige. O GeCap continua validando tudo deterministicamente
(vencimento, IN RFB 1.234, regras de diárias); a IA só preenche e aponta.

- Custo estimado: US$ 0,05 a 0,20 por processo com modelo da classe Sonnet (US$ 10 a 60/mês para
  100 a 300 pagamentos), com teto mensal configurado no workspace da API.
- Antes de construir a tela: **benchmark com 20 a 30 processos reais já pagos** (acerto por campo e
  custo real).
- Riscos: LGPD (dados de fornecedores e pessoas saem para API externa: base legal, contrato com
  cláusula de não-treinamento, registro no inventário de dados), contratação formal da API,
  documentos escaneados de baixa qualidade.
- Desligada por padrão (`DEMANDAS_TRIAGEM_IA=False`).

## 5. Adaptador do sistema de processos

### 5.1 Interface

Fica em `commons/integracoes/sistema_processos/` (genérico; nenhum nome de produto no código-base
fora da implementação concreta).

```python
class SistemaProcessos(Protocol):
    nome: str

    # Entrada
    def listar_demandas(self, desde: datetime | None) -> list[DemandaExterna]: ...
    def baixar_documento(self, ref: RefDocumentoExterno) -> bytes: ...
    def confirmar_aceite(self, demanda_id: str, *, referencia_gecap: str, url_gecap: str) -> None: ...
    def devolver_demanda(self, demanda_id: str, *, justificativa: str) -> None: ...

    # Saída
    def registrar_processo(self, registro: RegistroProcesso) -> ProtocoloExterno: ...
    def anexar_documento(self, protocolo: str, documento: DocumentoSaida) -> None: ...
    def registrar_parecer(self, parecer: ParecerConselho) -> ProtocoloExterno: ...
    def consultar_parecer(self, protocolo: str) -> SituacaoParecer: ...   # assinado? PDF assinado

    # Operação
    def verificar_conexao(self) -> SaudeIntegracao: ...
```

DTOs (`dataclasses` imutáveis): `DemandaExterna` (id externo, número de protocolo, assunto,
remetente, setor de origem, data, documentos, metadados livres), `RegistroProcesso` (protocolo de
origem quando a demanda veio do sistema externo, PDF consolidado, metadados financeiros: credor,
CNPJ/CPF, valores bruto/líquido, retenções, empenho, datas de pagamento e vencimento,
tipo/subtipo, número GeCap), `ParecerConselho` (reunião, período, minuta, dossiê, lista de
processos com protocolos).

### 5.2 Implementações

| Classe | Uso |
|---|---|
| `SemSistemaProcessos` | padrão; nada sai do GeCap, demandas só manuais. |
| `SistemaProcessosFalso` | testes e desenvolvimento: guarda tudo em memória/banco, simula atraso, erro e devolução; permite um teste de ponta a ponta sem rede. Também pode alimentar a simulação de agentes. |
| `UmDoc` (implementação 1Doc) | quando a Softplan entregar a documentação; vive em `commons/integracoes/sistema_processos/umdoc.py`, escolhida por `.env`. |

```env
# .env (CRECI-SC)
SISTEMA_PROCESSOS_BACKEND=commons.integracoes.sistema_processos.umdoc.UmDoc
SISTEMA_PROCESSOS_URL=...
SISTEMA_PROCESSOS_TOKEN=...
SISTEMA_PROCESSOS_SETOR_ENTRADA=...       # caixa/setor do 1Doc de onde vêm as demandas
SISTEMA_PROCESSOS_ASSUNTO_REGISTRO=...     # classe/assunto usado ao registrar o processo concluído
SISTEMA_PROCESSOS_EVENTO_REGISTRO=contabilizar   # transição que dispara o registro (seção 6.1)
SISTEMA_PROCESSOS_WEBHOOK_SEGREDO=...
```

Um teste de contrato único (`tests/integracoes/test_contrato_sistema_processos.py`) roda contra o
falso e, com variável de ambiente, contra a homologação real.

### 5.3 Entrada: dois caminhos, um serviço

- **Busca periódica** (`manage.py sistema_processos_receber`, agendado pelo cron do servidor a cada
  poucos minutos) chama `listar_demandas(desde=último_sucesso)`.
- **Aviso do 1Doc** (requisitos 258-259 do TR: tarefa de serviço BPMN chamando REST externo):
  `POST /integracoes/sistema-processos/aviso/` assinado (HMAC com segredo do `.env`). O aviso só
  diz "há demanda nova X"; o GeCap busca o conteúdo pelo adaptador (não confia no corpo do aviso).

Os dois chamam `registrar_demanda_externa(dto)`, **idempotente** pelo id externo: a mesma demanda
recebida duas vezes não duplica; um reenvio após devolução vira a transição `receber_reenvio`.

### 5.4 Saída: fila com reenvio (outbox)

Efeitos de workflow **não chamam a rede**. Eles gravam um `EnvioExterno` na mesma transação da
transição; `transaction.on_commit` tenta enviar na hora, e `manage.py sistema_processos_enviar`
(cron) reenvia o que falhou, com espera crescente. Assim:

- um 1Doc fora do ar nunca impede um pagamento ou uma conferência;
- nenhum envio se perde nem é feito duas vezes (chave de idempotência = UUID do envio, mandada
  ao sistema externo quando ele aceitar);
- a tela **Integrações** (papel `administrador_integracao`) lista pendentes e erros, com botão
  "reenviar" e o último erro legível. Envio com erro por mais de N dias gera aviso no painel de
  contas a pagar.

### 5.5 Correspondência unívoca entre GeCap e 1Doc

Requisito: todo processo do GeCap corresponde a **exatamente um** processo do 1Doc, e vice-versa,
sem ambiguidade, e qualquer divergência aparece num relatório. A garantia tem cinco camadas.

**1. Identificadores cruzados, gravados dos dois lados.**

- GeCap: cada processo recebe um **número GeCap imutável e legível** (`GECAP-2026/000123`, ano +
  sequencial) além do `id` interno e de um UUID. É esse número que vai ao 1Doc.
- 1Doc: o GeCap guarda o **id interno** do 1Doc (chave técnica, não muda) e o **número de
  protocolo** (o que as pessoas leem), em `ReferenciaExterna`.
- No 1Doc, o número GeCap e o UUID vão num **campo de metadados pesquisável** (pergunta à
  Softplan 6) e na **capa do PDF consolidado**, com link/QR para o processo no GeCap. No GeCap, o
  protocolo 1Doc aparece no Hub, nas listas e no PDF.

**2. Restrições de unicidade no banco (o banco recusa a duplicidade, não só a tela).**

- `ReferenciaExterna`: único por `(sistema, tipo, identificador)` (um processo 1Doc não pode ser
  ligado a dois objetos GeCap) **e** único por `(objeto, sistema, tipo)` com restrição parcial
  `ativa=True` (um processo GeCap não pode ter dois processos 1Doc "principais").
- `Demanda`: único por `(origem, id_externo)` para origem `sistema_processos`.
- Trocar uma referência confirmada só por **contingência** (justificativa + aprovação + trilha); a
  referência antiga fica inativa, nunca é apagada.

**3. Regras de cardinalidade para os casos que fogem do 1 para 1.**

| Caso | Regra |
|---|---|
| Demanda do 1Doc vira processo novo | O processo 1Doc da demanda **é** o processo principal. O registro final vai nele. |
| Demanda juntada a processo GeCap que já tem processo 1Doc | A demanda é **apensada** ao processo 1Doc principal (via API) e encerrada lá com referência a ele. No GeCap fica como referência do tipo `apenso`, não `principal`. |
| Uma demanda com notas de credores diferentes (vira 2+ processos) | O GeCap pede ao 1Doc um **desmembramento**: um processo 1Doc novo para cada processo GeCap, vinculados ao de origem. Cada processo GeCap continua com o seu. Sem API para isso, a triagem devolve a demanda pedindo envios separados. |
| Processo criado só no GeCap (agrupamento de diárias, recolhimento de impostos, demanda manual) | O registro final **cria** o processo no 1Doc e grava a referência. |
| Processo cancelado no GeCap | Também é registrado no 1Doc (como cancelado, com a justificativa), para não deixar órfão. |
| Demanda devolvida e reenviada | Continua no **mesmo** processo 1Doc (pergunta à Softplan 5); no GeCap a demanda nova aponta para a anterior. |

**4. Sincronização idempotente (repetir não duplica).**

- Cada `EnvioExterno` tem um UUID mandado como chave de idempotência quando o 1Doc aceitar uma.
- **Antes de criar** qualquer coisa no 1Doc, o adaptador procura pelo número GeCap no campo de
  metadados. Se já existe (o caso "criou, mas a resposta se perdeu"), só grava a referência.
- A entrada é idempotente pelo id externo da demanda (5.3).
- Um envio de registro só é marcado `enviado` quando a referência foi gravada; até lá o reenvio
  é seguro.

**5. Integridade dos documentos por hash.**

- O GeCap grava o **SHA-256 do PDF consolidado** enviado (`Processo.arquivo_final_hash`) e um
  **manifesto** com o SHA-256 de cada documento na ordem (incluído na capa e nos metadados).
- Depois do registro, o GeCap baixa o documento do 1Doc e confere o hash. Se o 1Doc carimbar ou
  assinar o PDF (o que muda os bytes), a conferência é feita contra o anexo original ou pelo
  manifesto (pergunta à Softplan 11).
- Para documentos que vieram do 1Doc na demanda, o hash é gravado na chegada (`DocumentoDemanda`)
  e preservado ao copiar para o processo, de modo que se prove que o documento do GeCap é o mesmo
  protocolado.

**Relatório de conciliação.** `manage.py sistema_processos_conciliar` roda todo dia (cron) e a tela
**Integrações → Conciliação** mostra o resultado, com exportação em planilha:

1. processos GeCap que já passaram do ponto de registro e não têm referência 1Doc confirmada;
2. processos 1Doc no assunto/setor financeiro sem processo GeCap correspondente (órfãos do 1Doc);
3. referências que apontam para algo que não existe mais do outro lado;
4. divergências de metadados (credor/CNPJ, valor líquido, situação, cancelado de um lado só);
5. hash divergente entre o PDF registrado e o do GeCap;
6. demandas devolvidas sem resposta há mais de N dias (configurável);
7. envios com erro há mais de N dias.

Cada item tem ação sugerida (reenviar, ligar à mão por contingência, marcar como fora do escopo com
justificativa). O dossiê trimestral do Conselho Fiscal traz o resumo da conciliação do período;
**zero divergências** é a evidência de que os dois sistemas batem. O falso (`SistemaProcessosFalso`)
permite testar cada um desses casos sem rede.

## 6. Saída para o 1Doc

### 6.1 Registro do processo concluído

O processo "morre" no setor financeiro: depois do pagamento não circula pela instituição. Por isso
o registro no 1Doc **não espera o Conselho Fiscal** (que pode levar até três meses):

- **Quando:** na transição `contabilizar` (entra em `contabilizado_conselho`), o passo
  imediatamente anterior ao Conselho Fiscal (**decidido pelo Gui, 2026-12-08**). O termo de
  contabilização já existe e os dados ficam bloqueados (`bloqueio: total`), e o registro sai processo
  a processo, sem esperar a reunião trimestral. O ponto continua configurável no YAML/`.env`
  (`SISTEMA_PROCESSOS_EVENTO_REGISTRO`) para outra instalação.
- **O quê:** PDF consolidado (o mesmo de `gerar_pdf_consolidado_processo`, com uma capa de
  metadados) + metadados estruturados (5.1). Se a demanda veio do 1Doc, o registro vai **no
  mesmo processo do 1Doc** (juntada + despacho de conclusão); se veio à mão, cria um processo novo
  no assunto configurado.
- **Como, no YAML** (só configuração):

```yaml
  contabilizar:
    ...
    efeitos:
      - gerar_termo_processo: {...}
      - registrar_no_sistema_processos: {}   # enfileira o EnvioExterno; sem backend, não faz nada
```

- **Retorno:** o protocolo do 1Doc fica em `ReferenciaExterna` (seção 8) e aparece no Hub do
  processo, com link.
- **Arquivamento:** o passo `arquivar` deixa de gerar o arquivo morto por conta própria quando há
  sistema de processos: o GeCap guarda o mesmo consolidado enviado (`arquivo_final`) e a guarda de
  `arquivar` passa a exigir registro confirmado (`registro_externo_confirmado`, ligada por
  configuração). Sem integração, continua como hoje.

### 6.2 Parecer trimestral do Conselho Fiscal

Uma vez por reunião (trimestre), **um** envio: minuta do parecer + dossiê da reunião (seção 7.5),
com a lista de processos revisados e seus protocolos 1Doc. Os conselheiros assinam no 1Doc. Quando
o parecer assinado volta (aviso ou consulta periódica), o GeCap:

1. anexa o PDF assinado à reunião;
2. aplica `aprovar_conselho` em lote, como transição automática do sistema, aos processos listados
   como aprovados (o ato formal foi a assinatura no 1Doc; o GeCap só reflete);
3. junta ao processo de cada um, no 1Doc, um documento curto "apreciado na Xª reunião, parecer nº"
   (opcional, por configuração).

**Sem integração** o fluxo é o mesmo com upload manual do parecer assinado.

### 6.3 Achados posteriores

Glosa, valor a receber, contingência aprovada ou cancelamento depois do registro geram um
**documento complementar** juntado ao processo já registrado (`anexar_documento`). O processo nunca
é reenviado inteiro.

## 7. Conselho Fiscal

### 7.1 Como é hoje e o que muda

Hoje: 3 conselheiros dividem os processos do trimestre em partes iguais, em papel, assinando todas
as páginas para atestar integridade. O GeCap modela um conselho de uma pessoa só.

Com o processo digital:

- **A assinatura página a página deixa de ser necessária**: a integridade vem do PDF consolidado
  registrado (hash) e da assinatura ICP do parecer no 1Doc. Isso é o maior alívio, e vale em
  qualquer sistema digital. Decidido pelo Gui (2026-12-08); os controles que substituem a rubrica estão em 7.8.
- **O GeCap passa a ter N conselheiros**, com relatoria e distribuição.
- **A revisão passa a ser guiada por risco**: o painel mostra primeiro o que teve exceção.

### 7.2 Modelo

- `MembroConselhoFiscal`: usuário, função (presidente, titular, suplente), início e fim do mandato,
  ativo. Substitui a ideia de "o conselho é um usuário".
- `ReuniaoConselhoFiscal` (existente) ganha: `periodo_inicio`, `periodo_fim` (no lugar do texto
  livre, que fica só como rótulo), `modo_selecao` (integral | risco), `criterio_distribuicao`
  (igual | por_risco | manual), `percentual_amostra`, `semente_amostra` (gravada, para que a amostra
  seja reproduzível em auditoria), parecer assinado (arquivo) e referência externa.
- `AnaliseConselho` (nova): reunião, processo, relator (membro), `motivo_selecao` (risco, amostra,
  integral, manual), `pontuacao_risco` e `motivos` (JSON), situação (pendente, sem ressalvas, com
  ressalva, diligência), observação, data. Único por (reunião, processo).
- `Processo.reuniao_conselho` continua; a pauta passa a ser o conjunto de `AnaliseConselho`.

### 7.3 Distribuição entre conselheiros

Ao montar a pauta (período → processos em `contabilizado_conselho` pagos no período):

- **igual**: divisão em rodízio, equilibrando quantidade e valor total por relator;
- **por risco**: os processos de maior risco são espalhados primeiro, para cada relator ter uma
  parte parecida da carga difícil;
- **manual**: o presidente ajusta depois de qualquer um dos dois.

**Impedimento** (bloqueio, não aviso): o conselheiro não relata processo em que é beneficiário
(diária, jeton, reembolso dele). Os conselheiros recebem diárias e jetons, então isso acontece.
O impedimento é uma guarda da distribuição e da análise.

Cada relator vê **a sua parte** primeiro, mas todos os conselheiros podem consultar a pauta
inteira. A situação de cada processo (sem ressalvas, com ressalva, diligência) é anotação de
trabalho do relator; **o ato que decide é o parecer coletivo assinado** (6.2). Diligência abre uma
pendência para contas a pagar responder antes da reunião.

### 7.4 Painel por risco

Pontuação por processo, com pesos na configuração da instalação (`CONSELHO_FISCAL_PESOS_RISCO`,
CRECI-SC no `.env`). Sinais, todos já disponíveis no GeCap ou acrescentados por este plano:

| Sinal | Fonte |
|---|---|
| Contingência aberta ou aprovada | `ContingenciaProcessual` |
| Aviso reconhecido com "Estou ciente" | **novo** `AvisoReconhecido` (abaixo) |
| Glosa, valor a receber, cancelamento parcial | `ValorAReceber`, `CancelamentoProcessual` |
| Recusa na autorização ou contabilização | `TransicaoRegistro` com justificativa |
| Retenção tardia, recolhimento com multa/juros | retenções |
| Valor acima do limite | `CONSELHO_FISCAL_VALOR_ALTO` |
| Credor novo (sem pagamento nos últimos 12 meses) | consulta |
| Pago no dia do vencimento, ou empenho posterior à nota | datas do processo |
| Demanda que passou por devolução ou aviso de duplicidade | caixa de entrada |
| Beneficiário é membro do Conselho ou ordenador | cadastros |

`AvisoReconhecido` (em `commons/`): objeto (GFK), código do aviso, mensagem, usuário, data,
transição. Toda tela que hoje mostra um aviso com "Estou ciente" passa a gravá-lo. Serve ao painel,
à auditoria e ao manual do setor (avisos recorrentes viram caminho modelado).

**Modo integral** (CRECI-SC, **decidido pelo Gui, 2026-12-08: o Conselho revisa todos os
processos**): entram todos os processos do período, e a pontuação só **ordena** e **destaca** o que
precisa de mais atenção; também equilibra a distribuição entre os relatores. **Modo risco** fica
disponível no código-base para outras instalações (corte + amostra aleatória de
`percentual_amostra` dos demais, com semente gravada), desligado no CRECI-SC.

### 7.5 Dossiê da reunião

PDF gerado pelo GeCap para a reunião: capa; totais do período por tipo, subtipo, credor e mês;
processos selecionados com motivos e relator; detalhe das exceções (contingências, avisos
reconhecidos, glosas, valores a receber); amostra e semente; análises dos relatores. Anexo em
planilha com a lista completa. É o que vai ao 1Doc com a minuta do parecer.

### 7.6 Mudanças no workflow do processo

- `aprovar_conselho` ganha uma variante automática (`aprovar_conselho_por_parecer`,
  `automatica: true`), usada pelo retorno do parecer assinado. A transição manual continua para
  instalações sem 1Doc.
- `recusar_conselho` hoje devolve o processo para a contabilização. Um processo pago não se
  "desfaz": a recusa passa a exigir que se abra o desdobramento (contingência, glosa/valor a
  receber) e o processo segue como **apreciado com ressalva** (nova etiqueta `com_ressalva` no
  estado aprovado), em vez de voltar na esteira. Mantida a volta atual como opção do YAML.
- O papel `conselho_fiscal` passa a exigir ser `MembroConselhoFiscal` ativo além da permissão.

### 7.7 Transição

1. **Um trimestre em paralelo**: papel como hoje + GeCap (painel, distribuição, dossiê). Compara-se
   o que cada um achou e quanto tempo levou.
2. Assinatura digital no lugar da física (decidido). Se o texto do regimento mencionar rubrica em
   papel, atualizar a redação junto com o resultado do trimestre paralelo. A revisão continua
   integral.
3. Treinar os 3 conselheiros no painel (uma sessão, com dados do trimestre paralelo).
4. Trimestre seguinte: só digital, parecer assinado no 1Doc.

### 7.8 Prova de que todo processo foi disponibilizado e apreciado

Com a assinatura página a página extinta (decidido), a garantia passa a vir de controles do
sistema, que substituem a rubrica com mais rigor:

1. **Disponibilização completa.** Ao montar a pauta, o GeCap inclui automaticamente **todos** os
   processos contabilizados no período; nenhum pode ser retirado à mão sem justificativa registrada.
   A conciliação (5.5) confere que o total da pauta bate com o total contabilizado no período e com
   os registros no 1Doc.
2. **Conteúdo congelado.** Cada processo é apreciado sobre o PDF consolidado já registrado no 1Doc,
   identificado pelo hash; o dossiê lista o hash de cada um. O que o conselheiro viu é, comprovadamente,
   o que está no arquivo oficial.
3. **Apreciação efetiva por autoridade competente.** Cada `AnaliseConselho` registra relator,
   data e situação, e só aceita relator que é `MembroConselhoFiscal` com mandato vigente na data e
   sem impedimento. O GeCap também registra que o relator abriu o processo (acesso ao PDF), como
   evidência adicional.
4. **Parecer só com 100%.** A guarda do envio do parecer exige análise registrada para todos os
   processos da pauta. Faltando algum, o envio é bloqueado (é exatamente o que o controle precisa
   garantir), e a tela mostra quais faltam e de quem.
5. **Ato formal assinado.** O parecer traz a lista dos processos apreciados com protocolo 1Doc e
   hash, e é assinado digitalmente (ICP) pelos conselheiros no 1Doc; o PDF assinado volta ao GeCap.

## 8. Modelo de dados (rascunho)

Novo app `apps/demandas`:

```python
class Demanda(ObjetoComWorkflow):
    WORKFLOW = "demanda_entrada"
    origem = CharField(choices=[manual, email, protocolo, sistema_processos])
    remetente_nome, remetente_setor, remetente_email
    assunto = CharField(); descricao = TextField(blank=True)
    recebida_em = DateTimeField()
    credor = FK(Credor, null=True)                  # sugerido/confirmado na triagem
    tipo_pagamento = FK(null=True); subtipo_pagamento = FK(null=True)
    valor_informado = Decimal(null=True); vencimento_informado = Date(null=True)
    processo = FK(Processo, null=True, related_name="demandas")   # resultado
    demanda_anterior = FK("self", null=True)        # reenvio após devolução
    responsavel = FK(User, null=True)               # quem assumiu a triagem
    dados_extraidos = JSONField(default=dict)       # triagem IA (fase F)
    # UniqueConstraint(origem, id_externo, condition=Q(origem="sistema_processos"))

class DocumentoDemanda(DocumentoBase):
    demanda = FK(Demanda, related_name="documentos")
    hash_sha256 = CharField(db_index=True)          # duplicidade
    id_externo = CharField(blank=True)
```

Em `commons/integracoes`:

```python
class ReferenciaExterna(Model):       # liga qualquer objeto GeCap a um registro externo (5.5)
    objeto = GenericForeignKey; sistema = CharField()
    tipo = CharField()                # principal, apenso, desmembrado, parecer, demanda
    identificador = CharField()       # id interno do 1Doc (imutável)
    protocolo = CharField(); url = URLField(blank=True)
    ativa = BooleanField(default=True); confirmada_em = DateTimeField(null=True)
    hash_registrado = CharField(blank=True)
    # UniqueConstraint(sistema, tipo, identificador)
    # UniqueConstraint(content_type, object_id, sistema, tipo, condition=Q(ativa=True))

class EnvioExterno(Model):            # fila de saída
    uuid; objeto = GenericForeignKey; evento = CharField()   # aceite, devolucao, registro, complemento, parecer
    payload = JSONField(); arquivo = FileField(null=True)
    situacao = CharField(choices=[pendente, enviado, erro, desistido])
    tentativas = PositiveInt; proxima_tentativa = DateTime; ultimo_erro = TextField
    resposta = JSONField(default=dict); criado_em; enviado_em
```

Em `Processo`: `numero_gecap` (único, imutável, `GECAP-AAAA/NNNNNN`), `uuid` e
`arquivo_final_hash`.

Conselho Fiscal (em `apps/pagamentos`): `MembroConselhoFiscal`, `AnaliseConselho`, campos novos em
`ReuniaoConselhoFiscal` (seção 7.2). Em `commons/`: `AvisoReconhecido`.

Ambiente de desenvolvimento, sem dados a preservar: migrações diretas (Clean Slate).

## 9. Permissões e papéis

| Papel | Permissão | Quem (CRECI-SC) |
|---|---|---|
| `triagem` | `demandas.pode_triar_demandas` | contas a pagar |
| `administrador_integracao` | `commons.pode_administrar_integracoes` | Gui / TI |
| `conselho_fiscal` | `pagamentos.pode_auditar_conselho` + membro ativo | 3 conselheiros |
| `presidente_conselho` | `pagamentos.pode_presidir_conselho` | presidente do CF (monta pauta, ajusta distribuição, envia parecer) |
| usuário técnico da integração | nenhuma tela; executa só transições `automatica` | conta de serviço |

O usuário técnico aparece em `TransicaoRegistro` como autor das transições automáticas, com o
protocolo externo em `dados`, para a trilha mostrar "aprovado por parecer nº X, assinado no 1Doc".

## 10. Fases

| Fase | Entrega | Depende do 1Doc? | Esforço |
|---|---|---|---|
| A ✅ | **Caixa de entrada manual** (entregue, ver [Caixa de Entrada](../fluxos/caixa_entrada.md)): app `demandas`, workflow, telas (lista, triagem com visualizador de PDF, aceitar/juntar/devolver/descartar), avisos de duplicidade e vencimento, criação do processo a partir da demanda | Não | 1 a 2 semanas |
| B ✅ | **N conselheiros** (entregue, ver [Conselho Fiscal](../fluxos/conselho_fiscal.md)): `MembroConselhoFiscal`, `AnaliseConselho`, período e pauta completa do período, distribuição igual/manual com impedimento (por risco fica para a fase C), tela "minha parte", evidência de abertura, regra dos 100% para concluir, guarda ligada por `CONSELHO_FISCAL_ANALISE_POR_RELATOR` | Não | 1 semana |
| C ✅ | **Painel por risco e dossiê** (entregue, ver [Conselho Fiscal](../fluxos/conselho_fiscal.md)): `AvisoReconhecido` gravado nas telas com "Estou ciente", pontuação configurável, distribuição por risco, amostra com semente (modo risco), dossiê PDF + planilha, upload manual do parecer assinado com aprovação em lote e conclusão. O hash do PDF consolidado no dossiê fica para a fase D (`arquivo_final_hash`) | Não | 1 a 2 semanas |
| D ✅ | **Adaptador + falso** (entregue, ver [Integração com o sistema de processos](../fluxos/integracao_sistema_processos.md)): interface, DTOs, `SemSistemaProcessos`, `SistemaProcessosFalso`, `ReferenciaExterna`, `EnvioExterno`, comandos de envio/recebimento, endpoint de aviso com HMAC, tela Integrações, efeitos `avisar_origem` / `registrar_no_sistema_processos`, número GeCap, restrições de unicidade, hashes e relatório de conciliação (5.5), teste de ponta a ponta com o falso | Não | 1 a 2 semanas |
| E | **Implementação 1Doc** e homologação com a Softplan; parecer pelo 1Doc; documentos complementares | Sim (documentação + ambiente de homologação) | 1 a 2 semanas após a documentação |
| F | **Triagem assistida por IA**: benchmark com 20-30 processos reais, depois `triar_demanda` e a tela de conferência campo a campo | Não (mas precisa da questão LGPD resolvida) | benchmark: 2-3 dias; tela: 1 a 2 semanas |

Ordem sugerida: **A → B → C → D → E**, com o benchmark de F em paralelo quando houver os
processos reais. A, B e C entregam valor sozinhas e servem ao trimestre paralelo; D deixa o GeCap
pronto para quando a Softplan responder, sem esperar por ela.

Cada fase segue o padrão do projeto: PR próprio contra `main`, testes de workflow e de tela,
regras do CRECI-SC só no `.env` documentado em `.env.example`.

## 11. Lado 1Doc (Softplan, Contrato 037/2026)

O que se sabe do TR: webservices nativos para criar processo, juntar documentos, tramitar e gerar
PDF (reqs. 391-402); tarefas BPMN que chamam REST externo (reqs. 258-259); cláusula 11.1.20 de
interoperabilidade; 50 PF de desenvolvimento sob demanda. Não encontramos documentação pública da
API do 1Doc, então os detalhes vêm da Softplan.

Configuração que o 1Doc precisa ter (provavelmente sem gastar PF, por BPMN):

1. Assunto/classe "Pagamento a fornecedor" (e afins) com fluxo que termina no setor Financeiro e
   dispara a tarefa de serviço que avisa o GeCap.
2. Assunto para registro do processo concluído (quando a demanda não veio do 1Doc).
3. Fluxo do parecer do Conselho Fiscal com assinatura ICP dos três conselheiros e aviso ao GeCap.

Uso dos 50 PF, se a API padrão não cobrir: aviso por webhook na chegada ao setor Financeiro;
campo de metadados financeiros no registro; consulta da situação das assinaturas.

### Perguntas para a Softplan

1. Há documentação da API (REST/SOAP), ambiente de homologação e credenciais por sistema
   integrador? Qual a autenticação (token, OAuth2, certificado)?
2. Como listar os processos/documentos que chegaram a um setor desde uma data? Há paginação e
   filtro por assunto?
3. A tarefa de serviço BPMN pode chamar uma URL externa com cabeçalho de autenticação e corpo
   configurável? Ela tenta de novo em caso de falha?
4. Como juntar documento a processo existente e despachar (tramitar) por API? Há limite de tamanho
   de arquivo e de páginas?
5. É possível devolver ao remetente por API com justificativa, e o remetente responder no mesmo
   processo (para o reenvio voltar ligado)?
6. Há campos de metadados estruturados (valor, CNPJ, número externo) por assunto, consultáveis e
   pesquisáveis?
7. Como obter, por API, o PDF assinado e a situação das assinaturas ICP de um documento?
8. Há chave de idempotência ou como evitar duplicar um registro reenviado?
9. Limites de requisições e janelas de manutenção?
10. Quantos PF custaria um webhook de "chegada ao setor" se não existir nativamente?
11. O 1Doc altera os bytes do PDF juntado (carimbo, assinatura)? É possível obter o arquivo
    original ou o hash dele por API?
12. Há API para apensar um processo a outro e para desmembrar um processo em vários vinculados?
13. É possível listar, por API, todos os processos de um assunto/setor num período (para a
    conciliação diária)?

## 12. Riscos

| Risco | Mitigação |
|---|---|
| API do 1Doc não cobre algo essencial ou demora | Fases A-D não dependem dela; modo manual sempre disponível; 50 PF para lacunas |
| Duas aprovações para a mesma coisa (GeCap e 1Doc) | Tabela da seção 2; transições automáticas só refletem o ato externo |
| 1Doc fora do ar trava pagamentos | Fila de saída assíncrona; entrada também funciona à mão |
| Questionamento da revisão digital | Controles da seção 7.8 (prova de disponibilização e apreciação por membro com mandato) |
| Conselheiro revisando processo próprio | Impedimento como bloqueio |
| LGPD na triagem por IA | Fase separada, desligada por padrão, decisão formal antes |
| Processo sem correspondente, ou duplicado, entre os sistemas | Número GeCap imutável nos dois lados, unicidade no banco, busca antes de criar, conciliação diária (5.5) |
| PDF do 1Doc diferente do GeCap | Hash do consolidado e manifesto por documento, conferidos após o registro |
| Mantenedor único | Interface + falso + testes de contrato; documentação neste plano |

## 13. Perguntas em aberto (para o Gui)

- ~~Q1~~ **Decidido (2026-12-08):** a assinatura digital basta (válida pela MP 2.200-2/2001 e pela
  Lei 14.063/2020); a assinatura página a página deixa de existir. Em troca, o sistema precisa provar
  que todo processo foi disponibilizado e apreciado pela autoridade competente (seção 7.8).
- ~~Q2~~ **Decidido (2026-12-08):** o Conselho revisa todos os processos (modo integral).
- ~~Q3~~ **Decidido (2026-12-08):** o registro no 1Doc sai na contabilização, passo imediatamente
  anterior ao Conselho Fiscal.
- **Q4.** Quais demandas chegam hoje ao setor e por onde (e-mail do setor, protocolo, fiscais de
  contrato)? Diárias e suprimentos continuam sendo pedidos diretamente no GeCap (decisão do piloto
  de diárias) ou também passam pelo 1Doc?
- **Q5.** Quem pode devolver uma demanda: qualquer pessoa de contas a pagar ou só o responsável?
- **Q6.** Os termos internos do GeCap (autorização do ordenador, contabilização) precisam de
  assinatura ICP? Se sim, basta a assinatura no registro final pelo 1Doc?
- **Q7.** A recusa do Conselho deve virar "apreciado com ressalva" + desdobramento (proposta) ou
  manter a volta à contabilização?
- **Q8.** Há presidente do Conselho Fiscal que monta a pauta, ou a pauta é montada pela secretaria?
- **Q9.** Uma demanda do 1Doc com notas de credores diferentes: desmembrar no 1Doc (proposta, se a
  API permitir) ou devolver pedindo envios separados?

## 14. Proposta para a chefia

Este plano é a base técnica da proposta "GeCap como complemento financeiro do 1Doc". Pontos a
atualizar na proposta existente (artefato *proposta para a chefia*): a seção de integração deve
trazer a tabela da seção 2 (cada etapa em um sistema), o fluxo entrada → caixa de entrada →
tramitação → registro, a correspondência unívoca com conciliação diária, o Conselho Fiscal por risco com N conselheiros e o fim da assinatura página
a página, as fases A-E com o que não depende da Softplan, e as perguntas da seção 11 como pauta
para a reunião com o fornecedor.
