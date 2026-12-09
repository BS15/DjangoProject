# Estratégia de Testes — Suíte de Fluxos Documentados

Esta suíte (`tests/`) existe para **encontrar defeitos sem clicar pelas telas**. Ela trata a
documentação em `docs/fluxos/`, `docs/arquitetura/` e `docs/governanca/` como especificação:

1. **Fluxo feliz** — cada etapa descrita na documentação é exercitada via HTTP, com o perfil
   canônico que a documentação indica.
2. **Exceções** — todo desvio previsto (recusa, turnpike, cancelamento, RBAC, entrada inválida)
   é testado contra o comportamento documentado: mensagem + redirect, sem HTTP 500 e sem
   mudança indevida de estado.
3. **Defeitos** — quando o código diverge da documentação, o teste **não é apagado nem
   afrouxado**: ele recebe `@pytest.mark.known_bug("BUG-XXX")` e o defeito é catalogado em
   `tests/known_bugs.py`, de onde se gera o [Registro de Defeitos Conhecidos](bugs_conhecidos.md).

As suítes unitárias existentes em `apps/*/tests` continuam intactas e são executadas juntas.

---

## Como executar

```bash
export SECRET_KEY=test DEBUG=True
python -m pytest tests                      # só a suíte de fluxos
python -m pytest                            # tudo (apps/*/tests + tests/)
python -m pytest tests -m fluxo_feliz       # só o caminho feliz
python -m pytest tests -m excecao           # só desvios/RBAC
python -m pytest tests -m integridade       # checagens estruturais (rápidas)
python -m pytest tests --known-bugs-report=docs/qualidade/bugs_conhecidos.md   # regenera o registro
python -m pytest tests --run-known-bugs     # roda os known_bug como testes normais (veja as falhas reais)
python -m pytest tests/e2e                  # testes de navegador (requer Playwright, ver abaixo)
```

Configuração comum a todas as execuções:

- **Cobertura:** `.coveragerc` define a fonte (`apps/`, `commons/`), mede ramos e impõe o piso
  `fail_under`. `python -m pytest -n auto --nomigrations --cov` reproduz a medição da CI.
- **Cobertura diferencial:** em *pull requests*, a CI exige 90% das linhas alteradas cobertas
  (`diff-cover coverage.xml --compare-branch=origin/main --fail-under=90`).
- **Mutação:** `python -m tests.ferramentas.mutacao --alvo <alvo> -n <amostra>` aplica mutantes
  por AST aos módulos críticos; o workflow `mutacao.yml` executa os alvos semanalmente.
- **Esperas no e2e:** usar `esperar_ate(page, condicao)` (`tests/e2e/conftest.py`) em vez de
  `wait_for_timeout` com valor fixo.
- **Ordem aleatória:** com `pytest-randomly` instalado (`requirements-dev.txt`) a ordem muda a cada
  execução. Para repetir uma ordem que falhou: `-p randomly --randomly-seed=<semente do cabeçalho>`;
  para desligar: `-p no:randomly`.
- **Banco de teste:** `--nomigrations` cria as tabelas direto dos modelos (mais rápido). As
  migrações são verificadas na CI por `makemigrations --check` e por `migrate` em banco vazio.
- **Registro de defeitos:** `tests/integridade/test_registro_defeitos.py` falha se uma entrada de
  `tests/known_bugs.py` não for citada por nenhum teste.

Resultado esperado hoje: **tudo verde**, com os defeitos conhecidos aparecendo como `xfailed`.
Ao final da execução, o terminal lista cada `BUG-XXX` e se ele ainda reproduz.

---

## Camadas

| Camada | Arquivos | O que pega |
|---|---|---|
| Integridade estática | `tests/integridade/test_integridade_rotas.py` | Nome de URL usado em `reverse`/`redirect`/templates que não existe; view sem `@permission_required`; action (POST) que aceita GET. |
| Smoke | `tests/integridade/test_smoke_paginas.py` | Toda página GET sem parâmetro e todas as telas de processo (em 4 status) abrem sem 500. |
| RBAC global | `tests/rbac/test_rbac_global.py` | Anônimo → login; usuário logado sem permissão → 403 em **toda** rota. |
| Matriz de permissões | `tests/rbac/test_matriz_permissoes.py` | Para cada operação documentada, quais grupos canônicos podem/não podem executá-la (segregação de funções). |
| Fluxos — Pagamentos | `tests/fluxos/test_pagamentos_fluxo_feliz.py`, `test_pagamentos_excecoes.py` | Esteira completa e cada etapa isolada; recusas, máquina de estados, turnpikes, selo de domínio, cancelamento, contingência, ateste contextual. |
| Fluxos — Satélites | `tests/fluxos/test_suprimentos.py`, `test_diarias.py`, `test_retencoes.py` | Concessão/prestação/cancelamento de suprimento; ciclo da diária; agrupamento e recolhimento de retenções. |
| Crawler de navegador | `tests/e2e/test_crawler_telas.py` | **Toda** tela GET (com e sem parâmetro, telas de processo e de diária em vários estados) abre no Chromium sem erro de JS, `console.error`, recurso 4xx/5xx ou sintaxe de template vazada, e aguenta cliques em todos os botões, abas, modais e submits sem erro de JS, 5xx ou 405; PDFs e planilhas sem erro HTTP. |
| Navegador (e2e) | `tests/e2e/` | JavaScript dos templates, que o cliente de teste do Django não executa (ex.: painel de comprovantes — soma, filtros, payload, tolerância). |

