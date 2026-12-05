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
python -m pytest tests/e2e                  # jornadas no navegador (exige playwright + Chromium, ver abaixo)
```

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
| Download seguro | `tests/rbac/test_download_seguro.py` | Quais perfis abrem os documentos do processo (`arquivo_seguro_detail`). |
| E2E no navegador | `tests/e2e/test_jornada_*.py` | Comportamento que depende de JavaScript e que o client HTTP não executa: formset dinâmico de documentos, painel de comprovantes (fatiar, revisar, somar, vincular), modal de envio da prestação de suprimento, `confirm()`/`alert()`, recursos carregados pela página. |

Infra de suporte: `tests/conftest.py` (personas, builder), `tests/integridade/rotas.py`
(introspecção do URLConf/templates), `tests/plugins/known_bugs.py` (marcador + relatório),
`tests/e2e/conftest.py` (navegador autenticado como persona, assets de CDN locais).

---

## Jornadas E2E (Playwright)

Ação 5.1 do [plano](plano_acao_testes.md). Poucas jornadas, só onde o JavaScript é parte da regra:

| Jornada | Arquivo | Documentação |
|---|---|---|
| Cadastro da capa (trigger "A EMPENHAR") e documentos pelo formset dinâmico | `test_jornada_cadastro_processo.py` | pagamentos.md §6–7; guia 3.1–3.2 |
| Fatiar o PDF do banco, revisar, somar e vincular comprovantes | `test_jornada_comprovantes.py` | pagamentos.md §13; guia 3.8; processamento_comprovantes_pagamento.md §7 |
| Despesa, envio da prestação pelo modal e aprovação do suprimento | `test_jornada_prestacao_suprimento.py` | suprimento_fundos.md §3–5 |

Como rodar:

```bash
pip install -r requirements-dev.txt     # inclui playwright
playwright install chromium             # uma vez por máquina
python -m pytest tests/e2e              # ou: python -m pytest -m e2e
```

- **Opcionais por ambiente:** sem `playwright` ou sem Chromium, as jornadas são puladas com o motivo
  (a CI atual não as instala). Rodam com `live_server` + `transactional_db` (SQLite).
- **Herméticas:** Bootstrap/jQuery vêm de CDNs nos templates; as jornadas servem cópias locais
  (`tests/e2e/vendor/`, mesmas versões) e bloqueiam qualquer outro host externo.
- **Mesmas personas** da suíte de fluxos: o navegador recebe o cookie de sessão da persona.
- **Reprovam por erro do navegador:** `pageerror`, `console.error` e sub-recursos/`fetch` com
  HTTP >= 400 durante a jornada falham o teste, com a URL. `alert`/`confirm` são aceitos e
  registrados (`pagina.dialogos`) para asserção.
- Defeitos achados aqui seguem o mesmo fluxo de `known_bug` (BUG-056, BUG-057 e BUG-058 vieram das jornadas;
  a jornada de comprovantes passou a reproduzir o BUG-033).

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

## Adicionando cobertura

- **Nova etapa documentada:** adicione um teste em `TestEtapasHTTP` partindo de
  `builder.em_status(<status de entrada>)` e afirmando o status de saída documentado.
- **Nova permissão/operação:** adicione uma linha em `MATRIZ` (`test_matriz_permissoes.py`)
  com os perfis autorizados e a referência da doc.
- **Nova rota:** já é coberta automaticamente por integridade, smoke e RBAC global.
- **Rota com acesso contextual por desenho** (sem `permission_required`, decisão por objeto):
  inclua em `SEM_PERMISSAO_POR_DESENHO` / `LIVRES_PARA_LOGADO` com comentário apontando a doc.

---

## Notas de CI

- A CI (`.github/workflows/deploy.yml`) instala apenas `ruff coverage pytest-django`; o projeto
  importa `debug_toolbar` em `DEBUG=True`, então instale `requirements-dev.txt` (que o inclui) para rodar os testes na CI.
- Os testes usam SQLite; `select_for_update` fora de `transaction.atomic()` é ignorado no
  SQLite mas **falha no PostgreSQL** — vale rodar a suíte também contra Postgres.
- No momento desta entrega, 14 testes pré-existentes em `apps/*/tests` já falhavam
  (`test_editar_processo_documentos_actions.py`, `retencoes/tests/test_models.py`,
  `suprimentos/tests/test_domain_sealing.py`) independentemente desta suíte.
