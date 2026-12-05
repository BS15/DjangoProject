# Plano de Ação Corretiva — Estratégia de Testes

Origem: revisão da [Estratégia de Testes](estrategia_testes.md) frente a padrões de mercado
(ISTQB, ISO/IEC/IEEE 29119-3, OWASP ASVS, pirâmide de testes). Data da linha de base: 2026-12-03.

## Linha de base (medida, não estimada)

| Indicador | Valor |
|---|---|
| Resultado de `python -m pytest` | 1431 passed · 136 xfailed · 2 skipped · **14 failed** |
| Cobertura de linhas (`apps`, `commons`) | **64%** (sem cobertura de branches) |
| Defeitos registrados | 42 (17 S1 · 10 S2 · 13 S3 · 2 S4) |
| Bugs "não executados" (sem teste que reproduza) | BUG-033, 035, 039, 040 |
| Estado da CI | **Vermelha** — falha antes dos testes (`debug_toolbar` não instalado) e, depois, nas 14 falhas |
| Módulos críticos com baixa cobertura | `pdf_generators` 7–9% · `reinf.py` 21% · `autentique.py` 19% · serviços de verbas 13–34% |

## Visão geral das fases

| Fase | Objetivo | Esforço | Depende de |
|---|---|---|---|
| **0** | CI confiável e verde de verdade | 1–2 dias | — |
| **1** | Registro de defeitos sem mascaramento | 1–2 dias | 0 |
| **2** | Cobertura sistemática de regras de domínio | 1 semana | 1 |
| **3** | Paridade de banco, concorrência e segurança | 1–2 semanas | 0 |
| **4** | Lacunas de cobertura (fiscal, PDF, verbas, integrações) | 2–3 semanas | 2 |
| **5** | Maturidade (E2E, mutação, métricas) | contínuo | 3, 4 |
| **T** | Documento de estratégia completo (transversal) | 1–2 dias | em paralelo |

Prioridade de negócio em paralelo às fases: **corrigir os S1 de segurança e controle financeiro**
(BUG-032 primeiro). Este plano trata da *estratégia de testes*; a correção dos defeitos segue o
registro e a política de release da ação T.3.

---

## Fase 0 — CI confiável

**Problema:** a pipeline não sinaliza nada útil: quebra na instalação e, se passasse, quebraria nos
14 testes antigos. Com `deploy` dependente de `audit_and_test`, o deploy automático está bloqueado.

| # | Ação | Critério de aceite |
|---|---|---|
| 0.1 | Tornar `debug_toolbar` condicional a `DEBUG` em `settings.py` (`INSTALLED_APPS`, `MIDDLEWARE`, `urls.py`) **ou** instalar `requirements-dev.txt` na CI. Preferir o condicional: produção não deve depender de pacote de dev. | `python manage.py check --deploy` passa com só `requirements.txt` instalado. |
| 0.2 | Definir `SECRET_KEY` e `DEBUG=False` explícitos no job de testes. | Sem o warning de fallback no log da CI. |
| 0.3 | Triar as 14 falhas pré-existentes (ver tabela abaixo): teste desatualizado → corrigir o teste; defeito do produto → `BUG-XXX` + `known_bug`. | `python -m pytest` termina sem `failed`. |
| 0.4 | Rodar `pytest` com `-p no:cacheprovider --strict-markers` e publicar JUnit XML como artefato. | Marcador digitado errado quebra a coleta. |
| 0.5 | Adicionar `.coverage`, `htmlcov/` ao `.gitignore`; remover do repositório os arquivos acidentais `=0.1.0`, `=3.2.0`, `=4.0.0`, `=4.5.0`, `=7.0.0`, `=8.0.0`, `=23.0.0` (saída de `pip install pacote>=X` sem aspas). | `git status` limpo após rodar a suíte. |

Triagem inicial das 14 falhas (causa observada):

| Arquivo | Qtd. | Sintoma | Hipótese |
|---|---|---|---|
| `apps/pagamentos/tests/test_editar_processo_documentos_actions.py` | 6 | `405 != 200` | Teste faz GET em action que passou a ser POST-only → **teste desatualizado** |
| `apps/retencoes/tests/test_models.py` | 6 | `DID NOT RAISE ValidationError`; factory sem `is_rendimento_isento` / `rendimento_tributavel` | Factory desatualizada após migração 0003; validações de valor mínimo/negativo **podem** ter sumido do model → investigar, possível BUG |
| `apps/suprimentos/tests/test_domain_sealing.py` | 2 | kwarg `process` inexistente; selo levanta `ValidationError` em ponto diferente | Erro de digitação no teste + mudança de onde o selo atua → **teste desatualizado** |

## Fase 1 — Registro de defeitos sem mascaramento

**Problema:** `known_bug` vira `xfail` sem especificar *qual* falha é esperada. Um teste marcado
continua `xfailed` mesmo quando passa a falhar por outro motivo (136 testes xfailed para 42 bugs).

