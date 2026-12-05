# Plano de Correção Sequencial — Módulo de Retenções

Revisão 2 (2026-12-04): incorpora as decisões de negócio sobre permissões por ação (D1) e sobre o
recolhimento por código de imposto × competência (D3/D4). Ver [Decisões](#decisoes).

Base: diagnóstico do módulo de retenções feito em 2026-12-03 (fluxo `docs/fluxos/retencoes.md`
confrontado com o código e com o [Registro de Defeitos Conhecidos](bugs_conhecidos.md)).

**Critério de ordenação:** dentro de cada bloco de prioridade, começa-se pelo item mais simples e de
menor raio de impacto. Cada etapa só começa quando a anterior está verde, porque várias falhas
se mascaram (ex.: BUG-031 só aparece depois de corrigido o BUG-004).

**Situação de partida:** nenhum usuário além do superusuário acessa o módulo; o agrupamento quebra
em dois pontos (HTTP 500); o processo de impostos nunca passa no turnpike; a anexação mensal não
tem tela; a EFD-Reinf gera XML com lacunas.

---

## Andamento

**Release A (etapas 0–4): implementada em 2026-12-04**, na branch de trabalho, pendente de deploy.

| Etapa | Resultado | Commit |
|---|---|---|
| 0 | BUG-043 a BUG-051 registrados com testes reprodutores; nova suíte `tests/fluxos/test_reinf.py` | `c4dafb7` |
| 1 | BUG-016 corrigido. Também: `pagamentos:processo_detail` (inexistente) → `process_detail` — **o painel de retenções dava 500 sempre que havia dados** (estava sob o BUG-001) | `4cb3f65` |
| 2 | BUG-004 e BUG-048 corrigidos; teste de integridade (AST) contra `status_choice` nos catálogos renomeados. O agrupamento passa a informar a forma de pagamento (`GERENCIADOR/BOLETO BANCÁRIO`), obrigatória em `Processo` e antes mascarada pelo BUG-004 | `e06d7e0` |
| 3 | BUG-031 fechado alinhando a documentação (destino = detalhe do processo) | `38702cb` |
| 4 | BUG-014 fechado: 5 permissões por ação, grupo `OPERADOR(A) DE RETENÇÕES`, matriz de permissões e docs de governança | `e427858` |

**Defeitos revelados durante a execução** (registrados, não corrigidos nesta release):

| ID | Título | Impacto na Release A |
|---|---|---|
| BUG-052 (S1) | Cadastro de nota fiscal e retenções sem rota: a aba "Liquidações e retenções" quebra nos status editáveis | **Corrigido** (ver abaixo). |
| BUG-053 (S1) | Concessão de suprimento: campo `tipo_de_pagamento` inexistente e `forma_pagamento` ausente | **Corrigido**: campo `tipo_pagamento` e forma `CARTÃO PRÉ-PAGO` (ver `suprimento_fundos.md` §2). |
| BUG-055 (S1) | Agrupamento de verbas indenizatórias sem `forma_pagamento` (mesmo defeito do BUG-053) | **Corrigido**: forma padrão `REMESSA BANCÁRIA`; junto, alinhadas as rotas `processo_verbas_*` (nomes registrados na `main` em paralelo) e os cards do hub de verbas (parte do BUG-002) que impediam concluir o fluxo. |
| BUG-001/002/003 (S1) | Nomes de URL inexistentes em pagamentos, diárias/verbas e prestação de suprimentos (HTTP 500 após transições) | **Corrigidos** fora do escopo de retenções; ver resumo abaixo. |
| BUG-054 (S2) | Botão "Gerar Lote" da Reinf envia `MM/AAAA` e a action só aceita `AAAA-MM` (400) | **Corrigido** no item 9.6 (Release C). |

**BUG-052 corrigido** (pré-requisito do deploy da Release A): as duas actions da tela fiscal
foram roteadas em `pagamentos` e revisadas, pois nunca haviam executado. Além das rotas:
documentos comuns (não boleto) passam a poder ser marcados como nota; o salvamento valida
emitente, fiscal, códigos, beneficiários, valores negativos e total retido > bruto, de forma
atômica; série, código de serviço INSS e isenção deixam de ser apagados a cada salvamento; a
competência é recalculada quando a emissão muda; retenções já agrupadas ficam imutáveis por essa
tela (409). Cobertura: `tests/fluxos/test_notas_fiscais_retencoes.py` (33 testes, inclusive o
ponta a ponta tela → painel → agrupamento) e 3 linhas novas na matriz de permissões.

**BUG-011 corrigido:** `FUNCIONARIO(A) CONTAS A PAGAR` e `SUPERVISOR(A) CONTAS A PAGAR` recebem
`pagamentos.pode_editar_processos_pagamento` no `setup_headstart`, como já previam a matriz e o
catálogo de permissões. Sem isso nenhum perfil canônico criava/editava processos nem registrava
notas fiscais e retenções. A matriz de permissões passou a cobrir as 16 rotas do hub de edição.

**BUG-001, BUG-002 e BUG-003 corrigidos:** todas as referências a nomes de URL inexistentes
foram alinhadas às rotas registradas (redirects pós-transição, filas de revisão, painéis e
botões). Junto: rotas do painel/APIs de comprovantes, painel de lançamento bancário refeito conforme a view (instruções por forma de
pagamento, marcar/desfazer lançamento), formulário de "Nova Reunião" com os campos exigidos pela
action e `list_url` do registro de verbas com namespace. O teste de
integridade de rotas passou a detectar nomes guardados para `reverse()` posterior
(`*_url`/`*_view` em dicionários e kwargs).

**BUG-009, BUG-010 e BUG-017 corrigidos** (com BUG-032, BUG-034 e BUG-037, na mesma action):
a vinculação de comprovantes grava o `tipo`, define a data de pagamento antes da transição (o
processo fica selado depois), valida o `temp_path` contra o padrão do fatiamento (antes era
possível anexar qualquer arquivo do storage), recusa comprovante cujo arquivo sumiu e responde
JSON para recusa do turnpike e processo inexistente. O ateste de NF ganhou rota e botão no painel
de liquidações (fiscal designado ou backoffice; bloqueado após o pagamento; usuário sem vínculo
não atesta nota sem fiscal). A tela de reuniões do conselho usa os campos reais do modelo.

**Deploy da Release A:** `migrate` (cria as 5 permissões) → `setup_headstart` (atenção ao
`permissions.clear()` dos grupos canônicos, ver Etapa 4) → atribuir o grupo
`OPERADOR(A) DE RETENÇÕES` aos usuários do setor fiscal.

**Release B (etapas 5–8): implementada em 2026-12-05**, na branch de trabalho, pendente de deploy.

| Etapa | Resultado |
|---|---|
| 5 | Testes corrigidos (Fase 0). Decisão: validadores de valor ficam no campo e no endpoint (aplicados em `full_clean()`); **sem** `CheckConstraint` no banco. Duplicidade de NF sem série é permitida (série opcional). |
| 6 | BUG-015, BUG-045 e BUG-050 fechados. `DocumentoPagamentoImposto` reestruturado como recolhimento por código × competência (migrações `retencoes` 0005/0006; a 0005 falha se houver registros no formato antigo). Agrupamento em blocos; D8 (retenção tardia) implementada; anexação por recolhimento; turnpike e painel pelo recolhimento. CSV mensal e ordens 97–99 removidos. |
| 7 | BUG-043 e BUG-049 fechados: visão `recolhimento` com modal de anexação; Recolhimentos e EFD-Reinf no menu. Teste de integridade "toda action POST tem formulário" — revelou **BUG-056** (13 actions da esteira sem formulário, fora do módulo de retenções). |
| 8 | BUG-044 fechado (D5: ciclo guardado A RETER → AGRUPADA → RECOLHIDA, backfill na migração 0007). Filtro "tem retenção" da conferência alinhado (`!= RECOLHIDA`). |

**Antes do deploy da Release B:** em produção, `DocumentoPagamentoImposto.objects.count()` deve ser 0 (senão a migração 0005 para com mensagem) e levantar processos de IMPOSTOS existentes sem recolhimento (`Processo.objects.filter(tipo_pagamento__tipo_pagamento="IMPOSTOS", recolhimento_imposto__isnull=True)`): o turnpike passa a exigi-lo.

**Release C (bloco 3), parcial: implementada em 2026-12-05**, na branch de trabalho, pendente de deploy.

| Item | Resultado |
|---|---|
| 9.1 | **Pendente.** XSDs oficiais não versionados no repositório; os testes conferem a estrutura por XPath. |
| 9.2 | `settings.REINF_TP_AMB` (variável de ambiente, padrão `2`). **Produção deve definir `REINF_TP_AMB=1`.** |
| 9.3 | Atributo `Id` em `evtServTom`/`evtRetPJ`: `ID` + `1` + CNPJ do contribuinte (14) + `AAAAMMDDHHMMSS` + sequencial (5), único dentro do lote. BUG-047 fechado. |
| 9.4 | D6 (paliativo): retenção série 4000 cujo beneficiário é PF recusa a geração do lote com mensagem citando o R-4010. BUG-046 fechado; R-4010 (`evtRetPF`) segue pendente. |
| — | BUG-051 fechado: R-4020 grava o CNPJ do prestador em `idePJ/cnpjPrestador` e o R-2010 ganhou `ideEstab/idePrestServ/cnpjPrestador`. |
| 9.5 | **Pendente** (D7, validar com a contabilidade). |
| 9.6 | BUG-054 fechado: `_parse_competencia_post` aceita `MM/AAAA` (o que o painel envia) e `AAAA-MM`. |
| 9.7 | Fora do escopo (transmissão segue placeholder). |

**Verificação ponta a ponta pela interface (2026-12-05)**, da tela "Liquidações e retenções" até o
agrupamento, no navegador. Revelou dois defeitos no script da tela, que os testes com o cliente do
Django não alcançavam (eles postam o JSON direto no endpoint):

- o modelo de linha de retenção e a barra "Salvar Todos e Sair" estavam fora de qualquer `{% block %}`
  e não eram renderizados: "Adicionar Imposto" não fazia nada e o script quebrava ao carregar — **não
  era possível registrar a primeira retenção de uma nota pela interface**;
- o CPF/CNPJ de emitente e beneficiário era buscado em `/api/credor/<id>/` (404); a rota é
  `cadastros:api_dados_credor`.

Ambos corrigidos; cobertura em `tests/e2e/test_tela_fiscal_retencoes.py` (o JSON montado pelo script
é enviado ao endpoint real e a retenção é agrupada).

## Visão geral

| Etapa | Item | Sev. | Esforço | Migração | Decisão de negócio | Release |
|---|---|---|---|---|---|---|
| 0 | Registrar achados novos como `known_bug` | — | 2 h | não | não | A |
| 1 | BUG-016 — redirect da revisão + correções triviais de doc | S1 | 15 min | não | não | A |
| 2 | BUG-004 — `status_choice` → `opcao_status` (5 ocorrências, 3 módulos) | S1 | 1 h | não | não | A |
| 3 | BUG-031 — destino do redirect após agrupar (corrige-se a **doc**) | S4 | 15 min | não | ~~D2~~ decidido | A |
| 4 | BUG-014 — **overhaul de permissões** (por ação) + grupo `OPERADOR(A) DE RETENÇÕES` | S1 | 1 dia | sim (opções do model) | ~~D1~~ decidido · D9 | A |
| 5 | Testes unitários de `retencoes` desatualizados + constraints de valor | — | 0,5–1 dia | sim (CheckConstraint) | não | B |
| 6 | BUG-015 — **recolhimento por código × competência** (1 guia + comprovante + relatório) | S1 | 2–3 dias | sim (estrutura) | ~~D3, D4~~ decididos · D8 | B |
| 7 | Tela de anexação por recolhimento + link do painel Reinf | S1* | 1 dia | não | não | B |
| 8 | Ciclo de status da retenção | S3* | 0,5–1 dia | sim (dados) | **D5** | B |
| 9 | EFD-Reinf (XSD, R-4010, `tpAmb`, `Id`, competência) | S2* | 1–2 semanas | não | **D6, D7** | C |
| 10 | Consolidação da documentação | S4 | 0,5 dia | não | não | contínuo |

\* severidade proposta para os achados ainda não registrados (ver Etapa 0).

**Releases:** **A** destrava o acesso e o agrupamento (etapas 0–4, deploy único, porque sem a etapa 4
nenhum usuário comum chega ao módulo). **B** fecha o ciclo de recolhimento (5–8). **C** torna a Reinf
confiável (9).

---

## Etapa 0 — Rede de segurança

**Por quê primeiro:** o plugin `known_bug` usa `xfail(strict=True)`. Com cada falha registrada, a
correção é *comprovada* pela própria suíte: o teste vira `XPASS` e a suíte falha até se remover o
marcador. Sem isso, as correções das etapas 7–9 não têm verificação automática.

Registrar em `tests/known_bugs.py`, cada um com um teste reprodutor em `tests/fluxos/test_retencoes.py`:

| ID proposto | Título | Sev. | Teste reprodutor |
|---|---|---|---|
| BUG-043 | Anexação mensal de documentos sem formulário na interface | S1 | Nenhum template contém `{% url 'retencoes:anexar_documentos_retencoes_action' %}` |
| BUG-044 | Status da retenção nunca sai de "A RETER" | S3 | Após agrupar e anexar, `retencao.status` continua "A RETER" |
| BUG-045 | Coluna "documentação completa" do painel sempre falsa | S3 | Após anexar, painel `?visao=individual` mostra `documentacao_completa=False` (mesma causa do BUG-015) |
| BUG-046 | Reinf: beneficiário PF classificado como R-4010 mas emitido em XML R-4020 (`evtRetPJ`) | S2 | Retenção S4000 de credor PF aparece em `Federais_R4020/*.xml` |
| BUG-047 | Reinf: `tpAmb` fixo em 2 e evento sem atributo `Id` | S2 | XML gerado não tem `Id` e sempre tem `tpAmb=2` |
| BUG-048 | Ações de pendência em lote usam `status_choice` em `StatusChoicesPendencias` (mesma causa do BUG-004) | S2 | POST em ação de lote de pendência → 500 |
| BUG-049 | Painel Reinf sem acesso pelo menu | S4 | Sidebar não referencia `retencoes:reinf_list` |
| BUG-050 | Agrupamento aceita retenções de códigos e/ou competências diferentes num mesmo processo (viola a regra 1 código × 1 competência = 1 recolhimento) | S2 | Selecionar INSS-02/2026 e IRRF-02/2026 → um único processo é criado |

**Aceite:** `pytest tests` continua verde, com os novos bugs como `xfailed`; registro regenerado.

---

## Bloco 1 — Destravar acesso e agrupamento (Release A)

### Etapa 1 — BUG-016: redirect da preparação de revisão

| | |
|---|---|
| **Onde** | `apps/retencoes/views/impostos/actions.py:34` |
| **Mudança** | `reverse("revisar_agrupamento_retencoes_view")` → `reverse("retencoes:revisar_agrupamento_detail")` |
| **Impacto** | Isolado: só essa action usa o nome. Nenhum dado tocado. |
| **Risco** | Nenhum. |
| **Junto, no mesmo commit (doc trivial)** | Em `docs/fluxos/retencoes.md`: trocar `DjangoProject/urlconf/retencoes.py` por `apps/retencoes/urls.py`, prefixar `apps/` nos caminhos e acrescentar `/action/` às URLs das actions. |
| **Aceite** | `test_preparar_revisao_redireciona_com_ids` vira XPASS → remover marcador; remover `"revisar_agrupamento_retencoes_view": "BUG-016"` de `tests/integridade/test_integridade_rotas.py`; fechar BUG-016. |

### Etapa 2 — BUG-004: campo renomeado nos catálogos de status

**Causa raiz:** `StatusChoicesProcesso` e `StatusChoicesPendencias` passaram a ser aliases de
`StatusOpcoesProcesso`/`StatusOpcoesPendencia`, cujo campo é `opcao_status`; consultas antigas
ainda usam `status_choice` → `FieldError` → HTTP 500.

Corrigir **todas** as ocorrências de uma vez (corrigir só a de retenções deixaria o BUG-004 aberto e
o registro inconsistente):

| Arquivo | Linha | Efeito hoje |
|---|---|---|
| `apps/retencoes/views/impostos/actions.py` | 70–71 | agrupamento de retenções → 500 |
| `apps/suprimentos/services/processo_integration.py` | 15–16 | concessão de suprimento → 500 |
| `apps/pagamentos/views/payment/lancamento/panels.py` | 23, 26 | separação para lançamento bancário → 500 |
| `apps/pagamentos/views/support/pendencia/actions.py` | 40–41 | ações de pendência em lote → 500 (BUG-048) |

**Atenção — falsos positivos do grep:** `status_choice` continua **correto** em
`StatusChoicesRetencoes`, `StatusChoicesSuprimentoDeFundos` e `StatusChoicesVerbasIndenizatorias`
(ex.: `retencoes/views/impostos/panels.py:109`, `suprimentos/services/cancelamentos.py:46`,
`pagamentos/services/cancelamentos.py:166`). Não alterar esses.

| | |
|---|---|
| **Mudança recomendada** | No agrupamento, criar o processo e usar o método de domínio `processo._atribuir_status_manual(ProcessoStatus.A_PAGAR_PENDENTE_AUTORIZACAO)` em vez de `get_or_create` solto; nos demais, trocar por `opcao_status`. |
| **Impacto** | Três módulos (retenções, suprimentos, pagamentos/lançamento) + pendências. Como as consultas sempre falharam, **não há dado gravado com valor errado** — sem migração nem saneamento. |
| **Risco** | Baixo. Reexecutar as suítes de suprimentos e pagamentos, pois os fluxos desbloqueados podem expor defeitos que estavam mascarados. |
| **Prevenção** | Adicionar teste de integridade que falha se `status_choice` for usado em consulta a `StatusOpcoesProcesso`/`StatusOpcoesPendencia` (busca por AST/grep em `tests/integridade/`). |
| **Aceite** | `test_agrupar_cria_processo_impostos`, `test_suprimentos.py:100`, `test_pagamentos_fluxo_feliz.py:214` viram XPASS → remover marcadores; fechar BUG-004 e BUG-048. |

### Etapa 3 — BUG-031: destino após agrupar

Só aparece depois da Etapa 2.

| | |
|---|---|
| **Decisão D2 (resolvida pela segregação da Etapa 4)** | Doc diz `editar_processo`; código vai para `pagamentos:processo_detail`. `editar_processo` exige `pagamentos.pode_editar_processos_pagamento`, que o `OPERADOR(A) DE RETENÇÕES` **não** terá — redirecionar para lá geraria 403. **O código está certo; corrige-se a documentação.** |
| **Onde** | `docs/fluxos/retencoes.md` §4 ("Redireciona para `editar_processo`" → `processo_detail`). Código inalterado. |
| **Impacto / risco** | Isolado / nenhum. |
| **Aceite** | Reescrever `test_agrupar_redireciona_para_edicao_do_processo` como `test_agrupar_redireciona_para_detalhe_do_processo` (sem marcador); fechar BUG-031 como "documentação corrigida". |

### Etapa 4 — BUG-014: overhaul das permissões do módulo

**Decisão (D1, resolvida):** substituir a trava única `retencoes.acesso_backoffice` por
**permissões por ação**, no mesmo padrão de `pagamentos` e `verbas_indenizatorias`
(`pode_<verbo>_<objeto>` declarados em `Meta.permissions`), e criar o grupo canônico
**`OPERADOR(A) DE RETENÇÕES`**.

A permissão `acesso_backoffice` nunca existiu no banco (é o próprio BUG-014), portanto **não há
usuário a migrar**: basta deixar de usá-la.

#### 4.1 Catálogo de permissões (em `RetencaoImposto.Meta.permissions`)

| Codename | Descrição | Protege |
|---|---|---|
| `pode_visualizar_retencoes` | Consultar retenções, notas e recolhimentos | `painel_impostos_view` (GET) |
| `pode_agrupar_retencoes` | Revisar e agrupar retenções em processo de recolhimento | `preparar_revisao_agrupamento_action`, `revisar_agrupamento_retencoes_view`, `agrupar_retencoes_action` |
| `pode_registrar_recolhimento` | Anexar guia e comprovante do recolhimento | `anexar_documentos_retencoes_action` |
| `pode_gerar_reinf` | Acessar o painel e gerar os lotes EFD-Reinf | `painel_reinf_view`, `gerar_lote_reinf_action` |
| `pode_transmitir_reinf` | Transmitir lotes à Receita | `transmitir_lote_reinf_action` |

A revisão do agrupamento (GET) fica com `pode_agrupar_retencoes`, e não com a de visualização,
porque só faz sentido para quem vai confirmar — mesmo padrão das telas de revisão de `pagamentos`.

**Fora do módulo (inalterado, por desenho):** o registro das linhas de retenção na nota fiscal
(spoke `documentos_fiscais`, `salvar_nota_fiscal_action`) continua em
`pagamentos.pode_editar_processos_pagamento`, porque faz parte da liquidação do processo do
fornecedor. Ver D10.

#### 4.2 Grupos canônicos (`setup_headstart`)

| Grupo | Permissões de `retencoes` | Outras necessárias |
|---|---|---|
| **`OPERADOR(A) DE RETENÇÕES`** (novo) | `pode_visualizar_retencoes`, `pode_agrupar_retencoes`, `pode_registrar_recolhimento`, `pode_gerar_reinf` | `pagamentos.pode_visualizar_processos_pagamento` (para abrir o processo de recolhimento após o agrupamento — ver Etapa 3) |
| `CONTADOR(A)` | `pode_visualizar_retencoes`, `pode_transmitir_reinf` (proposta, D9) | — |
| `SUPERVISOR(A) CONTAS A PAGAR` | `pode_visualizar_retencoes` | — |
| `CONSELHEIRO(A) FISCAL` | `pode_visualizar_retencoes` (auditoria, somente leitura) | — |

**Segregação de funções resultante:** quem agrupa e documenta o recolhimento (operador de
retenções) não autoriza o pagamento da guia (ordenador) nem o contabiliza (contador); a transmissão
da obrigação acessória fica com quem responde por ela (contador), separada de quem a gera.

#### 4.3 Mudanças

1. `Meta.permissions` em `RetencaoImposto` + `makemigrations retencoes`.
2. Trocar os 8 `@permission_required("retencoes.acesso_backoffice")` de `apps/retencoes/views/`
   pelos da tabela 4.1.
3. Grupo novo e ajustes nos grupos existentes em `GRUPOS_PERMISSOES`
   (`commons/management/commands/setup_headstart.py`).
4. Exibição condicional na interface: botões "Agrupar", "Anexar documentos", "Gerar lote",
   "Transmitir" e o item de menu Reinf só aparecem com a permissão correspondente
   (`{% if perms.retencoes.pode_... %}`).
5. Docs: `catalogo_permissoes_grupos.md` (seção Fiscal e tabela de grupos), `matriz_permissoes.md`
   (uma linha por ação, no lugar da linha única atual), `dicionarios_operacionais.md` (campo
   "Permissão" de cada action), `docs/fluxos/retencoes.md`.

| | |
|---|---|
| **Impacto** | Migração só de opções do model (`AlterModelOptions`), sem tocar tabelas; as permissões são criadas pelo `post_migrate`. **Pós-deploy:** `python manage.py setup_headstart` e atribuir o grupo novo aos usuários do setor fiscal. |
| **Risco** | `setup_headstart` executa `grupo.permissions.clear()` nos grupos canônicos: permissões dadas à mão a esses grupos em produção serão perdidas. Conferir antes com `Group.objects.get(name=...).permissions.all()`. |
| **Testes** | (a) Linhas na `MATRIZ` de `tests/rbac/test_matriz_permissoes.py` para as 8 rotas, com persona `operador_retencoes` (perfil autorizado) e os demais perfis canônicos como negados — incluindo `operador` de contas a pagar, que hoje não deve agrupar. (b) Atualizar a fixture `fiscal` de `tests/fluxos/test_retencoes.py` para usar o grupo canônico em vez de permissão montada à mão. (c) Teste de integridade: nenhuma view de `apps/retencoes` usa `acesso_backoffice`. |
| **Aceite** | Reescrever `test_permissao_backoffice_fiscal_esta_provisionada` para verificar o grupo `OPERADOR(A) DE RETENÇÕES` com as 4 permissões; matriz verde; fechar BUG-014. |

**Fim da Release A:** um operador fiscal comum acessa o painel, revisa e gera o processo de recolhimento.

---

## Bloco 2 — Fechar o ciclo de recolhimento (Release B)

### Etapa 5 — Testes unitários de `retencoes` desatualizados

Seis falhas em `apps/retencoes/tests/test_models.py`, com três causas diferentes:

| Teste(s) | Causa | Ação |
|---|---|---|
| `test_campo_isenção`, `test_rendimento_tributavel_nao_negativo` | Factories (`apps/retencoes/tests/conftest.py`) não aceitam `is_rendimento_isento` / `rendimento_tributavel` | **Teste desatualizado:** adicionar os parâmetros às factories. |
| `test_unique_constraint_nf_por_processo` | A constraint só vale com `serie_nota_fiscal` preenchida; a factory não informa série | **Teste desatualizado:** informar série no teste (e criar um caso "sem série permite duplicar", documentando a regra). |
| `test_validacao_valor_bruto_minimo`, `test_validacao_valor_liquido_nao_negativo`, `test_valor_retido_nao_negativo` | Os `MinValueValidator` só rodam em `full_clean()`; `objects.create()` não valida | **Lacuna real de integridade:** valores financeiros inválidos podem ser gravados por código que não passa por formulário. |

Correção da lacuna: `CheckConstraint` no banco para `DocumentoFiscal.valor_bruto > 0`,
`DocumentoFiscal.valor_liquido >= 0`, `RetencaoImposto.valor >= 0`,
`RetencaoImposto.rendimento_tributavel >= 0` (ou nulo). Os testes passam a esperar `IntegrityError`.

| | |
|---|---|
| **Impacto** | Migração com constraints; **falha se já houver dado violando**. |
| **Antes do deploy** | Rodar em produção: `DocumentoFiscal.objects.filter(Q(valor_bruto__lte=0) \| Q(valor_liquido__lt=0)).count()` e o equivalente para `RetencaoImposto`. Se houver registros, sanear antes (com registro no histórico). |
| **Aceite** | `apps/retencoes/tests` 100% verde; CI deixa de ter essas 6 falhas. |

### Etapa 6 — BUG-015: recolhimento por código de imposto × competência

**Regra de negócio (D3 e D4, resolvidas):** cada **código de imposto em cada competência** tem
**exatamente um** conjunto de recolhimento: **guia + comprovante + relação/relatório**.
Exemplo: *INSS — fevereiro/2026* tem uma guia, um comprovante e uma relação das retenções que
compõem aquele valor.

Consequência direta: **um processo de recolhimento corresponde a um par (código, competência)**.
Um processo não mistura códigos nem competências.

**Situação atual frente à regra:**

| Ponto | Hoje | Diverge porque |
|---|---|---|
| Agrupamento | Aceita qualquer seleção (vários códigos, várias competências) num processo | Um processo pode precisar de várias guias |
| `DocumentoPagamentoImposto` | Um registro **por retenção** (`unique(retencao, codigo, competencia)`), cada um com cópia dos 3 arquivos | O conjunto é por código × competência, não por retenção |
| Anexação | Grava 3 `DocumentoProcesso` (ordens 97–99) por processo; não grava `DocumentoPagamentoImposto` | Turnpike e painel olham o outro modelo (BUG-015, BUG-045) |
| Relatório | Dois: PDF no agrupamento (ordem 1) + CSV mensal na anexação | Com 1 processo = 1 par, a relação do agrupamento já é a relação do recolhimento |

#### 6.1 Modelo de dados

Reestruturar `DocumentoPagamentoImposto` como o **registro do recolhimento** (nome de exibição
"Recolhimento de Imposto"):

| Campo | Tipo | Observação |
|---|---|---|
| `codigo_imposto` | FK `CodigosImposto` | — |
| `competencia` | Date (dia 01) | — |
| `processo_recolhimento` | OneToOne `pagamentos.Processo` | O processo que paga a guia |
| `relatorio` | FK `pagamentos.DocumentoProcesso` | Relação gerada no agrupamento |
| `guia` | FK `pagamentos.DocumentoProcesso`, nulo até a anexação | — |
| `comprovante` | FK `pagamentos.DocumentoProcesso`, nulo até a anexação | — |
| **Constraint** | `UniqueConstraint(codigo_imposto, competencia)` | A regra de negócio no banco |
| Removido | `retencao` (FK) e os 3 `FileField` | — |

Os arquivos passam a existir **uma única vez**, como `DocumentoProcesso` do processo de
recolhimento (aparecem no hub do processo como qualquer documento) e o recolhimento só aponta para
eles. Elimina a duplicação de arquivos e a divergência entre os dois modelos.

As retenções continuam ligadas ao processo por `RetencaoImposto.processo_pagamento`; o recolhimento
de uma retenção é obtido por `(retencao.codigo, retencao.competencia)`.

**Migração:** o modelo nunca foi preenchido por código de produção, então a reestruturação não
perde dados — **mas confirmar antes** com `DocumentoPagamentoImposto.objects.count()` em produção
(pode haver registros criados pelo admin). Se houver, a migração deve falhar com mensagem explícita
em vez de apagá-los.

#### 6.2 Agrupamento

- A tela de revisão **separa a seleção em blocos por (código, competência)** e mostra, por bloco,
  quantidade, base e total. A confirmação cria **um processo e um recolhimento por bloco**, na
  mesma transação.
- Para cada bloco, o processo recebe a relação (PDF já existente, agora de um único par) como
  `DocumentoProcesso` ordem 1, e o recolhimento é criado apontando para ela.
- Retenções sem competência (código ou data ausente) são recusadas com mensagem — hoje passariam.
- Se já existir recolhimento para o par → ver **D8** (retenções tardias).

#### 6.3 Anexação

- A entrada deixa de ser "lista de retenções + mês + ano" e passa a ser **o recolhimento**
  (ou o processo de recolhimento) + guia + comprovante. Código e competência vêm do registro.
- Grava guia e comprovante como `DocumentoProcesso` do processo e preenche `guia` e `comprovante`
  no recolhimento, na mesma transação, com `select_for_update` no recolhimento.
- **Re-anexação:** recusada se o recolhimento já tiver guia e comprovante; substituição só por
  ação explícita, que mantém o anterior no histórico (`simple_history`).
- O CSV mensal e as ordens fixas 97–99 deixam de existir; `anexar_guia_comprovante_relatorio_em_processos`
  e `criar_documentos_pagamento_impostos` são substituídos por um serviço único
  (ex.: `registrar_recolhimento(recolhimento, guia, comprovante, usuario)`).

#### 6.4 Turnpike e painel

- `verificar_completude_documentos_impostos(processo)`: o processo de IMPOSTOS passa se o seu
  recolhimento tiver `relatorio`, `guia` e `comprovante` preenchidos.
- Painel, coluna "documentação completa": verdadeira quando o recolhimento do par da retenção está
  completo (corrige o BUG-045).

| | |
|---|---|
| **Impacto** | `apps/retencoes/models.py`, `services/impostos.py`, `views/impostos/*`, template de revisão, `apps/pagamentos/validators.py` (mensagem do turnpike), admin. Turnpike de comprovantes de todos os processos de IMPOSTOS — hoje nenhum passa. |
| **Processos de IMPOSTOS já existentes** | Levantar antes do deploy (`Processo.objects.filter(tipo_pagamento__tipo_pagamento="IMPOSTOS")`). Como o agrupamento sempre deu 500 (BUG-004), a expectativa é **zero**; se houver algum (criado à mão), tratar individualmente: se tiver um único par, criar o recolhimento por script; se misturar pares, decidir caso a caso. |
| **Aceite** | `test_processo_impostos_documentado_passa_no_turnpike_de_comprovantes` XPASS; novos testes: seleção com 2 códigos gera 2 processos; segundo recolhimento para o mesmo par é recusado no banco (`IntegrityError`) e na tela (mensagem); re-anexação recusada; turnpike bloqueia sem guia, sem comprovante e sem relatório (3 casos). Reescrever `test_anexacao_em_outra_competencia_e_recusada` e `test_anexacao_com_entrada_invalida_e_recusada` para a nova entrada. Fechar BUG-015 e BUG-045. |

### Etapa 7 — Tela de anexação (BUG-043) e acesso à Reinf (BUG-049)

Depende da Etapa 6: a tela usa a nova entrada (recolhimento + 2 arquivos).

| | |
|---|---|
| **Mudança** | Nova visão `?visao=recolhimento` no painel de retenções: uma linha por (código, competência) com processo, status do processo, total e situação dos 3 documentos; botão "Anexar guia e comprovante" (modal com 2 arquivos, `multipart/form-data`, `{% csrf_token %}`), visível só com `pode_registrar_recolhimento`. Adicionar `retencoes:reinf_list` à sidebar, condicionado a `pode_gerar_reinf`. |
| **Impacto** | Template + uma consulta nova no painel; nenhuma regra muda. |
| **Prevenção** | Teste de integridade genérico em `tests/integridade/`: **toda action POST deve ser referenciada por pelo menos um template** (com lista de exceções justificadas, ex.: APIs JSON). Evita novas "actions órfãs". |
| **Aceite** | Testes do BUG-043 e BUG-049 XPASS; teste HTTP percorre painel → modal → POST → recolhimento completo → turnpike passa. |

### Etapa 8 — Ciclo de status da retenção (BUG-044)

**Decisão D5:** o status da retenção deve ter ciclo próprio ou ser removido?

**Recomendação:** ciclo mínimo, derivado de eventos que já existem:

```
A RETER ──agrupar──► AGRUPADA ──anexar guia+comprovante──► RECOLHIDA
```

| | |
|---|---|
| **Mudança** | Método de domínio em `RetencaoImposto` (ex.: `marcar_agrupada()`, `marcar_recolhida()`) chamado pelos serviços de agrupamento e de registro do recolhimento (Etapa 6): ao completar o recolhimento de um par (código, competência), **todas** as retenções do processo passam a RECOLHIDA. Catálogo provisionado no `setup_headstart`. Alternativa se D5 preferir não guardar estado: remover o campo e **derivar** a situação (`processo_pagamento` nulo → A RETER; recolhimento do par incompleto → AGRUPADA; completo → RECOLHIDA) — evita dessincronia, mas obriga a trocar os filtros por anotações. |
| **Migração de dados** | Backfill: `processo_pagamento` preenchido → AGRUPADA; recolhimento do par completo → RECOLHIDA. Escrever como `RunPython` reversível, depois da migração da Etapa 6. |
| **Impacto colateral** | `apps/pagamentos/views/post_payment/conferencia/panels.py:22` filtra "tem retenção" por `status != "PAGO"` — status que não existe. Hoje o filtro marca **todo** processo com retenção. Alinhar ao novo ciclo (`!= "RECOLHIDA"`). Revisar também os filtros por status do painel de retenções (`apps/retencoes/filters.py`) e os dados fake de `apps/desenvolvedor/views_desenvolvedor.py:249`. |
| **Aceite** | Teste do BUG-044 XPASS; testes de transição inválida (ex.: anexar retenção A RETER é recusado — já coberto por `test_anexacao_exige_retencao_agrupada`). |

**Fim da Release B:** o ciclo retenção → agrupamento → pagamento → guia/comprovante → turnpike
funciona pela interface.

---

## Bloco 3 — EFD-Reinf confiável (Release C)

Maior risco legal e maior incerteza: deixado por último porque não bloqueia o recolhimento
(transmissão é feita fora do sistema). Começa pela rede de verificação.

| Ordem | Item | Mudança | Impacto / decisão |
|---|---|---|---|
| 9.1 | **Validação por XSD** (base para tudo abaixo) | Versionar os XSDs oficiais da versão de leiaute usada (v2.01.01, conforme os namespaces) em `tests/fixtures/reinf/` e validar com `lxml` todo XML gerado em testes. | Só testes. Deve revelar, de saída, a falta do `Id` (9.3). Cobertura de `reinf.py` hoje: 21%. |
| 9.2 | **`tpAmb` configurável** (BUG-047, parte 1) | `settings.REINF_TP_AMB` lido do ambiente (padrão `2`, produção restrita). | Trivial; sem efeito em dados. |
| 9.3 | **Atributo `Id` do evento** (BUG-047, parte 2) | Gerar `Id` no formato do leiaute (`ID` + tipo e nº de inscrição + data/hora + sequencial). | Exige sequencial único por segundo: usar contador em banco ou no lote. |
| 9.4 | **PF no evento correto** (BUG-046) | **Decisão D6:** implementar `evtRetPF` (R-4010) **ou**, como paliativo imediato, recusar a geração quando houver beneficiário PF na série 4000, com mensagem clara. **Recomendação:** paliativo agora, R-4010 em seguida. | Hoje pagamentos a PF seriam declarados como PJ — erro de obrigação acessória. |
| 9.5 | **Regra de competência × série** | **Decisão D7 (validar com a contabilidade):** pela regra da Reinf, a série 4000 apura pela **data do pagamento** e o R-2010 pela **emissão da NF**. Propor validação em `CodigosImposto.clean()` amarrando `serie_reinf` a `regra_competencia`, e auditar os códigos já cadastrados. As notas isentas entrarem por data de pagamento passa a ser coerente com a série 4000. | Pode mudar a competência de retenções existentes → recalcular com relatório de diferenças **antes** de qualquer nova entrega à Receita. |
| 9.6 | **Formato da competência** | Aceitar também `MM/AAAA` em `_parse_competencia_post` **ou** corrigir `dicionarios_operacionais.md`. Recomendação: aceitar os dois (a tela exibe MM/AAAA). | Trivial. |
| 9.7 | **Assinatura e transmissão** | Fora do escopo enquanto `transmitir_lote_reinf_action` for placeholder: documentar que o ZIP é para importação em software de transmissão que assina. Remover de `modulo_fiscal.md` a promessa de "rastreamento de retorno". | Decisão de produto (certificado A1, e-CAC). |

**Aceite do bloco:** todo XML gerado nos testes valida no XSD; BUG-046 e BUG-047 fechados;
cobertura de `reinf.py` ≥ 80%.

---

## Etapa 10 — Documentação (contínua, consolidada ao fim)

Cada etapa atualiza a doc que contradiz. Ao final, revisar:

- `docs/fluxos/retencoes.md` — diagrama de estados com o ciclo real (Etapa 8), opção documental
  escolhida (Etapa 6), regra de competência única (D4), tela de anexação (Etapa 7).
- `docs/modulos/modulo_fiscal.md` — remover "rastreamento de retorno"; o invariante
  "`select_for_update` em todas as mutações" deve ser verificado nas novas actions.
- `docs/arquitetura/backend_architecture.md` — remover "sincronização de NF-e" ou marcá-la como
  não implementada.
- `docs/desenvolvedor/dicionarios_operacionais.md` — formato da competência (9.6).
- `docs/governanca/` — grupo `OPERADOR(A) DE RETENÇÕES` e uma linha por ação na matriz (Etapa 4).
- `docs/fluxos/retencoes.md` §5 — nova anexação por recolhimento (código × competência), sem
  CSV mensal nem ordens 97–99; `docs/desenvolvedor/dicionarios_operacionais.md` — entradas novas
  de `anexar_documentos_retencoes_action`.

---

## Decisões

### Tomadas

| ID | Decisão | Efeito no plano |
|---|---|---|
| D1 | Permissões por ação, no padrão dos demais módulos, com grupo `OPERADOR(A) DE RETENÇÕES` | Etapa 4 |
| D2 | Após agrupar, ir ao **detalhe** do processo (consequência de D1: o operador de retenções não edita processos) | Etapa 3 corrige a doc, não o código |
| D3 | Um conjunto guia + comprovante + relação/relatório **por código de imposto por competência** | Etapa 6.1 (modelo) e 6.3 (anexação) |
| D4 | Um processo de recolhimento = um par (código, competência) | Etapa 6.2 (agrupamento em blocos) |
| D5 | Guardar o ciclo da retenção (A RETER → AGRUPADA → RECOLHIDA) | Etapa 8 |
| D6 | PF na Reinf: bloquear agora com mensagem; R-4010 depois | 9.4 |
| D8 | Retenção tardia entra no processo do par se ele ainda não foi enviado para autorização; depois disso, recusa | Etapa 6.2 |

### Pendentes

| ID | Pergunta | Recomendação | Bloqueia |
|---|---|---|---|
| D7 | Regra de competência por série Reinf | Série 4000 = pagamento; R-2010 = emissão | 9.5 |
| D9 | Quem transmite a EFD-Reinf? | `CONTADOR(A)` (`pode_transmitir_reinf`) | Etapa 4 (só a atribuição; a transmissão em si é placeholder) |
| D10 | O registro das linhas de retenção na NF deve exigir permissão do módulo de retenções? | Não: continua na liquidação (`pagamentos.pode_editar_processos_pagamento`) | — |

## Indicadores de conclusão

| Indicador | Hoje | Após A | Após B | Após C |
|---|---|---|---|---|
| Bugs abertos do módulo (registrados + propostos) | 5 + 8 | 1 + 7 | 0 + 2 | 0 |
| Usuário não-superusuário acessa o módulo | não | sim | sim | sim |
| Ciclo completo pela interface | não | até o agrupamento | sim | sim |
| `apps/retencoes/tests` | 6 falhas | 6 falhas | 0 | 0 |
| XML Reinf validado no XSD | não | não | não | sim |
