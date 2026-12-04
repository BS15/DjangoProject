# Plano de Correção Sequencial — Módulo de Retenções

Base: diagnóstico do módulo de retenções feito em 2026-12-03 (fluxo `docs/fluxos/retencoes.md`
confrontado com o código e com o [Registro de Defeitos Conhecidos](bugs_conhecidos.md)).

**Critério de ordenação:** dentro de cada bloco de prioridade, começa-se pelo item mais simples e de
menor raio de impacto. Cada etapa só começa quando a anterior está verde, porque várias falhas
se mascaram (ex.: BUG-031 só aparece depois de corrigido o BUG-004).

**Situação de partida:** nenhum usuário além do superusuário acessa o módulo; o agrupamento quebra
em dois pontos (HTTP 500); o processo de impostos nunca passa no turnpike; a anexação mensal não
tem tela; a EFD-Reinf gera XML com lacunas.

---

## Visão geral

| Etapa | Item | Sev. | Esforço | Migração | Decisão de negócio | Release |
|---|---|---|---|---|---|---|
| 0 | Registrar achados novos como `known_bug` | — | 2 h | não | não | A |
| 1 | BUG-016 — redirect da revisão + correções triviais de doc | S1 | 15 min | não | não | A |
| 2 | BUG-004 — `status_choice` → `opcao_status` (5 ocorrências, 3 módulos) | S1 | 1 h | não | não | A |
| 3 | BUG-031 — destino do redirect após agrupar | S4 | 15 min | não | **D2** | A |
| 4 | BUG-014 — provisionar `retencoes.acesso_backoffice` | S1 | 2–4 h | sim (só opções do model) | **D1** | A |
| 5 | Testes unitários de `retencoes` desatualizados + constraints de valor | — | 0,5–1 dia | sim (CheckConstraint) | não | B |
| 6 | BUG-015 — anexação × turnpike (modelo documental único) | S1 | 1–2 dias | não | **D3, D4** | B |
| 7 | Tela de anexação mensal + link do painel Reinf | S1* | 1–2 dias | não | não | B |
| 8 | Ciclo de status da retenção | S3* | 1–2 dias | sim (dados) | **D5** | B |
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
| **Decisão D2** | Doc diz `editar_processo`; código vai para `pagamentos:processo_detail`. **Recomendação:** `editar_processo`, pois o próximo passo do operador é editar/completar o processo de impostos. |
| **Onde** | `apps/retencoes/views/impostos/actions.py:104` (ou a doc, se D2 decidir o contrário). |
| **Impacto / risco** | Isolado / nenhum. |
| **Aceite** | `test_agrupar_redireciona_para_edicao_do_processo` XPASS → remover marcador; fechar BUG-031. |

### Etapa 4 — BUG-014: permissão do backoffice fiscal

| | |
|---|---|
| **Decisão D1** | Quem opera o fiscal? (a) novo grupo `OPERADOR(A) FISCAL`, mais aderente à segregação de funções e à matriz de permissões, que já cita "Operador Fiscal"; (b) incluir a permissão em `FUNCIONARIO(A) CONTAS A PAGAR`/`SUPERVISOR(A)`. **Recomendação: (a)**, opcionalmente também em (b) se a equipe for a mesma. |
| **Mudança** | 1) `class Meta: permissions = [("acesso_backoffice", "Acesso ao backoffice fiscal (impostos e EFD-Reinf)")]` em `RetencaoImposto` (padrão já usado em `suprimentos` e `pagamentos`). 2) `makemigrations retencoes`. 3) Grupo/permissão em `GRUPOS_PERMISSOES` de `commons/management/commands/setup_headstart.py`. 4) Atualizar `docs/governanca/catalogo_permissoes_grupos.md` (seção Fiscal e tabela de grupos). |
| **Impacto** | Migração só de opções do model (`AlterModelOptions`), sem tocar tabelas. A permissão é criada pelo `post_migrate`. **Pós-deploy:** rodar `python manage.py setup_headstart` em produção. |
| **Risco** | `setup_headstart` executa `grupo.permissions.clear()` nos grupos canônicos: permissões dadas à mão a esses grupos em produção serão perdidas. Conferir antes com `Group.objects.get(name=...).permissions.all()`. |
| **Aceite** | `test_permissao_backoffice_fiscal_esta_provisionada` XPASS; `tests/rbac/test_matriz_permissoes.py` ganha linhas para as 5 actions fiscais (perfil autorizado × não autorizados); fechar BUG-014. |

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

### Etapa 6 — BUG-015: anexação e turnpike falam de modelos diferentes

**Causa:** a anexação grava 3 `DocumentoProcesso` (ordens 97–99); o turnpike e o painel conferem
`DocumentoPagamentoImposto` por retenção, que só `criar_documentos_pagamento_impostos` cria — e
nenhum código de produção a chama.

**Decisão D3 — qual é o registro oficial:**

| Opção | Mudança | Prós | Contras |
|---|---|---|---|
| **A (recomendada)** | Na `anexar_documentos_retencoes_action`, dentro da mesma transação, chamar também `criar_documentos_pagamento_impostos(...)` com o CSV mensal como relatório. | Aderente à doc (§6: "cada retenção"); turnpike e coluna do painel (BUG-045) passam a funcionar sem outras mudanças; rastreio por retenção para auditoria. | Cada retenção recebe cópia de guia, comprovante e relatório (armazenamento ×N). Mitigável depois, apontando para o mesmo arquivo. |
| B | Turnpike e painel passam a conferir os `DocumentoProcesso` de tipo guia/comprovante/relatório no processo. | Sem duplicar arquivos. | Perde o rastreio por retenção; exige mudar a doc §6, o turnpike e o painel; `DocumentoPagamentoImposto` vira modelo morto (remover depois). |