| # | Ação | Critério de aceite |
|---|---|---|
| 1.1 | Adicionar ao registro (`tests/known_bugs.py`) o campo `assinatura`: tipo de exceção e/ou trecho da mensagem/status esperado (ex.: `{"http": 500}`, `{"exc": "NoReverseMatch"}`, `{"assert": "status"}`). | Todos os 42 bugs com assinatura. |
| 1.2 | No plugin, em `pytest_runtest_makereport`: se o teste falhou **com assinatura diferente**, reportar como `failed` (não `xfailed`). Para exceções, usar `xfail(raises=...)`. | Teste de autoverificação do plugin: falha com assinatura errada quebra a suíte. |
| 1.3 | Vincular cada `BUG-XXX` a uma issue no GitHub (campo `issue`) e exibir o link no registro gerado. | Registro com coluna "Issue". |
| 1.4 | Gerar o registro na CI e falhar se `docs/qualidade/bugs_conhecidos.md` estiver desatualizado (`git diff --exit-code`). | Registro nunca diverge da execução. |
| 1.5 | Escrever testes reprodutores para os bugs "não executados" (033, 035, 039, 040). | Nenhum bug "não executado" no registro (035 depende da Fase 3). |

## Fase 2 — Regras de domínio de forma sistemática

**Problema:** 7 dos 42 defeitos (BUG-005, 006, 007, 013, 024, 025, 028) são *ação aceita no status
errado*. A suíte testa a esteira feliz, mas não todas as transições inválidas.

| # | Ação | Critério de aceite |
|---|---|---|
| 2.1 | Criar `tests/dominio/test_matriz_estados.py`: tabela `AÇÃO → {status de origem permitidos: status de destino}` derivada de `docs/fluxos/*.md`, parametrizada sobre **todos** os valores de `ProcessoStatus` (técnica de transição de estados, ISTQB). Para cada par não permitido: status inalterado, mensagem, sem 500. | Toda action que muda status está na tabela; nova action sem linha quebra um teste de completude. |
| 2.2 | Mesmo modelo para diárias (`StatusChoicesVerbasIndenizatorias`) e suprimentos/prestação. | Matrizes para os 3 domínios. |
| 2.3 | Mover a verificação das regras para a camada de serviço/modelo com testes unitários (rápidos, sem HTTP); manter o HTTP para integração. | Cada turnpike e guarda de status com teste unitário próprio. |
| 2.4 | Teste baseado em propriedades com `hypothesis.stateful.RuleBasedStateMachine` sobre o serviço da esteira: sequências aleatórias de ações nunca levam a status fora do grafo documentado. | Máquina de estados rodando no CI com `max_examples` limitado. |
| 2.5 | Partição de equivalência e valor-limite nos validadores (valores monetários, CPF/CNPJ, agência/conta — ver BUG-038). | Tabelas de casos-limite documentadas nos testes. |

## Fase 3 — Banco real, concorrência e segurança

| # | Ação | Critério de aceite |
|---|---|---|
| 3.1 | Job de CI com `services: postgres` (mesma versão de produção) rodando a suíte inteira; manter o SQLite para o ciclo local rápido. | Matriz CI `sqlite` + `postgres` verde. |
| 3.2 | Testes de concorrência com `django_db(transaction=True)` + duas threads/conexões para vinculação de comprovantes (BUG-035), pagamento em lote e aprovação; marcador `postgres_only`. | BUG-035 reproduzido (ou fechado) no Postgres. |
| 3.3 | Autorização por objeto (IDOR, OWASP ASVS V4): para rotas com `<pk>`, usuário com permissão de rota mas sem vínculo contextual com o objeto não lê nem altera. Partir de `docs/arquitetura/controle_acesso_contextual.md`. | Matriz de acesso contextual análoga a `test_matriz_permissoes.py`. |
| 3.4 | Testes de upload/arquivo (ASVS V12): path traversal em todo parâmetro de caminho (BUG-032), MIME falso, PDF malformado, tamanho máximo. | Um teste por endpoint que recebe arquivo ou caminho. |
| 3.5 | CSRF: client com `enforce_csrf_checks=True` em todas as actions POST (gerado a partir de `tests/integridade/rotas.py`). | Nenhuma action aceita POST sem token. |
| 3.6 | Rodar `bandit -r apps commons` e `pip-audit` na CI (já estão em `requirements-dev.txt`). | Etapas na CI; achados triados. |

## Fase 4 — Lacunas de cobertura

