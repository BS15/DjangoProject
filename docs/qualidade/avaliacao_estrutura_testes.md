# Avaliação da Estrutura de Testes

Diagnóstico técnico da suíte de testes automatizados do GeCap, dividido por módulo e fluxo de
trabalho. Documento de diagnóstico: nenhuma alteração de código acompanha este relatório.

- **Base avaliada:** `main` em `955e4a6` (após PR #430); branch `simulacao` em `98119f2`.
- **Data da medição:** 2026-12-09.
- **Ambiente de medição:** contêiner Linux de 4 núcleos, Python 3.13, Django 6.0.3, SQLite,
  `pytest -n 4`. A CI usa Python 3.12; os resultados de aprovação foram idênticos.

---

## 1. Sumário executivo

| Indicador | Valor medido | Leitura |
|---|---|---|
| Testes coletados (sem e2e) | 3.275 (3.268 aprovados, 7 ignorados) | Suíte verde |
| Testes e2e (Playwright) | 48 funções, ~215 casos (crawler: 169) | Medição de 2026-12-08 |
| Funções de teste escritas à mão (sem e2e) | 1.114 | 70% dos casos vêm de parametrização |
| Cobertura de linhas (`apps/` + `commons/`, sem testes e migrações) | **81,7%** (14.560 / 17.823) | Bom |
| Cobertura de ramos | **68,2%** (2.981 / 4.374) | Regular |
| Escore de mutação (amostra de 5 módulos, 288 mutantes) | **72,6%** (209 mortos) | Regular; varia de 50% a 80% |
| Ordem aleatória (`pytest-randomly`, 2 sementes) | 0 falhas | Sem dependência de ordem detectada |
| Relógio adiantado (2027-03-15 e 2027-12-31) | 1 falha (fonte de relógio mista) | Baixo risco de "bomba-relógio" |
| Tempo local, `-n 4`, com migrações | 1 min 58 s | ~25 s por worker só criando o banco |
| Tempo local, `-n 4`, `--nomigrations` | 1 min 07 s | −43% |
| CI (job de unidade / job e2e) | ~3,5 min / ~3 min | Medição de 2026-12-08 |

**Conclusão geral.** A suíte é ampla, rápida para o seu tamanho, determinística e bem
organizada em camadas (integridade estática, smoke, RBAC, fluxos HTTP, navegador). O motor de
workflow é o componente mais bem testado (98,6% de linhas, 96,2% de ramos). As fragilidades
estão concentradas em três pontos: (a) a cobertura de linhas superestima a eficácia — o teste de
mutação mostra que cerca de um quarto das alterações de lógica em linhas *executadas* não é
detectado, sobretudo em validações de borda e controles de segregação; (b) módulos periféricos
(PDF, importações, cadastros, auxílios/jetons, ferramentas de desenvolvedor) têm cobertura
baixa; (c) a configuração de cobertura na CI é implícita (sem fonte, sem ramos, sem piso).

---

## 2. Metodologia e critérios

| Critério | Referência | Como foi aplicado |
|---|---|---|
| Equilíbrio entre níveis de teste | Pirâmide de testes (Cohn, 2009); "testing trophy" (Dodds, 2018) | Classificação de cada caso coletado pelas fixtures que usa (sem banco / com banco / cliente HTTP) e contagem dos e2e |
| Adequação de cobertura | Cobertura de comando e de decisão (ISO/IEC/IEEE 29119-4, §5.3.1–5.3.2) | `coverage.py` com `--cov-branch`, agregado por módulo; exclui `tests/` e `migrations/` |
| Eficácia dos testes | Teste de mutação (DeMillo, Lipton e Sayward, 1978; Jia e Harman, 2011) | Mutador AST próprio (operadores ROR, LCR, AOR, negação de condição, troca de constante), amostra determinística (`seed=42`) por módulo, executando apenas os testes do módulo |
| Qualidade do produto | ISO/IEC 25010:2023 — Manutenibilidade (modularidade, reusabilidade, analisabilidade, modificabilidade, testabilidade) | Avaliação qualitativa por módulo com base nas medições acima |
| Qualidade do código de teste | Catálogos de *test smells*: van Deursen et al. (2001); Meszaros, *xUnit Test Patterns* (2007); tsDetect (Peruma et al., 2020) | Varredura estática (AST e `grep`) por fixture duplicada, teste sem asserção, espera fixa, teste longo, dependência de relógio |
| Determinismo (*flakiness*) | Luo et al., *An Empirical Analysis of Flaky Tests* (2014) | Execução em ordem aleatória com duas sementes; execução com o relógio do Django deslocado para o futuro |
| Velocidade de feedback | Práticas de CI (Fowler, *Continuous Integration*; meta de feedback < 10 min) | Tempos locais medidos e tempos de CI registrados |

### Limitações

- O escore de mutação é **amostral** (5 arquivos, 288 mutantes) e pode incluir mutantes
  equivalentes (que não alteram o comportamento observável). Serve como indicador de tendência,
  não como métrica absoluta.
- A cobertura foi medida sem os testes e2e; telas com JavaScript são exercitadas também pelo
  crawler, cujo efeito na cobertura do servidor não foi somado.
- O deslocamento de relógio substituiu `django.utils.timezone.now`; chamadas a `date.today()`
  (3 no código de teste, poucas no produto) não foram deslocadas.
- A classificação "HTTP" da pirâmide subestima os testes de fluxo, que obtêm o cliente HTTP por
  fixtures próprias (`personas`); o número real de testes que passam por views é maior.

---

## 3. Inventário e forma da suíte

### 3.1 Distribuição por diretório

| Diretório | Arquivos | Funções `test_` | Casos coletados | Natureza predominante |
|---|---:|---:|---:|---|
| `tests/integridade/` | 11 | 38 | 1.148 | Estrutural/estática + smoke HTTP (parametrizado por rota) |
| `tests/rbac/` | 2 | 3 | 803 | HTTP por rota × perfil |
| `tests/fluxos/` | 29 | 547 | 636 | Integração de serviço e HTTP por fluxo documentado |
| `tests/workflow_alternativo/` | 3 | 34 | 154 | YAMLs alternativos do motor + renderização de telas |
| `commons/tests/` | 12 | 139 | 153 | Unidade pura (texto, validadores, UI) |
| `commons/workflow/tests/` | 8 | 86 | 118 | Unidade e integração do motor |
| `apps/pagamentos/tests/` | 14 | 77 | 101 | Integração de domínio e views |
| `apps/suprimentos/tests/` | 3 | 41 | 41 | Modelo e validadores |
| `apps/retencoes/tests/` | 1 | 33 | 33 | Modelo e cálculos |
| `tests/listagens/` | 1 | 19 | 32 | Filtros de listagem |
| `apps/verbas_indenizatorias/tests/` | 5 | 24 | 24 | URLs, sincronização, validadores |
| `tests/desenvolvedor/` | 2 | 11 | 18 | Ferramentas de desenvolvedor |
| `tests/integracoes/` | 1 | 7 | 7 | Contrato do adaptador de processos (falso) |
| `apps/cadastros/tests/` | 2 | 7 | 7 | Credores e importação |
| `tests/e2e/` | 20 | 48 | ~215 | Navegador (Playwright) sem live server |

`apps/demandas/`, `apps/valores_receber/` e `commons/integracoes/` não têm diretório de testes
próprio; são cobertos exclusivamente por `tests/fluxos/`.

### 3.2 Forma (pirâmide)

| Nível | Casos | % |
|---|---:|---:|
| Sem banco (unidade pura ou introspecção estática) | 905 | 26% |
| Com banco, sem cliente HTTP declarado (integração de serviço/domínio) | 1.839 | 53% |
| Com cliente HTTP declarado (integração de view) | 531 | 15% |
| Navegador (e2e) | ~215 | 6% |

Dos 905 casos sem banco, 699 são verificações estruturais de `tests/integridade/`
(introspecção de URLConf e templates). Unidades puras de regra de negócio são minoria
(~200 casos, concentrados em `commons/`).

**Avaliação.** A suíte tem forma de **losango** (base estreita, meio largo), não de pirâmide.
Para um sistema Django cujas regras dependem de estado persistido e de permissões, a ênfase em
integração é defensável e coincide com o modelo "testing trophy". O custo é que regras de
cálculo e validação (valores, prazos, competências) só são verificadas indiretamente, por meio
de cenários completos — o que explica os mutantes sobreviventes em limites (`<` vs `<=`) e
ramos de erro (seção 5). Os níveis estão bem separados por marcador (`integridade`,
`fluxo_feliz`, `excecao`, `e2e`) e por diretório, o que favorece a analisabilidade.

---

## 4. Cobertura por módulo

Cobertura de linhas e de ramos, sem e2e. Ordenada pelo fluxo de negócio.

| Módulo / fluxo | Comandos | Linhas | Ramos | Classificação |
|---|---:|---:|---:|---|
| Motor de workflow (`commons/workflow`) | 1.117 | 98,6% | 96,2% | Excelente |
| Processos — pré-pagamento (cadastro, empenho) | 845 | 79,6% | 68,4% | Regular |
| Processos — pagamento (lançamento, comprovantes) | 436 | 86,9% | 73,5% | Bom |
| Processos — pós-pagamento (conferência, contabilização, arquivamento) | 335 | 93,4% | 77,5% | Bom |
| Processos — domínio e serviços | 1.012 | 86,6% | 68,2% | Bom |
| Processos — suporte, helpers, segurança | 1.291 | 71,7% | 54,8% | Fraco |
| Processos — geração de PDF | 364 | 58,0% | 37,5% | Fraco |
| Conselho Fiscal | 779 | 89,9% | 74,2% | Bom |
| Retenções (`apps/retencoes`) | 1.208 | 92,6% | 82,2% | Muito bom |
| Diárias | 1.129 | 69,4% | 50,7% | Fraco |
| Reembolso de combustível | 154 | 89,6% | 86,4% | Muito bom |
| Auxílios e jetons | 170 | 56,5% | 12,5% | Crítico |
| Verbas — demais (modelos, PDF, processo, documentos) | 2.253 | 78,0% | 62,8% | Regular |
| Suprimento de fundos | 1.230 | 89,2% | 82,1% | Muito bom |
| Valores a receber | 691 | 88,9% | 66,1% | Bom (ramos regulares) |
| Caixa de entrada de demandas (`apps/demandas`) | 681 | 92,7% | 73,9% | Bom |
| Integração com o sistema de processos (`commons/integracoes`) | 730 | 87,4% | 64,0% | Bom (ramos regulares) |
| Cadastros | 275 | 55,3% | 10,4% | Crítico |
| Ferramentas de desenvolvedor | 583 | 52,0% | 43,6% | Fraco (baixo risco) |
| `commons/shared`, `ui`, `templatetags` | 989 | 82,5% | 73,2% | Bom |
| `commons/management` (comandos) | 299 | 52,5% | 55,1% | Fraco |
| **Total** | **17.823** | **81,7%** | **68,2%** | |

Faixas usadas: ≥ 90% de linhas e ≥ 80% de ramos = muito bom/excelente; 80–90% = bom;
70–80% = regular; 55–70% = fraco; < 55% de ramos abaixo de 20% = crítico.

### 4.1 Arquivos com maior volume de linhas não executadas

| Linhas não cobertas | Cobertura | Arquivo |
|---:|---:|---|
| 243 | 52% | `apps/desenvolvedor/views_desenvolvedor.py` |
| 153 | 54% | `apps/pagamentos/pdf_generators.py` |
| 100 | 76% | `apps/verbas_indenizatorias/pdf_generators.py` |
| 99 | 0% | `commons/management/commands/auditar_tracebacks_templates.py` |
| 97 | 15% | `apps/verbas_indenizatorias/services/diarias_importacao.py` |
| 77 | 73% | `apps/verbas_indenizatorias/views/diarias/actions.py` |
| 64 | 83% | `apps/pagamentos/views/pre_payment/cadastro/actions.py` |
| 62 | 0% | `apps/verbas_indenizatorias/views/diarias/signatures.py` |
| 57 | 22% | `apps/pagamentos/views/support/sync/pagamentos.py` |
| 52 | 23% | `apps/verbas_indenizatorias/views/shared/documents.py` |
| 48 | 15% | `commons/shared/integracoes/autentique.py` |
| 46 | 31% | `apps/pagamentos/views/support/contas_fixas/actions.py` |
| 45 | 12% | `apps/pagamentos/views/pre_payment/empenho/helpers.py` |
| 43 | 17% | `apps/verbas_indenizatorias/services/contingencia.py` |
| 36 | 21% | `apps/verbas_indenizatorias/views/diarias/support/contingencia/actions.py` |

Destaques de risco: importação de diárias (15%), assinaturas de diária (0%), contingência de
verbas (17–21%), sincronização com o SISCAC (22%) e helpers de empenho (12%) tratam dados
financeiros ou caminhos de exceção e merecem prioridade sobre as ferramentas de desenvolvedor.

---

## 5. Eficácia: teste de mutação (amostra)

Cada mutante altera um único ponto de lógica dentro de funções; um mutante "morre" quando ao
menos um teste do módulo falha. "Sobrevivente em linha coberta" indica um ponto executado pelos
testes cujo resultado não é verificado por nenhuma asserção.

| Módulo (arquivo) | Testes executados | Mutantes | Mortos | Escore | Sobreviventes em linha coberta |
|---|---|---:|---:|---:|---:|
| Motor de workflow (`commons/workflow/engine.py`) | `commons/workflow/tests`, `tests/workflow_alternativo` | 92 (todos) | 73 | 79,3% | 18 |
| Retenções (`apps/retencoes/services/impostos.py`) | `apps/retencoes/tests`, `apps/pagamentos/tests/fiscal`, 4 arquivos de `tests/fluxos` | 50 de 134 | 40 | 80,0% | 10 |
| Diárias (`apps/verbas_indenizatorias/services/vinculos_diaria.py`) | `apps/verbas_indenizatorias/tests`, 5 arquivos de `tests/fluxos` | 54 (todos) | 40 | 74,1% | 13 |
| Valores a receber (`apps/valores_receber/services.py`) | `tests/fluxos/test_valores_a_receber.py` | 50 de 122 | 35 | 70,0% | 13 |
| Conselho Fiscal (`.../post_payment/conselho/colegiado.py`) | 2 arquivos de `tests/fluxos` (conselho) | 42 (todos) | 21 | 50,0% | 8 |
| **Total** | | **288** | **209** | **72,6%** | **62** |

Referência de mercado: escores entre 60% e 80% são comuns em suítes maduras; acima de 80% em
módulos críticos é a meta usual.

### 5.1 Lacunas de verificação identificadas (sobreviventes relevantes)

| Módulo | Local | Mutação que passou despercebida | Comportamento não verificado |
|---|---|---|---|
| Valores a receber | `services.py:235` | `usuario is not None and not automatico` → negado/`or` | A exigência de segregação de funções ao **registrar recebimento** pode ser removida sem que nenhum teste falhe |
| Valores a receber | `services.py:122` | negação de `tem_etiqueta(..., EDITAVEL)` | Edição de dados fora da fase de apuração não é testada |
| Valores a receber | `services.py:242`, `:358` | `valor <= 0` → `valor < 0` | Limite de valor zero (recebimento e encargos) não é testado |
| Conselho Fiscal | `colegiado.py:155–162` | condições de `definir_periodo_reuniao_action` negadas | Reunião concluída, fim anterior ao início e critério de distribuição inválido não têm teste de rejeição |
| Conselho Fiscal | `colegiado.py:184–199`, `:226` | operadores aritméticos e comparações | Cálculos da distribuição e validações de outras actions do colegiado sem asserção |
| Motor de workflow | `engine.py:209`, `:264` | negação de `if getattr(usuario, "pk", None)` | A autoria registrada no histórico (`_history_user`) não é verificada — relevante para trilha de auditoria |
| Motor de workflow | `engine.py:62` | `or` ↔ `and` em usuário anônimo | `usuario_tem_papel` com usuário nulo/não autenticado não é testado diretamente |
| Motor de workflow | `engine.py:114–115` | condição do *fallback* de transição | Resolução de ação por nome quando o estado não casa não é verificada |
| Retenções | `impostos.py:144` | `not codigo_id or not competencia` → `and` | Retenção sem código **ou** sem competência isoladamente não é testada |
| Retenções | `impostos.py:317` | `localdate() > prazo` → `>=` | Guia emitida exatamente no dia do vencimento (limite) não é testada |
| Retenções | `impostos.py:357` | negação de `if sem_competencia` | Recusa por falta de competência no agrupamento sem asserção |
| Diárias | `vinculos_diaria.py:133` | `+` → `-` no total do processo | Processo com diárias **e** reembolsos/jetons/auxílios somados não é testado |
| Diárias | `vinculos_diaria.py:177` | negação de `processo_anterior != processo` | Recálculo do processo de origem ao mover uma diária não é verificado |

---

## 6. Avaliação por fluxo de trabalho

Escala por critério ISO/IEC 25010 (testabilidade do produto e adequação da suíte):
**A** = adequado, **B** = adequado com lacunas pontuais, **C** = insuficiente.

| Fluxo | Testes principais | Cobertura (linhas/ramos) | Mutação | Testabilidade | Adequação | Lacunas principais |
|---|---|---|---|---|---|---|
| Motor de workflow | `commons/workflow/tests` (118), `tests/workflow_alternativo` (154), caracterização em `tests/integridade` | 98,6% / 96,2% | 79,3% | A — YAML declarativo, guardas puras, `ResultadoLote` | A | Autoria no histórico; papéis de usuário anônimo |
| Processos (pagamentos) | `apps/pagamentos/tests` (101), `test_pagamentos_fluxo_feliz` (50), `test_pagamentos_excecoes` (98), comprovantes, empenho, vencimento, segregação | 72–93% / 55–78% | não amostrado | B — views finas, mas helpers e PDF acoplados a request/arquivos | B | PDF (58%), contas fixas (31%), sincronização SISCAC (22%), helpers de empenho (12%) |
| Diárias | `test_diarias` (56), `test_tramitacao_diaria` (24), `test_diarias_achados_simulacao`, `apps/verbas_indenizatorias/tests` | 69,4% / 50,7% | 74,1% | B | C | Importação (15%), assinaturas (0%), contingência (17–21%), totais mistos |
| Reembolso de combustível | `test_reembolso_combustivel` (55), `test_reembolso_cancelado_na_diaria` | 89,6% / 86,4% | não amostrado | A — regra em função pura de modelo | A | — |
| Auxílios e jetons | indireta (crawler, smoke) | 56,5% / 12,5% | não amostrado | B | C | Sem teste dedicado de actions |
| Suprimento de fundos | `apps/suprimentos/tests` (41), `test_suprimentos` (65) | 89,2% / 82,1% | não amostrado | A | A | PDF (75%) |
| Retenções e EFD-Reinf | `apps/retencoes/tests` (33), `test_retencoes` (51), `test_notas_fiscais_retencoes` (33), `test_recolhimento_guia` (17), `test_reinf` (11) | 92,6% / 82,2% | 80,0% | A | A | Limites de data de vencimento; recusas do agrupamento |
| Valores a receber | `test_valores_a_receber` (16) | 88,9% / 66,1% | 70,0% | A | B | Segregação no recebimento; edição fora da apuração; limite zero |
| Conselho Fiscal | `test_conselho_fiscal_colegiado` (23), `test_conselho_risco_dossie` (19), jornada e2e | 89,9% / 74,2% | 50,0% | B — validações dentro das views (`colegiado.py`) | C | Rejeições de período/critério; cálculos de distribuição |
| Caixa de entrada de demandas | `test_caixa_entrada_demandas` (12) | 92,7% / 73,9% | não amostrado | A | B | Ramos de erro |
| Integração com o sistema de processos | `test_integracao_sistema_processos` (24), `tests/integracoes` (7, contrato contra o falso) | 87,4% / 64,0% | não amostrado | A — adaptador + falso + outbox | B | Ramos de falha/reenvio; contrato só executado contra o falso |
| Cadastros | `apps/cadastros/tests` (7) | 55,3% / 10,4% | não amostrado | B | C | Formulários e importação de credores |
| Navegador (e2e) | crawler (169) + 19 jornadas | n/a | n/a | A — sem live server, rede interceptada | A | 5 esperas fixas; sem coleta de cobertura |
| Simulação (branch `simulacao`) | `tests/simulacao` (54) | 84,1% / 73,8% | não amostrado | B — depende de IA mockada e de acervo YAML | B | Branch 12 commits atrás de `main`; 3 min 17 s para 54 testes |

### 6.1 Observações transversais

- **Camadas automáticas por rota.** Integridade, smoke, RBAC global e crawler cobrem toda rota
  nova sem esforço adicional. É o principal ponto forte da estrutura: protege contra 500,
  rota sem permissão, action aceitando GET e erro de JavaScript de forma sistemática.
- **Registro de defeitos conhecidos.** O plugin `known_bugs` converte defeitos em
  `xfail(strict=True)` e impede IDs inexistentes. Porém, `tests/known_bugs.py` mantém
  `BUG-027` e `BUG-028` sem nenhum teste que os referencie, e `bugs_conhecidos.md` (gerado em
  2026-12-07) lista apenas um defeito. O plugin não detecta entrada órfã.
- **Dois lugares para testes de aplicação.** Parte dos testes vive em `apps/*/tests` e parte em
  `tests/fluxos`; os módulos mais novos (demandas, valores a receber, integrações) só existem em
  `tests/fluxos`. A convenção está documentada em `estrategia_testes.md`, mas a escolha do local
  para um teste novo não é óbvia.
- **Testes nomeados pela origem.** `test_rodada_c01_c09.py`, `test_rodada_c03_c14.py` e
  `test_diarias_achados_simulacao.py` agrupam testes pela rodada de simulação que os originou, não
  pelo comportamento testado, o que reduz a analisabilidade.

---

## 7. Qualidade do código de teste (*test smells*)

| Smell (catálogo) | Ocorrências | Gravidade | Detalhe |
|---|---:|---|---|
| Fixture duplicada (*Duplicated Setup*) | 5 | Média | `user_factory` definida em `conftest.py` raiz e em 4 `conftest.py` de apps (pagamentos, retenções, suprimentos, verbas) |
| Criação inline repetida (*Test Code Duplication*) | 22 × `Credor.objects.create`, 10 × `Processo.objects.create`, 11 × `RetencaoImposto.objects.create` | Média | Existe `ProcessoBuilder` e `tests/fabricas_verbas.py`, mas não há fábricas para credor, retenção e documento |
| Espera fixa (*Sleepy Test*) | 5 | Baixa | `wait_for_timeout` em `tests/e2e` (editor de documentos, seleção em lote, painel de comprovantes, navegador) |
| Teste sem asserção explícita (*Unknown Test*) | 18 de 1.114 | Baixa | Todos do tipo "não levanta exceção" (validadores); intenção clara, mas melhor explicitar |
| Teste longo (*Eager Test*) | 3 funções > 80 linhas | Baixa | Esteiras completas (pagamento, suprimento, tramitação de diária) — intencionais como teste de jornada |
| Fonte de relógio mista (*Mystery Guest* temporal) | 1 | Baixa | `test_limpeza_comprovantes_temporarios` envelhece arquivos por `time.time()` enquanto o comando usa `timezone.now()`; é o único teste que falha com o relógio do Django deslocado |
| Relógio não controlável | 74 chamadas a `timezone.now/localdate` em 29 arquivos de produto; 0 testes congelam o relógio | Média (testabilidade) | Regras de prazo (vencimento, competência, guia) só são testáveis por datas relativas; limites de dia não são exercitados (ver mutante `impostos.py:317`) |
| Dependência de ordem | 0 | — | Duas execuções em ordem aleatória, verdes |

Pontos fortes do código de teste: mediana de 2 asserções por teste (foco), nomes descritivos em
português que descrevem o comportamento, uso consistente de `pytest.mark.parametrize` para
matrizes (RBAC, guardas, estados), personas reais via `setup_headstart`, `ProcessoBuilder` para
isolar etapas.

---

## 8. Integração contínua e velocidade

| Aspecto | Situação | Avaliação |
|---|---|---|
| Paralelismo | `pytest -n auto` nos dois jobs | Adequado |
| Criação do banco de teste | Migrações aplicadas por worker (~25 s cada); `--nomigrations` passa a suíte inteira em 1 min 07 s contra 1 min 58 s | Ganho disponível de ~40% |
| Configuração de cobertura | `pytest --cov` sem `.coveragerc`: mede também `tests/` e `migrations/`, sem ramos, sem piso (`fail_under`), sem relatório publicado | Insuficiente |
| Cobertura do e2e | Não coletada | Aceitável |
| Verificações estáticas | Ruff, `makemigrations --check`, `check --deploy`, `workflow_validar` | Adequado |
| Ordem aleatória | Não aplicada na CI | Lacuna preventiva |
| Mutação | Não aplicada | Lacuna |
| Branch `simulacao` | CI própria (gatilho em `main` e `simulacao`); 80 commits à frente e 12 atrás de `main` | Risco de divergência |

---

## 9. Recomendações priorizadas

Prioridade definida por risco (impacto em controle financeiro, auditoria e segregação) e custo.

### P1 — Alto impacto, baixo custo

1. **Fechar as lacunas de verificação da seção 5.1.** Cerca de 15 testes focados:
   - valores a receber: recebimento por usuário sem segregação é recusado; edição fora da
     apuração é recusada; valor zero é recusado;
   - Conselho Fiscal: `definir_periodo_reuniao_action` recusa reunião concluída, período
     invertido e critério inválido; asserções sobre o resultado da distribuição;
   - motor: transição grava `history_user`; `usuario_tem_papel(None, ...)` retorna falso;
   - retenções: retenção sem código e retenção sem competência separadamente; guia no dia exato
     do vencimento;
   - diárias: processo com diária + reembolso + jeton somados; mover diária recalcula o processo
     de origem.
2. **Explicitar a configuração de cobertura** (`[tool.coverage]` ou `.coveragerc`):
   `source = apps, commons`; `omit = */tests/*, */migrations/*`; `branch = true`;
   `fail_under = 80` como piso inicial, elevado conforme a cobertura subir (*ratchet*).
3. **Usar `--nomigrations` no job de unidade** e manter um passo separado
   `python manage.py migrate` sobre banco vazio para validar as migrações. Reduz o job em ~40%.

### P2 — Médio impacto

4. **Cobrir os módulos críticos de baixa cobertura**: importação de diárias, assinaturas de
   diária, contingência de verbas, sincronização SISCAC, helpers de empenho, actions de contas
   fixas, auxílios e jetons, formulários e importação de cadastros. Para PDFs, testes de fumaça
   que geram o arquivo e conferem o texto extraído com `pypdf`.
5. **Consolidar fixtures e fábricas**: uma única `user_factory` no `conftest.py` raiz; fábricas
   de `Credor`, `RetencaoImposto` e `DocumentoProcesso` ao lado do `ProcessoBuilder`.
6. **Higiene do registro de defeitos**: o plugin deve falhar quando uma entrada de
   `tests/known_bugs.py` não é referenciada por nenhum teste; remover `BUG-027`/`BUG-028` ou
   reassociá-los; regenerar `bugs_conhecidos.md` (ou verificá-lo na CI).
7. **Relógio controlável**: fixture de relógio (por exemplo, `time-machine`) para regras de
   prazo; testes de limite (véspera, dia exato, dia seguinte) para vencimento, competência e
   prazo de guia; corrigir a fonte de relógio mista no teste de limpeza de comprovantes.

### P3 — Manutenção contínua

8. **Ordem aleatória na CI** (`pytest-randomly`) para manter a independência entre testes.
9. **Mutação periódica** (por exemplo, `mutmut` em execução agendada) nos módulos de controle:
   motor, retenções, valores a receber, Conselho Fiscal, vínculos de diária. Meta ≥ 80%.
10. **Cobertura diferencial em PR** (`diff-cover`, ≥ 90% nas linhas alteradas), para que código
    novo não reduza a média.
11. **Reorganizar testes nomeados por rodada de simulação** nos arquivos do comportamento
    correspondente, mantendo a origem num marcador (por exemplo, `@pytest.mark.regressao_simulacao`).
12. **e2e**: trocar as 5 esperas fixas por esperas por condição (`expect(...)`,
    `wait_for_function`).
13. **Branch `simulacao`**: sincronizar com `main` com regularidade e separar os testes lentos
    de `tests/simulacao` com um marcador próprio.

### Efeito esperado

| Ação | Indicador | Atual | Meta |
|---|---|---|---|
| 1 | Escore de mutação da amostra | 72,6% | ≥ 80% |
| 2, 4 | Cobertura de ramos | 68,2% | ≥ 75% |
| 3 | Job de unidade na CI | ~3,5 min | ~2 min |
| 4 | Módulos em classificação "crítico" | 2 | 0 |

---

## Anexo A — Reprodução das medições

```bash
pip install -r requirements.txt -r requirements-dev.txt pytest-randomly
export SECRET_KEY=test

# Cobertura por módulo (linhas e ramos)
python -m pytest -n 4 --ignore=tests/e2e --cov=apps --cov=commons --cov-branch \
    --cov-report=json:cov.json --cov-report=

# Ordem aleatória
python -m pytest -n 4 --ignore=tests/e2e -p randomly --randomly-seed=1234

# Sem migrações
python -m pytest -n 4 --ignore=tests/e2e --nomigrations
```

Teste de mutação: para cada arquivo, os pontos de mutação (comparações, operadores booleanos e
aritméticos, `not`, constantes booleanas e inteiras, condições de `if`) dentro de funções foram
enumerados por AST; uma amostra determinística (`random.seed(42)`) foi aplicada um mutante por
vez, executando `pytest -x --nomigrations` sobre os testes do módulo. Mutante morto = código de
saída diferente de zero.

Relógio adiantado: `django.utils.timezone.now` substituído por um plugin de pytest que desloca o
instante para 2027-03-15 e para 2027-12-31, mantendo o avanço do tempo real.

---

## Anexo B — Medidas aplicadas (2026-12-09)

| Recomendação | Medida | Resultado |
|---|---|---|
| 1 | Testes focados nas lacunas da seção 5.1: valores a receber (segregação no recebimento e na apuração, valor zero, encargos zerados), Conselho Fiscal (período, critério, data inválida, reunião concluída, aviso de processo sem relator, recálculo de risco, membros), motor (papel não declarado, ação renomeada, formulário booleano, autoria no início), autoria no histórico da diária, retenções (blocos sem código/competência, limite do prazo, recusa no agrupamento, ordem da guia, completude na baixa) e totais do processo de verbas | Escore de mutação da amostra: **72,6% → 86,4%** (247 de 286 mutantes) |
| 1 | Defeito encontrado pelos testes novos: `separar_em_blocos_de_recolhimento` ordenava por `competencia or ""`, e um lote com retenção sem competência e outra com competência levantava `TypeError` | Corrigido (`date.min` como valor de ordenação) |
| 2 | `.coveragerc`: fonte `apps/` e `commons/`, ramos, exclusão de testes e migrações, `fail_under = 78` | Cobertura total (linhas + ramos) medida: 80,3% |
| 3 | CI: `--nomigrations` no job de unidade e passo `migrate` em banco vazio | Migrações aplicadas uma vez por execução, não uma vez por worker |
| 5 | `user_factory` única no `conftest.py` raiz (removidas 4 cópias) | — |
| 6 | Entradas órfãs `BUG-027`/`BUG-028` removidas; `test_registro_defeitos.py` impede novas órfãs; o plugin passa a gerar `bugs_conhecidos.md` também com o registro vazio | Registro e relatório coerentes |
| 7 | `test_limpeza_comprovantes_temporarios` usa o mesmo relógio do comando | Suíte verde com o relógio do Django deslocado para 2027 |
| 8 | `pytest-randomly` na CI e em `requirements-dev.txt` | Ordem aleatória a cada execução |

Escores por módulo após as medidas: motor 87,8%, retenções 94,0%, valores a receber 84,0%,
vínculos de diária 85,2%, Conselho Fiscal (`colegiado.py`) 78,6%.

Pendentes: recomendação 4 (módulos de baixa cobertura), 9 (mutação periódica), 10 (cobertura
diferencial), 11 (reorganização dos testes por rodada), 12 (esperas fixas no e2e) e 13 (branch
`simulacao`).

---

## Anexo C — Medidas aplicadas, segunda rodada (2026-12-09)

| Recomendação | Medida | Resultado |
|---|---|---|
| 4 | Testes de fluxo para módulos de baixa cobertura: importação de diárias (CSV/XLSX), sincronização SISCAC, extração de empenho SISCAC, contas fixas, contingência de diária, jetons e auxílios, cadastro e importação de credores, documentos PDF do registro (91 testes em 8 arquivos de `tests/fluxos/`) | Cobertura total: **80,3% → 84,8%**; `fail_under` elevado para 83 |
| 4 | Defeito: PDF corrompido na API de extração de empenho e na sincronização SISCAC gerava erro 500 (`PdfminerException` não tratada) | Corrigido: resposta 422 na API e mensagem de erro na sincronização |
| 4 | Defeito: aprovação de contingência de diária com valor inválido em campo de chave estrangeira gerava erro 500 | Corrigido: valor convertido e existência do registro verificada; recusa com mensagem |
| 4 | Defeito: importação CSV de credores aceitava CPF/CNPJ inválido (`get_or_create` sem validação) | Corrigido: `full_clean()` antes de gravar; erro reportado por linha |
| 4 | Módulo morto `apps/verbas_indenizatorias/views/diarias/signatures.py` (sem rota) | Removido |
| 9 | `tests/ferramentas/mutacao.py` (mutação por AST, alvos: motor, retenções, valores a receber, vínculos de diária, Conselho Fiscal) e workflow `mutacao.yml` semanal (segunda-feira, 09:00 UTC) e sob demanda, com mínimo de 75% por alvo | Relatório publicado como artefato da execução |
| 10 | CI: `diff-cover` sobre `coverage.xml` contra a branch base, `--fail-under=90`, apenas em *pull requests* | Linhas alteradas nesta rodada: 100% cobertas |
| 12 | `esperar_ate()` em `tests/e2e/conftest.py`; `wait_for_timeout` fixos substituídos por espera por condição em `test_painel_comprovantes.py`, `test_editor_documentos.py` e `test_selecao_lote.py` | — |

Uso da ferramenta de mutação:

```bash
python -m tests.ferramentas.mutacao --alvo retencoes -n 40 --semente 42 --relatorio mutacao.md --minimo 75
```

Observações de projeto registradas, sem alteração de código:

- Contingência de diária: o mesmo operador de contas a pagar pode abrir e aprovar a contingência
  (as duas permissões usam o mesmo papel). Avaliar guarda `executor_diferente`.
- Jetons e auxílios: o mesmo gestor pode solicitar e autorizar. Possível lacuna de segregação de
  funções.
- Jeton: o campo `reuniao` tem `max_length=7`, e o texto de exemplo do formulário ("Março/2026 ou
  15ª Sessão") excede esse limite.

Pendentes: recomendação 11 (reorganização dos arquivos de teste nomeados por rodada de simulação)
e 13 (sincronização da branch `simulacao`).