Pontos a resolver junto, qualquer que seja a opção:

1. **Re-anexação:** hoje anexar duas vezes duplica os `DocumentoProcesso` 97–99, enquanto o
   `get_or_create` de `DocumentoPagamentoImposto` ignora os arquivos novos — os dois registros
   divergiriam. **Recomendação:** recusar re-anexação para a mesma competência (mensagem ao
   usuário), ou substituir explicitamente nos dois modelos.
2. **Decisão D4 — processo com várias competências:** o agrupamento não exige competência única,
   mas a anexação filtra por competência e o turnpike exige todas as retenções documentadas. Um
   processo com retenções de dois meses precisa de duas anexações (duas guias). Como uma DARF é por
   competência e código de receita, **recomenda-se** validar no agrupamento que todas as retenções
   selecionadas têm a mesma competência (mensagem clara na tela de revisão).

| | |
|---|---|
| **Impacto** | Turnpike de comprovantes de todos os processos de IMPOSTOS (`apps/pagamentos/validators.py:159`) — hoje nenhum passa; depois, os documentados passam. Processos de IMPOSTOS já existentes em `LANÇADO - AGUARDANDO COMPROVANTE` precisarão de nova anexação (Opção A) ou passam direto se já tiverem os documentos 97–99 (Opção B). Levantar quantos são antes do deploy. |
| **Aceite** | `test_processo_impostos_documentado_passa_no_turnpike_de_comprovantes` XPASS; `test_turnpike_bloqueia_processo_impostos_sem_documentacao` continua verde; novos testes para re-anexação e competência única; fechar BUG-015 e BUG-045. |

### Etapa 7 — Tela de anexação mensal (BUG-043) e acesso à Reinf (BUG-049)

Depende da Etapa 6: não adianta dar tela a uma anexação que não destrava o turnpike.

| | |
|---|---|
| **Mudança** | Formulário (modal) no painel de retenções, visão `processo` ou `individual` filtrada por retenções agrupadas: seleção de retenções, mês/ano, guia e comprovante (`enctype="multipart/form-data"`, `{% csrf_token %}`). Alternativa: botão no hub do processo de IMPOSTOS, já pré-selecionando as retenções vinculadas. Adicionar `retencoes:reinf_list` à sidebar, na seção "Módulo de Retenções". |
| **Impacto** | Apenas templates; nenhuma regra muda. |
| **Prevenção** | Teste de integridade genérico em `tests/integridade/`: **toda action POST deve ser referenciada por pelo menos um template** (com lista de exceções justificadas, ex.: APIs JSON). Evita novas "actions órfãs". |
| **Aceite** | Teste de BUG-043 e BUG-049 XPASS; teste HTTP percorre painel → modal → POST → documentos criados. |

### Etapa 8 — Ciclo de status da retenção (BUG-044)

**Decisão D5:** o status da retenção deve ter ciclo próprio ou ser removido?

**Recomendação:** ciclo mínimo, derivado de eventos que já existem:

```
A RETER ──agrupar──► AGRUPADA ──anexar guia+comprovante──► RECOLHIDA
```

| | |
|---|---|
| **Mudança** | Método de domínio em `RetencaoImposto` (ex.: `marcar_agrupada()`, `marcar_recolhida()`) chamado pelas actions das Etapas 2 e 6; catálogo provisionado no `setup_headstart`. |
| **Migração de dados** | Backfill: `processo_pagamento` preenchido → AGRUPADA; com documentação completa → RECOLHIDA. Escrever como `RunPython` reversível. |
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
- `docs/governanca/` — grupo fiscal (Etapa 4).

---

## Decisões pendentes (resumo para o responsável de negócio)

| ID | Pergunta | Recomendação | Bloqueia |
|---|---|---|---|
| D1 | Qual grupo opera o módulo fiscal? | Novo grupo `OPERADOR(A) FISCAL` | Etapa 4 |
| D2 | Após agrupar, ir para edição ou detalhe do processo? | Edição | Etapa 3 |
| D3 | Registro oficial da documentação de recolhimento | Opção A (por retenção) | Etapa 6 |
| D4 | Um processo de recolhimento pode misturar competências? | Não | Etapa 6 |
| D5 | Status da retenção: ciclo próprio ou remover? | Ciclo A RETER → AGRUPADA → RECOLHIDA | Etapa 8 |
| D6 | Pessoa física na Reinf: implementar R-4010 agora? | Bloquear agora, implementar em seguida | 9.4 |
| D7 | Regra de competência por série Reinf | Série 4000 = pagamento; R-2010 = emissão | 9.5 |

## Indicadores de conclusão

| Indicador | Hoje | Após A | Após B | Após C |
|---|---|---|---|---|
| Bugs abertos do módulo (registrados + propostos) | 5 + 7 | 1 + 6 | 0 + 2 | 0 |
| Usuário não-superusuário acessa o módulo | não | sim | sim | sim |
| Ciclo completo pela interface | não | até o agrupamento | sim | sim |
| `apps/retencoes/tests` | 6 falhas | 6 falhas | 0 | 0 |
| XML Reinf validado no XSD | não | não | não | sim |