| # | Ação | Critério de aceite |
|---|---|---|
| 4.1 | **EFD-Reinf:** validar o XML gerado por `retencoes/services/reinf.py` contra os **XSDs oficiais** da Receita (versionados em `tests/fixtures/reinf/`), com `lxml`. | Todo evento gerado valida no XSD; `reinf.py` ≥ 80%. |
| 4.2 | **PDFs:** golden files com o texto extraído (`pypdf`) e metadados, via snapshot (`syrupy`); não comparar bytes. | `pdf_generators` ≥ 70%. |
| 4.3 | **Autentique:** testes de contrato com HTTP simulado (`responses`), incluindo timeout, 4xx e 5xx. | `autentique.py` ≥ 80%; nenhuma chamada de rede real nos testes. |
| 4.4 | **Verbas indenizatórias:** suíte de fluxo para reembolsos, jetons e auxílios (hoje só diárias), seguindo o padrão `builder` + personas; se não houver doc em `docs/fluxos/`, escrevê-la primeiro. | `tests/fluxos/test_verbas_*.py` cobrindo fluxo feliz e exceções. |
| 4.5 | **Trilha de auditoria:** teste genérico — toda transição de status gera registro histórico (`simple_history`) com usuário e data (`docs/governanca/trilha_auditoria.md`). | Teste parametrizado sobre a matriz da Fase 2. |
| 4.6 | Ativar `branch = True`, `source = apps, commons` (`.coveragerc`) e `--fail-under` igual à cobertura atual, subindo a cada PR (*ratchet*). | CI falha se a cobertura cair. |

Metas de cobertura (linhas + branches) ao fim da fase: **global ≥ 75%**, domínio e serviços
de `pagamentos`, `retencoes`, `suprimentos` **≥ 85%**.

## Fase 5 — Maturidade

| # | Ação | Critério de aceite |
|---|---|---|
| 5.1 | E2E com Playwright em 3–5 jornadas críticas (cadastro de processo com formset JS, vinculação de comprovantes, prestação de suprimento). Rodar só em `main`/nightly. | Jornadas verdes; screenshots/traces só em falha. **Em andamento (2026-12-05):** as 3 jornadas existem em `tests/e2e/` e passam localmente; falta o job nightly na CI e os traces em falha. Achados: BUG-056, BUG-057 e o primeiro reprodutor do BUG-033. |
| 5.2 | Testes de mutação (`mutmut`) nos módulos de turnpikes e máquina de estados, mensal ou nightly. | Score de mutação ≥ 70% nesses módulos. |
| 5.3 | `pytest-randomly` sempre ligado; `pytest-xdist` para manter a suíte < 2 min. | Sem dependência de ordem; tempo monitorado. |
| 5.4 | Painel de métricas na CI: tempo da suíte, cobertura, nº de bugs abertos por severidade e idade média. | Publicado a cada execução em `main`. |

## Ação transversal T — Documento de estratégia

Completar `estrategia_testes.md` para cobrir o projeto todo, não só a suíte `tests/`:

| # | Ação |
|---|---|
| T.1 | Corrigir as inconsistências: "tudo verde" vale para `pytest tests`, não para `pytest`; `debug_toolbar` é importado incondicionalmente (até a ação 0.1). |
| T.2 | Seções no formato ISO/IEC/IEEE 29119-3: objetivos, **escopo e fora de escopo**, níveis de teste e convenção de onde cada teste mora (`apps/*/tests` = unidade/serviço; `tests/` = fluxo/integração; `e2e/`), ambientes (SQLite × Postgres), riscos e priorização, métricas. |
| T.3 | **Política de release:** S1 de segurança ou integridade financeira bloqueia deploy; demais S1 exigem issue com prazo; bug no registro sem issue por mais de N dias é escalado. |
| T.4 | Matriz de rastreabilidade documentação → testes, gerada a partir das referências `docs/...` nas docstrings. |
| T.5 | Seção "como escrever um teste": quando usar builder, factory ou fixture; padrão AAA (Arrange-Act-Assert); nomes descritivos. |

---

## Cronograma sugerido

```mermaid
gantt
    dateFormat  YYYY-MM-DD
    title Plano de ação — testes
    section Base
    Fase 0 CI confiável           :f0, 2026-12-07, 2d
    Fase 1 Registro sem máscara   :f1, after f0, 2d
    T Documento de estratégia     :t,  2026-12-07, 3d
    section Cobertura
    Fase 2 Domínio sistemático    :f2, after f1, 5d
    Fase 3 Postgres e segurança   :f3, after f0, 8d
    Fase 4 Lacunas                :f4, after f2, 12d
    section Contínuo
    Fase 5 Maturidade             :f5, after f4, 10d
```

## Indicadores de sucesso

| Indicador | Hoje | Meta |
|---|---|---|
| CI em `main` | vermelha | verde, com sqlite + postgres |
| Falhas fora do registro | 14 | 0 |
| Bugs com assinatura de falha | 0 / 42 | 100% |
| Bugs "não executados" | 4 | 0 |
| Cobertura linhas+branches | 64% (linhas) | ≥ 75% global · ≥ 85% domínio |
| Actions de status cobertas pela matriz de estados | — | 100% |
| S1 de segurança abertos | 1 (BUG-032) — corrigido em 2026-12-04 | 0 |