Infra de suporte: `tests/conftest.py` (personas, builder), `tests/integridade/rotas.py`
(introspecção do URLConf/templates), `tests/plugins/known_bugs.py` (marcador + relatório).

---

## Peças centrais

### Personas = grupos canônicos

A fixture `personas` roda `setup_headstart` e devolve um cliente HTTP logado por grupo real:
`operador`, `supervisor`, `ordenador`, `contador`, `conselheiro`, mais `admin` e `sem_permissao`.
Os testes usam **os grupos que a produção usa**, não permissões montadas à mão — por isso
detectam divergências entre o catálogo de grupos e os decorators (ex.: BUG-011, BUG-018).

Para cenários específicos: `persona_factory("nome", grupos=[...], perms=[...])`.

Os clientes usam `raise_request_exception=False`: um erro de servidor aparece como **HTTP 500**,
exatamente como o usuário veria, em vez de derrubar o teste com uma exceção.

### `ProcessoBuilder` — qualquer etapa, isolada

`builder.em_status("PAGO - EM CONFERÊNCIA")` cria um processo **já no status desejado e com o
lastro documental que as etapas anteriores teriam produzido** (documento orçamentário, nota
atestada, comprovante...). Isso permite testar uma etapa mesmo quando a anterior está quebrada
— um defeito no empenho não esconde defeitos na contabilização.

Outros auxiliares: `builder.criar(status, tipo=..., **campos)`, `builder.nota_fiscal(...)`,
`builder.comprovante(...)`, `builder.reuniao(...)`, `builder.credor(...)`.

### Contrato de exceção

Para todo desvio previsto, a asserção padrão é:

- status **não** muda (ou muda para o destino documentado);
- resposta é redirect/mensagem — **nunca** 500;
- quando a doc especifica o efeito colateral (pendência criada, `CancelamentoProcessual`,
  devolução), ele é verificado.

---

## Fluxo de trabalho com defeitos conhecidos

```
teste falha ──► é defeito do produto? ──não──► corrija o teste
                       │sim
                       ▼
        adicione BUG-XXX em tests/known_bugs.py
        (titulo, severidade, area, esperado, observado, doc, local, sugestao)
                       │
                       ▼
        marque o teste: @pytest.mark.known_bug("BUG-XXX")
        (nos testes parametrizados por tabela, preencha o dict *_CONHECIDAS do arquivo)
                       │
                       ▼
        regenere docs/qualidade/bugs_conhecidos.md
```

Regras do plugin:

- Um `known_bug` com ID fora do registro **interrompe a coleta** (sem bugs "fantasmas").
- O marcador vira `xfail(strict=True)`: quando alguém **corrige** o defeito, o teste passa,
  vira `XPASS(strict)` e a suíte **falha** — sinal para remover o marcador e a entrada do
  registro. Assim o registro nunca fica desatualizado em silêncio.

Severidades: **S1** quebra fluxo feliz ou controle financeiro/segurança · **S2** exceção
documentada não tratada (500/estado inconsistente) · **S3** divergência funcional com contorno ·
**S4** divergência doc × código.

---

## Testes de navegador (`tests/e2e`)

Usam Playwright (Chromium headless) para exercitar o JavaScript inline dos templates.

```bash
pip install -r requirements-e2e.txt
python -m playwright install --with-deps chromium   # uma vez por máquina
python -m pytest tests/e2e
```

Como funcionam (`tests/e2e/conftest.py`, `abrir_pagina`):

- a página é renderizada pelo cliente de teste do Django com uma persona real — template,
  contexto e permissões são os de produção;
- o HTML é servido ao Chromium numa origem fictícia e **toda** a rede é interceptada: os
  endpoints JSON são simulados pelo teste (que depois inspeciona o que o JS enviou) e os
  estáticos respondem 404. Sem live server: os testes rodam na transação normal do pytest-django;
- erros de JavaScript (`pageerror`) e `alert()` são capturados; `confirm()` responde "OK".

### Crawler de telas (`test_crawler_telas.py`)

