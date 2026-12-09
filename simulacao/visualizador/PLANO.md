# Visualizador de rodadas: contrato de dados, planta e plano técnico do MVP

> Fase 2 do visualizador (plano, sem código ainda). Escopo do MVP: **playback de rodadas concluídas**, no
> navegador, no Codespaces. Sem execução ao vivo e sem disparar rodadas pela tela.
>
> Tudo aqui foi conferido no código da branch `simulacao` (`mesa.py`, `relatorio.py`, `balcao*.py`, `ia.py`,
> `agentes*.py`, `acervo/`) e em artefatos reais: as 3.106 linhas de `trace.jsonl` das rodadas guardadas em
> `simulacao/rodadas/` (pasta do projeto), o `agentes.jsonl` da rodada 4 (43 conversas, 393 chamadas de
> ferramenta) e uma rodada nova sem IA com os 33 casos (`python manage.py simular`, 56 s, 622 ações, 50 dias
> úteis, custo zero).

## Sumário

1. [Contrato dos artefatos](#1-contrato-dos-artefatos)
2. [Planta do escritório e elenco](#2-planta-do-escritório-e-elenco)
3. [Catálogo de ações e categorias de animação](#3-catálogo-de-ações-e-categorias-de-animação)
4. [Arquitetura técnica](#4-arquitetura-técnica)
5. [Roteiro em entregas](#5-roteiro-em-entregas)
6. [Riscos e decisões que ficam para depois](#6-riscos-e-decisões-que-ficam-para-depois)

---

## 1. Contrato dos artefatos

Uma rodada grava em `simulacao/saidas/<AAAAMMDD-HHMMSS>/`:

| Arquivo | Sempre existe? | Quem grava |
|---|---|---|
| `trace.jsonl` | Sim (pode estar vazio) | `mesa.gravar_trace` |
| `resumo.json` | Sim | `relatorio.escrever` |
| `relatorio.md` | Sim | `relatorio.escrever` (o visualizador não lê) |
| `progresso.log` | Sim | `progresso.py` (o visualizador não lê) |
| `agentes.jsonl` | **Só em rodada com IA** (`--agente`) | `mesa.gravar_conversas` |

O visualizador deve funcionar com `trace.jsonl` + `resumo.json` e tratar `agentes.jsonl` como opcional.
Rodadas antigas guardadas no projeto às vezes não têm `trace.jsonl` (ex.: `2026-12-08_rodada5_c17_c28` só tem
`progresso.log` e `avaliacao.md`): essas aparecem na lista como "sem trace" e não abrem.

### 1.1 `trace.jsonl`: uma linha por ação

Cada linha é `dataclasses.asdict(Registro)` (`mesa.py`). Como vem de um dataclass, **todas as chaves existem
em todas as linhas** (conferido nas 3.106 linhas reais: um único conjunto de chaves). O que muda é se o valor
vem vazio.

| Campo | Tipo | Sempre preenchido? | Significado e uso no visualizador |
|---|---|---|---|
| `dia` | `"AAAA-MM-DD"` | Sim | Dia útil simulado. Só aparecem dias com alguma ação (rodada nova: 38 de 50 dias). |
| `agente` | str | Sim | Chave da pessoa em `pessoas.yaml` (`elisa_souza`). **É a chave para achar a mesa.** |
| `papel` | str | Sim | Nome da **política**, não do grupo do GeCap: `contas_a_pagar`, `ordenador`, `conferente`, `contador`, `conselheiro`, `fiscal`, `operador_retencoes`, `proponente` e **`ociosa`** (beneficiários sem grupo: Ana, Bruno, Lucas). Usar só como rótulo. |
| `acao` | str | Sim | Código da ação (seção 3). Na maioria, o código da transição do workflow. |
| `ref` | str | Quase sempre | `tipo:pk`. Tipos vistos: `processo`, `diaria`, `prestacao`, `reembolso`, `suprimento`, `prestacao_suprimento`, `recolhimento`, `reinf` (`reinf:2026-12`). Vazio em poucas ações sem objeto (11 de 3.106). |
| `caso` | str | Quase sempre | `C01`…`C33`. Vazio em ações de rotina sem caso (ex.: recolhimento que junta retenções de vários casos). |
| `ok` | bool | Sim | `false` = recusada pela tela ou com falha. |
| `estado_antes` | str | Não | Código do estado (`a_empenhar`). Vazio em ações de criação e em ações sem workflow. |
| `estado_depois` | str | Não | Idem. Mudou de estado quando `estado_antes` não é vazio e difere de `estado_depois`. |
| `resposta` | str | Não | Resumo da tela: `"HTTP 200 \| [success] ..."`. Texto livre. |
| `mensagens` | `[[nivel, texto], ...]` | Lista sempre presente, pode ser vazia | Mensagens do Django: `success`, `info`, `warning`, `error`. |
| `erro_servidor` | str | Não | Traceback de erro 500. Não vazio = "bug do sistema" (ícone próprio). |
| `sem_tela` | str | Não | A ação não tem tela que a ofereça. |
| `observacao` | str | Não | Nota do Balcão ou da política. |
| `dados` | objeto | Objeto sempre presente, pode ser `{}` | Chaves vistas: `agente_ia` (true quando a decisão foi de um agente Claude), `arquivo`, `tipo`, `nota_id`, `processo`, `processos`, `retencoes`, `agrupadas`, `sem_guia`, `sem_comprovante`, `km`, `preco`, `valor`, `vencimento`, `saldo_devolvido`, `arquivos`, `desvio`. Tratar como mapa aberto; o HUD mostra pares chave/valor. |

**Ordem dentro do dia.** Não há hora. A ordem das linhas é a ordem real: a mesa entrega as chegadas do dia e
depois cada pessoa trabalha a sua caixa **na ordem de `pessoas.yaml`** (`Mesa.__init__` percorre
`acervo.pessoas`). O visualizador usa o número da linha como relógio fino.

### 1.2 `resumo.json`: um objeto por rodada

| Campo | Sempre? | Uso no visualizador |
|---|---|---|
| `casos` | Sim | Lista para o filtro por caso |
| `dias_uteis`, `periodo` | Sim (`periodo` vazio se a rodada não andou) | Régua de dias, inclusive dias sem ação |
| `motivo_parada` | Sim | Cena final |
| `acoes`, `acoes_falhas` | Sim | Cabeçalho |
| `situacoes`, `achados_por_tipo` | Sim | Placar final |
| `correcoes[]` | Sim | `{caso, titulo, situacao, estado, esperado, detalhes[], defeitos[]}`; `situacao` ∈ `CONFERE`, `DEFEITO_PASSOU`, `DIVERGE`, `TRAVADO`, `NAO_COBERTO`. Dá o **título** do caso e a medalha final. |
| `achados[]` | Sim | `{dia, tipo, descricao, caso, ref, agente}`. **Tem dia e agente**, então vira evento na linha do tempo. Tipos vistos: `contato_externo`, `observacao_agente`, `pergunta_de_regra`, `agente_sem_decisao`, `observacao_do_beneficiario`, `decisao`, `documento_sem_tipo`, `recolhimento_em_atraso`, `erro_servidor`, `sem_tela`, `falha_sem_explicacao`. Os três últimos repetem linhas do trace e devem ser ignorados como evento. |
| `diagnosticos[]` | Sim | Itens parados no fim: `{ref, caso, estado, rotulo, saidas[{transicao, acao, papel, quem_pode[], bloqueios[], tela_mapeada}], notas_sem_ateste[], ultimas_falhas[]}`. Sem dia: valem para o último dia. |
| `recolhimentos[]`, `reinf{}`, `desvio_guia_sem_comprovante` | **Só nas rodadas a partir das retenções** (ausentes na rodada 4) | Opcionais; o MVP não usa |
| `agentes` | Chave sempre presente; `null` sem IA | `{modelos, esforcos?, conversas, expedientes_pulados?, usd, uso_por_papel}`. `esforcos` e `expedientes_pulados` não existem nas rodadas anteriores ao PR #409. Mostrar custo no cabeçalho. |

### 1.3 `agentes.jsonl`: uma linha por conversa de agente (opcional)

`dataclasses.asdict(Conversa)` (`ia.py`), todas as chaves sempre presentes:

| Campo | Significado |
|---|---|
| `dia` | Dia simulado |
| `papel`, `agente` | Política e chave da pessoa |
| `modelo` | Ex.: `claude-opus-5-5` |
| `pedido` | A fila do dia enviada ao agente (texto) |
| `chamadas[]` | Em ordem: `{ferramenta, entrada, saida}`. `entrada` pode ser objeto ou lista vazia. Ferramentas vistas: `detalhar`, `ler_documento`, `registrar_observacao`, `ver_caixa_de_entrada`, `contatar`, `executar_etapa`, `ler_caixa_postal`, `autorizar_pagamento`, `registrar_comprovante` e mais ~30. |
| `resposta` | Texto final do agente (Markdown; mostrar como texto puro) |
| `parada` | `end_turn` em todas as reais |
| `uso` | `{chamadas, entrada, saida, cache_lida, cache_escrita, usd}` |

Não há ligação explícita entre uma conversa e as linhas do trace que ela gerou. A ligação é por
`(dia, agente)`: as linhas do trace desse par com `dados.agente_ia = true` saíram dessa conversa.

### 1.4 Eventos que não estão no trace: derivar ou gravar?

| Evento | Hoje | Proposta |
|---|---|---|
| **Chegada do caso** (`_entregar_chegadas`) | Não é gravada. Só sai no `progresso.log`. | **Gravar** (ver abaixo). Fallback: data e canal do YAML do caso (`chegada.data/canal/de/para`) se o acervo do repositório tiver o caso; senão, a primeira linha do trace daquele caso. |
| **Evento do mundo** (`eventos:` do caso, ex.: NF cancelada pelo emitente no C31) | Não é gravado | **Gravar** junto com as chegadas |
| **Contato externo** (`contatar`) | Já existe: `resumo.achados` tipo `contato_externo`, com `dia` e `agente`; em detalhe, a chamada `contatar` no `agentes.jsonl` | **Derivar**. Nada a mudar |
| **Observação e pergunta de regra** | Já em `resumo.achados` com `dia` e `agente` | **Derivar** |
| **Conversa de agente** (pensando) | `agentes.jsonl` | **Derivar** |
| **Parada / travamento e diagnóstico** | `resumo.motivo_parada` e `resumo.diagnosticos` | **Derivar**. O dia da parada é o último de `resumo.periodo` |

**Decisão: não mexer no `trace.jsonl` nem no `resumo.json`.** O corretor e o relatório leem
`rodada.registros` em memória, e `resumo["acoes"]`, `acoes_falhas` e os achados `falha_sem_explicacao` contam
essas linhas; enfiar chegadas como `Registro` mudaria esses números e o relatório. Em vez disso, gravar **um
arquivo novo e opcional, `cena.json`**, aditivo, que nenhum código atual lê:

```json
{
  "versao": 1,
  "elenco": {"elisa_souza": {"nome": "Elisa Souza", "cargo": "Assistente Administrativo - Contas a Pagar",
                              "grupos": ["FUNCIONARIO(A) CONTAS A PAGAR"], "politica": "contas_a_pagar"}},
  "casos": {"C02": {"titulo": "Vigilância da sede, competência dezembro/2026", "fluxo": "processo",
                    "tipo_pagamento": "CONTAS FIXAS"}},
  "entregas": [
    {"ordem": 0, "dia": "2027-01-06", "tipo": "chegada", "caso": "C02", "canal": "email",
     "de": "isabel_costa", "para": "elisa_souza", "mensagem": "Segue NF e boleto da vigilância de dezembro."},
    {"ordem": 1, "dia": "2027-02-03", "tipo": "evento", "caso": "C31", "evento": "nota_cancelada_pelo_emitente",
     "de": "jardins_da_ilha", "para": "elisa_souza"}
  ]
}
```

Mudança: em `mesa.py`, `_entregar_chegadas` e `_entregar_eventos` passam a anotar cada entrega numa lista
`rodada.entregas` (o `para` é a pessoa que de fato recebeu, depois das regras de redirecionamento: credor ou
recepção vão para contas a pagar); `relatorio.escrever` grava `cena.json` com o elenco de
`acervo.pessoas` e os casos rodados. Fica dentro de `simulacao/`, sem tocar em `apps/`, `commons/` ou
`DjangoProject/`. Teste em `tests/simulacao/`: rodar C01 e conferir uma entrega `chegada` com `para =
elisa_souza`. O `elenco` dentro do arquivo faz a rodada ser autossuficiente: abre certo mesmo depois que o
`pessoas.yaml` mudar, e no upload manual.

Sem `cena.json` (todas as rodadas antigas), o normalizador cai nos fallbacks da tabela acima e mostra um
aviso discreto "chegadas aproximadas".

### 1.5 A linha do tempo normalizada (o que o navegador recebe)

O normalizador (Python, seção 4) junta os arquivos numa lista única de **batidas**, cada uma uma unidade de
animação:

```json
{
  "versao": 1,
  "rodada": {"nome": "20261208-222129", "periodo": ["2027-01-04", "2027-03-12"], "dias_uteis": ["2027-01-04", "..."],
             "motivo_parada": "...", "usd": 0, "com_ia": false, "chegadas_aproximadas": false},
  "elenco": [{"chave": "elisa_souza", "nome": "Elisa Souza", "cargo": "...", "zona": "contas_a_pagar", "mesa": "cp1"}],
  "casos": {"C02": {"titulo": "...", "situacao": "CONFERE", "estado_final": "ARQUIVADO"}},
  "batidas": [
    {"i": 17, "dia": "2027-01-06", "tipo": "chegada", "categoria": "correio", "ator": "mundo",
     "para": "elisa_souza", "caso": "C02", "ref": "", "titulo": "E-mail de Isabel Costa", "detalhe": {"mensagem": "..."}},
    {"i": 18, "dia": "2027-01-06", "tipo": "acao", "categoria": "digitar", "ator": "elisa_souza", "caso": "C02",
     "ref": "processo:3", "ok": true, "acao": "criar_processo", "estado_antes": "", "estado_depois": "a_empenhar",
     "titulo": "criar_processo processo:3", "detalhe": {"resposta": "...", "mensagens": [["success", "..."]]},
     "entrega": null},
    {"i": 25, "tipo": "acao", "acao": "enviar_para_autorizacao", "categoria": "encaminhar",
     "entrega": {"de": "elisa_souza", "para": "diego_farias"}}
  ]
}
```

Regras de montagem:

1. Dias: os de `resumo.periodo` em dias úteis (seg–sex), para o relógio passar também pelos dias vazios.
2. Em cada dia, nesta ordem: entregas (chegadas e eventos); depois, para cada pessoa na ordem do elenco:
   início da conversa do agente (se houver), as linhas do trace dela, os achados dela daquele dia (contato,
   observação, pergunta), fim da conversa. Achados sem `agente` vão para o fim do dia.
3. **Entrega entre mesas**: depois de cada ação sobre um `ref`, a próxima linha do trace com o mesmo `ref`
   diz quem mexe nele a seguir; se for **outra** pessoa, a pasta anda até a mesa dela. Vale também para ações
   que não mudam o estado (o ateste devolve a pasta ao contas a pagar), para que a pasta esteja sempre na mesa
   de quem vai mexer nela. Estado final alcançado (`arquivad*`, `cancelad*`, `encerrad*`, `aceita`,
   `recolhid*`) leva a pasta ao **Arquivo**. Sem próxima pessoa e sem estado final, a pasta fica na mesa (é o
   que aparece no travamento).
4. Fim: uma batida `parada` com `motivo_parada`, uma batida `travado` por item de `diagnosticos` (na mesa do
   primeiro de `quem_pode` da primeira saída, ou na de quem tocou o item por último) e o placar de `correcoes`.
5. Linhas de `achados` dos tipos `erro_servidor`, `sem_tela` e `falha_sem_explicacao` não viram batida: já
   estão no trace.
6. Valores desconhecidos (ação, tipo de achado, chave de `dados`, pessoa fora do elenco) **nunca quebram** a
   montagem: caem na categoria padrão e numa mesa avulsa.

---

## 2. Planta do escritório e elenco

### 2.1 Pessoas reais de `acervo/mundo/pessoas.yaml`

| Chave | Nome | Cargo | Grupo no GeCap | Política na simulação | Ações no trace (todas as rodadas) |
|---|---|---|---|---|---|
| `carla_mendes` | Carla Mendes | Presidente | ORDENADOR(A) DE DESPESA | `proponente` (só propõe diárias) | 35 |
| `diego_farias` | Diego Farias | Diretor Tesoureiro | ORDENADOR(A) DE DESPESA | `ordenador` (autoriza pagamentos) | 226 |
| `elisa_souza` | Elisa Souza | Assistente Administrativo, Contas a Pagar | FUNCIONARIO(A) CONTAS A PAGAR | `contas_a_pagar` | **1.952 (63%)** |
| `fabio_lima` | Fábio Lima | Supervisor Financeiro | SUPERVISOR(A) CONTAS A PAGAR | `conferente` | 133 |
| `gabriela_rocha` | Gabriela Rocha | Contadora | CONTADOR(A) | `contador` | 192 |
| `karen_duarte` | Karen Duarte | Assistente Contábil | OPERADOR(A) DE RETENÇÕES | `operador_retencoes` | 59 |
| `hugo_martins` | Hugo Martins | Conselheiro Fiscal | CONSELHEIRO(A) FISCAL | `conselheiro` | 199 |
| `isabel_costa` | Isabel Costa | Coordenadora Administrativa | FISCAL DE CONTRATO (CT-012, CT-015) | `fiscal` | 88 |
| `joao_pereira` | João Pereira | Analista de TI | FISCAL DE CONTRATO (CT-021, CT-007) | `fiscal` | 20 |
| `ana_ribeiro` | Ana Ribeiro | Agente Fiscal (Florianópolis) | nenhum (beneficiária) | `ociosa` | 98 |
| `bruno_kowalski` | Bruno Kowalski | Agente Fiscal (Delegacia de Lages) | nenhum (beneficiário, suprido) | `ociosa` | 80 |
| `lucas_andrade` | Lucas Andrade | Conselheiro Regional (Blumenau) | nenhum (beneficiário) | `ociosa` | 24 |

Fora do elenco, mas citados nas chegadas e contatos: `secretaria`, `recepcao` e 20 credores de
`credores.yaml` (`vigiatec`, `limpa_sul`, `grafica_desterro`, `construtora_beira_mar`…), mais contatos livres
de `respostas_do_mundo` (`empresa_de_onibus`). Esses viram NPCs do **Mundo Externo**.

### 2.2 Zonas e mesas

Grade de 40 × 24 blocos de 16 px (640 × 384 px lógicos, ampliado por fator inteiro para nitidez). Esquema:

```
 x→ 0         10        20        30       39
 0  ┌──────────────┬───────────────┬───────────────┐
 1  │ MUNDO        │ DIRETORIA     │ CONSELHO      │
 2  │ EXTERNO      │  [Carla]      │ FISCAL        │
 3  │              │  [Diego]      │  [Hugo]  mesa │
 4  │ ✉ Caixa      ├──────┬─  ─────┴──────  ───────┤
 5  │   Postal     │      │                        │
 6  │ ☎ Telefone   │ RECE-│  CONTAS A PAGAR        │
 7  │ 🏦 Banco     │ PÇÃO │  [Elisa] (mesa grande, │
 8  │ 🏛 Receita/  │/PRO- │   pilha de pastas)     │
 9  │   e-CAC      │TOCOLO│  [Fábio] supervisor    │
10  │              │ balc.│           ▤ ARQUIVO    │
11  │ (NPCs de     │      ├────────  ──────────────┤
12  │  credores    │      │  CONTABILIDADE         │
13  │  surgem aqui)├──  ──┤  [Gabriela] [Karen]    │
14  │              │ADMIN.│                        │
15  │              │FISCAIS├───────  ──────────────┤
16  │    porta ═══ │[Isab.]│ AGENTES FISCAIS E     │
17  │              │[João] │ CONSELHEIROS (hot     │
18  │              │       │ desks) [Ana] [Bruno]  │
19  │              │       │ [Lucas]  ☕ copa       │
20  └──────────────┴───────┴───────────────────────┘
```

| Zona | Pessoas | Por quê |
|---|---|---|
| **Mundo Externo / Caixa Postal** (fora da parede, à esquerda) | NPCs: credores, secretaria, empresa de ônibus. Objetos: caixa postal, telefone, banco, Receita/e-CAC | Chegadas (e-mail, protocolo, sistema) saem da caixa postal; `contatar` toca o telefone; `lancar`/`registrar_comprovante` mandam moeda ao banco; `transmitir_reinf` manda envelope à Receita |
| **Recepção / Protocolo** (porta de entrada) | Nenhuma pessoa fixa (`recepcao` e `secretaria`, citados nas chegadas, são NPCs no balcão) | Toda chegada por `protocolo` passa pelo balcão antes de ir à mesa |
| **Contas a Pagar** (centro, maior sala) | Elisa, Fábio | Hub: 63% das ações e quase toda pasta passa por aqui. Fábio ao lado, para a conferência ser um passo curto |
| **Arquivo** (armário dentro de Contas a Pagar) | — | Destino das pastas em estado final |
| **Contabilidade** | Gabriela, Karen | `contabilizar`, retenções, Reinf |
| **Diretoria** | Carla, Diego | Autorização (Diego) e proposta de diárias (Carla) |
| **Conselho Fiscal** | Hugo | Sala separada com mesa de reunião: `aprovar_conselho` |
| **Administrativo / Fiscais de contrato** | Isabel, João | Ateste de notas; Isabel também encaminha 15 das 33 chegadas por e-mail |
| **Agentes fiscais e conselheiros** (hot desks perto da copa) | Ana, Bruno, Lucas | Beneficiários de diárias, reembolso e suprimento; quase sempre "em campo" |

A planta fica em **dados**, `simulacao/visualizador/planta.json` (zonas com retângulos, mesas com posição e
direção, objetos, e o mapa `pessoa → mesa`). Pessoa nova no `pessoas.yaml` sem mesa definida recebe uma mesa
pela regra de grupo: ORDENADOR → Diretoria; FUNCIONARIO/SUPERVISOR CONTAS A PAGAR → Contas a Pagar;
CONTADOR/OPERADOR DE RETENÇÕES → Contabilidade; CONSELHEIRO FISCAL → Conselho; FISCAL DE CONTRATO →
Administrativo; sem grupo → hot desk. Acabaram as mesas: banquinho avulso no corredor. Assim nenhuma rodada
deixa de abrir por causa do elenco.

---

## 3. Catálogo de ações e categorias de animação

### 3.1 Ações reais

Do código: as transições mapeadas no Balcão (`Balcao.ACOES_MAPEADAS`, `ACOES_VERBAS_MAPEADAS`), as ações
literais de `balcao_retencoes.py` e as de progresso da mesa (`ACOES_DE_PROGRESSO`). Dos artefatos: o conjunto
abaixo, com contagem nas rodadas guardadas (3.106 linhas) e na rodada nova sem IA (622 linhas).

| `acao` | Quem faz (política) | Guardadas | Nova |
|---|---|---|---|
| `anexar_documento` | contas_a_pagar | 282 | 49 |
| `registrar_comprovante` | contas_a_pagar | 276 | 43 |
| `autorizar` | ordenador, proponente | 235 | 50 |
| `enviar_para_autorizacao` | contas_a_pagar | 206 | 43 |
| `lancar` | contas_a_pagar | 205 | 44 |
| `conferir` | conferente | 196 | 41 |
| `aprovar_conselho` | conselheiro | 191 | 41 |
| `contabilizar` | contador | 180 | 41 |
| `arquivar` | contas_a_pagar | 172 | 41 |
| `avancar_para_pagamento` | contas_a_pagar | 144 | 25 |
| `empenhar` | contas_a_pagar | 143 | 25 |
| `criar_processo` | contas_a_pagar | 133 | 23 |
| `registrar_nota_fiscal` | contas_a_pagar | 131 | 23 |
| `atestar_nota` | fiscal (às vezes contas_a_pagar) | 126 | 23 |
| `revisar` | contas_a_pagar | 50 | 10 |
| `enviar_para_pagamento` | contas_a_pagar | 50 | 10 |
| `cadastrar_diaria` | beneficiário, ordenador | 47 | 9 |
| `solicitar` | beneficiário, ordenador | 40 | 8 |
| `lancar_despesa` | suprido | 39 | 7 |
| `anexar_comprovantes` | beneficiário | 29 | 6 |
| `encerrar` | beneficiário | 29 | 6 |
| `aceitar` | contas_a_pagar | 26 | 6 |
| `registrar_recolhimento` | operador_retencoes | 22 | — |
| `confirmar_recolhimento` | operador_retencoes | — | 10 |
| `pedir_reembolso` | beneficiário | 19 | 4 |
| `informar_calculo` | contas_a_pagar | 18 | 4 |
| `anexar_guia` | operador_retencoes | 16 | 9 |
| `agrupar_retencoes` | operador_retencoes | 12 | 4 |
| `conceder_suprimento` | contas_a_pagar | 11 | 2 |
| `enviar` | beneficiário | 10 | 2 |
| `anexar_documentos_diaria` | beneficiário, ordenador | 9 | 2 |
| `aprovar` | contas_a_pagar | 9 | 2 |
| `gerar_lote_reinf` | operador_retencoes | 9 | 3 |
| `transmitir_reinf` | contador | 9 | 3 |
| `cancelar` | contas_a_pagar | 6 | 2 |
| `recusar_autorizacao` | ordenador | 6 | — |
| `desfazer_lancamento` | contas_a_pagar | 5 | 1 |
| `pautar_conselho` | contas_a_pagar | 4 | — |
| `recusar_conselho` | conselheiro | 4 | — |
| `devolver_para_correcao` | contas_a_pagar | 3 | — |
| `recusar_contabilizacao` | contador | 3 | — |
| `corrigir_capa` | contas_a_pagar | 1 | — |

`registrar_recolhimento` foi renomeado para `confirmar_recolhimento` no código atual: a tabela de categorias
aceita os dois. Como a `acao` é, na maioria, o código da transição do YAML do workflow, ações novas vão
aparecer quando o workflow mudar (ex.: `cancelar_por_vinculo` já aparece nos diagnósticos). Por isso a
classificação tem uma tabela explícita **e** uma regra de reserva por prefixo.

Eventos que não são ações também têm categoria: chegada, evento do mundo, contato externo, observação,
pergunta de regra, conversa do agente, item travado e parada.

### 3.2 Oito categorias

A categoria vem, nesta ordem de prioridade: (1) `erro_servidor` não vazio → **Bug**; (2) `ok = false` →
**Recusa**; (3) tabela; (4) prefixo; (5) padrão **Encaminhar**.

| # | Categoria | Ações e eventos | Animação na mesa | Ícone/balão | Som (opcional, desligado por padrão) |
|---|---|---|---|---|---|
| 1 | **Correio** | chegada, evento do mundo | Envelope (e-mail), pacote (protocolo) ou tela (sistema) sai da Caixa Postal, passa pela Recepção se for protocolo e cai na mesa de destino | ✉ | plim |
| 2 | **Digitar** | `criar_processo`, `registrar_nota_fiscal`, `cadastrar_diaria`, `solicitar`, `pedir_reembolso`, `conceder_suprimento`, `lancar_despesa`, `informar_calculo`, `corrigir_capa`, `revisar`; prefixos `cadastrar_`, `criar_`, `registrar_nota`, `informar_`, `corrigir_` | Avatar digita (mãos alternando, monitor piscando) | ⌨ | teclado |
| 3 | **Anexar** | `anexar_documento`, `anexar_comprovantes`, `anexar_documentos_diaria`, `anexar_guia`; prefixo `anexar_` | Folha voa para a pasta, clipe | 📎 | papel |
| 4 | **Carimbar** (aprovar) | `autorizar`, `atestar_nota`, `conferir`, `contabilizar`, `aprovar_conselho`, `aprovar`, `aceitar`, `encerrar`; prefixos `aprovar`, `autorizar`, `atestar`, `aceitar`, `conferir` | Braço sobe e desce, carimbo verde na pasta | ✔ | tum |
| 5 | **Dinheiro** | `empenhar`, `lancar`, `registrar_comprovante`, `enviar_para_pagamento`, `confirmar_recolhimento`, `registrar_recolhimento`, `agrupar_retencoes` | Moeda sai da mesa para o Banco (no `empenhar`, cofrinho que "reserva") | $ | moeda |
| 6 | **Encaminhar** | `enviar_para_autorizacao`, `avancar_para_pagamento`, `enviar`, `pautar_conselho`, `arquivar`, `gerar_lote_reinf`, `transmitir_reinf` e o padrão | Pasta anda até a próxima mesa (regra de entrega da seção 1.5); `arquivar` vai ao Arquivo; `transmitir_reinf` vai à Receita | ➜ | passos |
| 7 | **Recusa / Bug** | `ok = false`; `recusar_*`, `devolver_*`, `desfazer_*`, `cancelar*`; `erro_servidor` | Recusa: avatar balança a cabeça, balão vermelho ✖, pasta volta. Bug (`erro_servidor`): fumacinha no monitor e ⚠ piscando | ✖ / ⚠ | buzina curta |
| 8 | **Conversa** (externo e pensamento) | `contato_externo` (telefone toca, NPC do credor aparece no Mundo Externo), conversa de agente Claude (balão "…" enquanto dura), observação e pergunta de regra (balão "!" e "?"), item travado e parada (Zzz e cadeado sobre a pasta parada) | Varia pelo subtipo, mesmo conjunto de sprites de balão | ☎ … ! ? Zzz | toque |

Toda batida mostra no HUD o texto exato: `acao`, `ref`, estados (rótulo legível quando houver), `resposta`,
`mensagens` com a cor do nível, `observacao`, pares de `dados`, e o traceback recolhido (abre ao clicar) se
houver `erro_servidor`. Batidas com `dados.agente_ia` ganham um selo "IA" no balão.

---

## 4. Arquitetura técnica

### 4.1 Recomendação: Canvas 2D puro, sem framework, sem build

| Opção | Prós | Contras | Veredito |
|---|---|---|---|
| **Canvas 2D + ES modules** | Zero dependência, zero build, abre direto do servidor estático; ~1–2 mil linhas de JS legível; pixel-art nítido com `imageSmoothingEnabled = false` | Escrevemos o laço de animação e o tween à mão (umas 80 linhas) | **Escolhido** |
| Phaser 3 (arquivo local) | Tilemaps, tweens, câmera prontos | ~1 MB de JS no repositório ou CDN; API grande para um palco fixo de uma tela; versão a manter | Não vale para um mapa só, sem física nem rolagem |
| DOM/CSS (divs animadas) | Fácil de inspecionar | Pixel-art e muitas animações simultâneas ficam travados | Só o HUD usa DOM |

O palco é uma tela fixa (sem rolagem), com ~12 avatares e poucas pastas em movimento: Canvas puro dá conta
com folga. O HUD (caixa de diálogo, linha do tempo lateral, controles) é DOM comum, com `textContent`.

### 4.2 Sprites e tileset: desenhados em código

- Cada sprite é uma lista de strings de 16 × 16 caracteres com uma paleta de ~16 cores (ex.: `'.'`
  transparente, `'k'` contorno, `'s'` pele...). `sprites.js` converte em `OffscreenCanvas` uma vez, no início.
  São arquivos de texto, revisáveis no diff, autoria nossa, sob a GPL-3.0 do repositório. Nenhum binário.
- Avatares: um corpo-base com 2 quadros (parado/andando) por 4 direções, e variação por pessoa em cor de
  cabelo, pele, roupa e acessório (gravata para a diretoria, óculos para a contabilidade, colete para os
  agentes fiscais), definida em `planta.json`. Doze pessoas distintas sem desenhar doze sprites.
- Tiles: piso de madeira, carpete, parede, porta, mesa, cadeira, monitor, armário, planta, bebedouro,
  caixa postal, telefone. Ícones dos balões em 8 × 8.
- Estilo: RPG 2D top-down genérico, com sprites originais. **Não** usar recursos do RPG Maker (o RTP é
  licenciado só para quem usa o programa) nem copiar a arte de jogo nenhum.
- Se um dia quisermos arte melhor: pacotes CC0 (domínio público, compatíveis com a GPL-3.0), com o arquivo de
  licença guardado em `static/sprites/LICENCAS.md`. Fica fora do MVP.

### 4.3 Servidor: biblioteca padrão do Python, sem Django

`python -m simulacao.visualizador` sobe um `http.server` (stdlib) que:

- serve `static/` (HTML, CSS, JS, `planta.json`);
- `GET /api/rodadas`: lista as pastas de `simulacao/saidas/` (e de outras com `--pasta`, repetível), mais
  recentes primeiro, com casos, período, parada, custo e quais arquivos existem;
- `GET /api/rodadas/<nome>`: devolve a linha do tempo normalizada (seção 1.5);
- `POST /api/normalizar`: upload manual. Recebe o texto dos arquivos num JSON (limite 20 MB), normaliza em
  memória e devolve a linha do tempo. **Nada é gravado em disco.**

Por que Python e não normalizar no navegador: o normalizador fica testável com o `pytest` que o CI da
`simulacao` já roda, lê o `pessoas.yaml` e os casos do acervo com o PyYAML que já está instalado, e não
importa Django (não precisa de banco nem de settings; sobe em menos de 1 s). O JS só toca a linha do tempo.

Segurança:

- O `<nome>` da rodada é validado contra a lista do próprio servidor (nada de caminho vindo da URL), só os
  arquivos `trace.jsonl`, `resumo.json`, `agentes.jsonl` e `cena.json` são lidos, e o servidor escuta em
  `127.0.0.1` por padrão.
- Respostas com `Content-Type: application/json` e cabeçalho
  `Content-Security-Policy: default-src 'self'; img-src 'self' data: blob:; object-src 'none'`. Sem script
  inline e sem `eval`.
- No navegador, todo texto vindo dos artefatos vai por `textContent` ou `fillText` do Canvas. Proibido
  `innerHTML`, `insertAdjacentHTML`, `outerHTML` e `document.write` no código do visualizador; um teste
  procura essas palavras em `static/js/` e falha se achar.
- A `resposta` do agente vem em Markdown: mostrada como texto puro, com quebras de linha preservadas por CSS
  (`white-space: pre-wrap`).

### 4.4 Árvore de arquivos

```
simulacao/visualizador/
├── PLANO.md                 # este documento
├── README.md                # como abrir, controles, como acrescentar mesa/pessoa
├── __init__.py
├── __main__.py              # python -m simulacao.visualizador [--porta 8765] [--pasta DIR]... [--host 127.0.0.1]
├── servidor.py              # http.server: estáticos + /api/rodadas + /api/rodadas/<nome> + POST /api/normalizar
├── artefatos.py             # leitura tolerante dos arquivos (linhas inválidas viram aviso, não erro)
├── normalizar.py            # junta trace + resumo + agentes + cena → linha do tempo (seção 1.5)
├── categorias.py            # tabela acao → categoria + regra por prefixo + prioridade ok/erro
├── planta.json              # zonas, mesas, objetos, pessoa → mesa, aparência de cada avatar
└── static/
    ├── index.html
    ├── estilo.css
    └── js/
        ├── principal.js     # início: lista de rodadas, upload, liga palco + reprodutor + HUD
        ├── dados.js         # fetch da API e envio do upload; confere "versao"
        ├── reprodutor.js    # relógio do playback: play/pause, passo ±1, velocidade, filtro, pular dia
        ├── palco.js         # Canvas: desenha mapa, mesas, avatares, pastas em trânsito, balões
        ├── animacoes.js     # uma função por categoria (seção 3.2) + versão "reduzida"
        ├── sprites.js       # pixel-art em texto → OffscreenCanvas
        ├── mapa.js          # planta.json → tiles e coordenadas
        └── hud.js           # caixa de diálogo, linha do tempo lateral, cabeçalho e placar (só textContent)

tests/simulacao/
├── test_visualizador_normalizar.py   # contrato: rodada sem IA gerada no teste + amostras reais reduzidas
├── test_visualizador_servidor.py     # lista, path traversal recusado, upload não grava em disco, CSP
└── dados_visualizador/               # recortes pequenos de rodadas reais (rodada 4 com IA; rodada sem IA)
```

Fora da pasta, só o que for do simulador: `mesa.py` e `relatorio.py` para gravar o `cena.json` (seção 1.4).
Nada em `apps/`, `commons/`, `DjangoProject/`, `templates/` nem no `requirements*.txt`. Se for desejado,
um `manage.py visualizar` fino em `simulacao/management/commands/` só chama o mesmo `main()`, mas não é
necessário.

### 4.5 Como abrir no Codespaces

```bash
python manage.py simular C01 C09            # gera uma rodada (sem IA, custo zero)
python -m simulacao.visualizador            # sobe em http://127.0.0.1:8765
```

O Codespaces detecta a porta e oferece "Abrir no navegador"; a porta fica privada (só a conta dona do Codespace). Para
ver rodadas guardadas da pasta do projeto, copie a pasta da rodada para `simulacao/saidas/` ou use
`--pasta caminho/para/rodadas`, ou arraste os arquivos para a tela (upload). Opcional: acrescentar a porta
8765 ao `forwardPorts` do `devcontainer.json`, que é da raiz e por isso fica fora do MVP.

### 4.6 Tela e controles

```
┌───────────────────────────────────────────────┬─────────────────────┐
│ Rodada ▾  [⏮][◀][▶/⏸][▶|][⏭ dia]  vel 1× ▾   │ LINHA DO TEMPO      │
│ Caso: todos ▾  ☐ reduzir animações   Seg 11/01│ 11/01 ✉ C02 chegou  │
├───────────────────────────────────────────────┤ 11/01 ⌨ Elisa cria  │
│                                               │   processo:3        │
│            PALCO (Canvas, escritório)         │ 11/01 ➜ processo:3  │
│                                               │   → Diego           │
│                                               │ ▸ (clique pula)     │
├───────────────────────────────────────────────┤                     │
│ ┌ Elisa Souza · Contas a Pagar ─────────────┐ │                     │
│ │ criar_processo processo:3 (C02)           │ │                     │
│ │ — → A EMPENHAR   ✔ OK                     │ │                     │
│ │ [success] Processo cadastrado com sucesso │ │                     │
│ └───────────────────────────────────────────┘ │                     │
└───────────────────────────────────────────────┴─────────────────────┘
```

- **Play/pause** (espaço), **passo** ±1 (← →), **próximo dia** (↓), início/fim.
- **Velocidade** 0,5×, 1×, 2×, 4×, 8×. Base de 700 ms por batida: a rodada completa sem IA (~700 batidas)
  leva ~8 min em 1× e ~1 min em 8×. Dias vazios passam em 300 ms.
- **Filtro por caso**: as batidas de outros casos somem do HUD e o palco mostra só as pastas do caso
  escolhido (avatares continuam). O `?caso=C02` na URL também funciona.
- **Reduzir animações**: sem deslocamento (a pasta aparece direto na mesa de destino com um realce), sem
  piscar; ligado sozinho se o navegador declarar `prefers-reduced-motion`.
- Clicar numa linha da linha do tempo ou numa mesa leva o reprodutor àquela batida ou à próxima ação
  daquela pessoa.
- No fim: placar por caso (`CONFERE` 🏅, `DEFEITO_PASSOU` ⚠, `DIVERGE` ≠, `TRAVADO` 🔒) e custo.

---

## 5. Roteiro em entregas

Cada entrega é um PR pequeno para a `simulacao`, partindo da ponta atual (sem empilhar), com testes em
`tests/simulacao/` e verde no CI.

| # | Entrega | Conteúdo | Pronto quando |
|---|---|---|---|
| **1** | **Normalizador e contrato** | `artefatos.py`, `categorias.py`, `normalizar.py`, `planta.json` (só zonas e pessoa → mesa) e um `python -m simulacao.visualizador --json <pasta>` que imprime a linha do tempo. Fallbacks para rodada sem `agentes.jsonl` e sem `cena.json` | Testes: rodada C02 sem IA gerada no teste; recorte real da rodada 4 (com IA); toda `acao` real tem categoria; ação desconhecida não quebra; ordem dentro do dia segue `pessoas.yaml`; entrega A → B calculada |
| **2** | **`cena.json` na rodada** | `mesa.py` anota `rodada.entregas`; `relatorio.py` grava `cena.json`; normalizador passa a usá-lo e deixa de marcar "chegadas aproximadas" | Teste: C01 produz entrega `chegada` para `elisa_souza`; `trace.jsonl` e `resumo.json` idênticos aos de antes (mesmas chaves e contagens); suíte `tests/simulacao` verde |
| **3** | **Servidor e reprodutor textual** | `servidor.py`, `index.html`, `dados.js`, `reprodutor.js`, `hud.js`: lista de rodadas, upload, linha do tempo lateral, caixa de diálogo, controles (play, passo, velocidade, filtro). Ainda sem Canvas | Testes do servidor (lista, traversal recusado, upload sem gravar, CSP, JSON). Teste que procura `innerHTML` no JS. No Codespaces, uma rodada real toca do início ao fim só em texto |
| **4** | **Escritório estático** | `sprites.js`, `mapa.js`, `palco.js`: tiles, zonas com placa, mesas e avatares parados com nome; destaque na mesa de quem age em cada batida; ícone da categoria em balão | Abre a rodada nova (33 casos) e a rodada 4 com IA, todo mundo na mesa certa; pessoa fora da planta senta no hot desk |
| **5** | **Animação completa** | `animacoes.js`: as 8 categorias, pastas andando entre mesas e para o Arquivo, NPCs no Mundo Externo, telefone, banco, balão "…" das conversas de IA, cadeado/Zzz no travamento, placar final, modo reduzido | Revisão visual numa rodada real; teste de fumaça opcional com o Playwright já instalado (carregar, dar play, sem erro no console) |

Situação: entregas 1 (normalizador, categorias, planta e CLI), 2 (`cena.json` gravado pela rodada) e 3
(servidor e player em texto) e 4 (escritório em Canvas) feitas, com testes em
`tests/simulacao/test_visualizador_*.py`. Próxima: entrega 5. Os sprites ficam em `static/sprites/sprites.json`
(dados, testáveis em Python) e não dentro do `sprites.js`.
No upload, o corpo é JSON com o texto de cada arquivo (não multipart): mais simples e sem o módulo `cgi`,
removido no Python 3.13.

As entregas 1 e 2 são independentes e podem ir em qualquer ordem; o resto é sequencial. Do 1 ao 3 já dá uma
ferramenta útil (reprodutor textual com filtro), mesmo antes do mapa.

---

## 6. Riscos e decisões que ficam para depois

- **Ordem fina dentro de uma conversa de IA.** O MVP põe os achados de uma pessoa depois das ações dela no
  dia. A ordem exata existe em `agentes.jsonl` (`chamadas` em sequência) e pode ser usada depois para
  intercalar "ligou para o credor" entre duas ações.
- **Rótulos de estado.** O trace traz o código (`a_pagar_autorizado`), não o rótulo. O MVP mostra o código
  formatado ("A pagar autorizado"). Rótulo oficial exigiria ler o YAML do workflow; fica para depois.
- **Rodadas grandes.** Uma rodada com IA chega a ~1.000 linhas; o JSON normalizado fica abaixo de 2 MB.
  Sem problema para o MVP.
- **Ao vivo e disparo pela tela** continuam fora do escopo, como decidido. O formato de batidas foi pensado
  para servir também a um modo ao vivo no futuro (as mesmas batidas chegariam por streaming).
- **Áudio**: desligado por padrão e com sons gerados em código (Web Audio), sem arquivos.