Abre cada rota GET como superusuário, com uma semente de dados (processos em toda a esteira,
uma verba de cada tipo, suprimento, conta fixa, reunião). Aqui a rede **não** é simulada: as
requisições da origem fictícia (inclusive `fetch` feito no carregamento) são respondidas pelo
cliente de teste do Django no mesmo thread e na mesma transação, então o contrato entre o JS e o
JSON real também é exercitado.

Depois de carregar, o crawler clica em cada elemento clicável (botões, submits, abas, modais,
checkboxes), inclusive nos que só aparecem após outro clique, até `LIMITE_CLIQUES` por tela.
`confirm()` responde "OK" e as submissões vão ao Django de verdade (desfeitas no rollback do
teste); só `/accounts/` é bloqueado, para não deslogar. Depois de um clique, 4xx é aceito
(validação de formulário vazio), mas 5xx e 405 (botão com método errado) falham.

- Rota nova sem parâmetro entra sozinha. Rota nova com parâmetro precisa de uma entrada em
  `PARAMETROS_POR_ROTA` (o teste `test_toda_rota_com_parametro_tem_semente` cobra).
- Defeito encontrado e ainda não corrigido: registre em `tests/known_bugs.py` e mapeie a rota em
  `TELAS_COM_BUG_CONHECIDO`.
- Sem acesso aos CDNs (Bootstrap, jQuery), aponte `E2E_CDN_DIR` para uma pasta com os arquivos
  de mesmo nome.

### Jornadas (`test_jornada_*.py`)

Testes escritos à mão que preenchem, clicam e conferem o resultado (valor calculado, payload,
estado gravado no banco) usando o mesmo navegador do crawler (`tests/e2e/navegador_django.py`):
backend real, sem live server, rollback ao fim. Cobrem nova diária, fila A Empenhar (modal e
extração do SISCAC), novo processo, painel de processos (preview, editar, ordenação), conselho
(pauta e análise), hub da diária, novo credor, revisão de prestações e pendências de verbas.

```python
with navegador(persona.client) as nav:
    pagina = nav.abrir(reverse("..."))
    pagina.agir("descrição do passo", pagina.page.click, "#botao")  # erros ficam atribuídos ao passo
    pagina.assert_sem_problemas()  # JS, console, 5xx, fetch 404/405
```

O teste pode usar o ORM enquanto o navegador está aberto. Cookies do cliente (sessão,
`csrftoken`) chegam ao navegador; `confirm()`/`alert()` ficam em `pagina.visita.dialogos`.

Escopo dos demais testes: só telas com lógica relevante em JS. Regras de negócio continuam sendo testadas no
servidor, que é mais rápido e estável. Ao corrigir um defeito de JS, escreva o teste e confirme
que ele **falha** contra o template antigo antes de considerá-lo regressão válida.

Sem o pacote `playwright` instalado os testes são ignorados (é o caso do job principal da CI).
No job `e2e`, `E2E_OBRIGATORIO=1` transforma a falta do navegador em erro, para a suíte nunca
"passar" vazia.

---

## Adicionando cobertura

- **Nova etapa documentada:** adicione um teste em `TestEtapasHTTP` partindo de
  `builder.em_status(<status de entrada>)` e afirmando o status de saída documentado.
- **Nova permissão/operação:** adicione uma linha em `MATRIZ` (`test_matriz_permissoes.py`)
  com os perfis autorizados e a referência da doc.
- **Nova rota:** já é coberta automaticamente por integridade, smoke, RBAC global e crawler de
  navegador (com parâmetro, adicione a semente em `PARAMETROS_POR_ROTA`).
- **Rota com acesso contextual por desenho** (sem `permission_required`, decisão por objeto):
  inclua em `SEM_PERMISSAO_POR_DESENHO` / `LIVRES_PARA_LOGADO` com comentário apontando a doc.

---

## Notas de CI

- Os testes de navegador rodam num job separado (`e2e`), com `requirements-e2e.txt` e o
  Chromium do Playwright, em paralelo ao job principal.
- O job principal da CI (`.github/workflows/ci.yml`) instala apenas `ruff coverage pytest-django`; o projeto
  importa `debug_toolbar` em `DEBUG=True`, então instale `requirements-dev.txt` (que o inclui) para rodar os testes na CI.
- Os testes usam SQLite; `select_for_update` fora de `transaction.atomic()` é ignorado no
  SQLite mas **falha no PostgreSQL** — vale rodar a suíte também contra Postgres.
- No momento desta entrega, 14 testes pré-existentes em `apps/*/tests` já falhavam
  (`test_editar_processo_documentos_actions.py`, `retencoes/tests/test_models.py`,
  `suprimentos/tests/test_domain_sealing.py`) independentemente desta suíte.
