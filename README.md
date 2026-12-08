# GeCap — Sistema de Backoffice Financeiro e Administrativo

> **Status:** Pré-V1 — desenvolvimento ativo, base de dados em Clean Slate Protocol.

GeCap é um ERP de backoffice financeiro e administrativo desenvolvido para entidades de administração pública brasileira. Centraliza a esteira completa de pagamentos, verbas indenizatórias, suprimentos de fundos, retenção de impostos e gestão de credores, com rastreabilidade e conformidade como requisitos de primeira classe.

---

## Domínios

| Domínio | Responsabilidade |
|---|---|
| **Pagamentos** | Esteira principal: A EMPENHAR → PAGO → ARQUIVADO. Gestão de processos, notas fiscais, devoluções, contingências e integração SISCAC. |
| **Verbas Indenizatórias** | Diárias, reembolsos, auxílios e jetons — da solicitação ao agrupamento em processo de pagamento. |
| **Suprimentos de Fundos** | Concessão de adiantamento, registro de despesas e encerramento formal da prestação de contas. |
| **Fiscal** | Retenções de impostos, geração e transmissão de lotes EFD-Reinf. |
| **Credores** | Cadastro e manutenção de fornecedores e dados bancários. |
| **Commons** | Infraestrutura transversal: autenticação, layouts, validação de arquivos, formulários e auditoria. |

---

## Início Rápido (Docker)

```bash
# 1. Clonar e configurar variáveis de ambiente
cp .env.example .env
# Editar .env e preencher obrigatoriamente:
#   SECRET_KEY      — chave secreta Django (gere uma nova, não use o placeholder)
#   POSTGRES_PASSWORD / DB_PASSWORD  — mesma senha para o banco
#   ALLOWED_HOSTS   — ex: localhost (já configurado por padrão)
#   CSRF_TRUSTED_ORIGINS — ex: http://localhost (já configurado por padrão)

# 2. Subir o ambiente
docker compose up --build

# 3. A aplicação estará disponível em http://localhost
```

O `docker compose up` executa automaticamente `migrate`, `collectstatic` e `setup_headstart` (catálogos financeiros e grupos/permissões) antes de iniciar o Gunicorn.

Para criar o superusuário inicial:

```bash
docker compose exec web python manage.py createsuperuser
```

Consulte o [Guia do Desenvolvedor](docs/desenvolvedor/setup_ambiente.md) para opções locais (sem Docker) e o protocolo de reinicialização de banco.

---

## Arquitetura

O GeCap adota dois padrões arquiteturais centrais:

- **Manager-Worker:** Views separadas por método HTTP — `panels.py` (GET, leitura) e `actions.py` (POST, mutação). Toda lógica de negócio vive em `services/`.
- **Hub-and-Spoke:** Páginas de detalhe são centros de comando somente leitura; mutações ocorrem em endpoints dedicados que redirecionam de volta ao hub.

Documentação completa na [wiki do projeto](docs/arquitetura/manager_worker.md).

### Motor de Workflow Configurável (`commons.workflow`)

Em construção: os fluxos de estado (estados, transições, papéis e guardas) passam a ser declarados em YAML (`workflows/*.yaml`), com ajustes por instalação via overlays (`$WORKFLOW_OVERLAY_DIR`). Toda mudança de estado de um modelo governado passa pelo motor.

- **Fase 1 (concluída):** motor implementado e testado. Nenhuma entidade de domínio o usa ainda.
- **Fase 2 (próxima):** migração de `Processo` para o motor.

```bash
python manage.py workflow_validar    # valida as definições (também roda na CI)
python manage.py workflow_diagrama <workflow>  # gera o diagrama de um fluxo
```

Veja o [Guia do Motor de Workflow](docs/desenvolvedor/motor_workflow.md), o [Plano de Reestruturação](docs/arquitetura/plano_reestruturacao_workflow.md), os [ADRs](docs/arquitetura/adr/index.md) e o [Glossário](docs/arquitetura/glossario_workflow.md).

---

## Estrutura do Repositório

```
apps/
  pagamentos/              # esteira de processos de pagamento
  verbas_indenizatorias/   # diárias, reembolsos, auxílios, jetons
  suprimentos/             # suprimentos de fundos
  retencoes/               # retenções e EFD-Reinf
  cadastros/               # credores e dados bancários
  desenvolvedor/           # ferramentas de desenvolvimento e health checks
commons/
  shared/                  # serviços transversais (PDF, documentos, assinatura, validadores)
  workflow/                # motor de workflow configurável
  templates/               # layouts base (list, detail, form, review, batch)
DjangoProject/             # settings e URLs do projeto
tests/                     # testes transversais: fluxos, RBAC, integridade, listagens, e2e
docs/                      # wiki MkDocs
```

---

## Stack

| Componente | Tecnologia |
|---|---|
| Linguagem | Python 3.12 |
| Framework web | Django 6.0 |
| Banco de dados | PostgreSQL 15 |
| Trilha de auditoria | django-simple-history |
| Documentação | MkDocs Material |
| Servidor de aplicação | Gunicorn |
| Proxy reverso | Nginx |
| Testes | pytest + pytest-django, Playwright (e2e) |
| Lint | Ruff |

---

## Testes

```bash
pip install -r requirements-dev.txt
pytest -n auto              # suíte completa, em paralelo (um processo por núcleo)
pytest caminho/do/teste.py  # só os afetados: sem -n, que cada worker paga a criação do banco
pytest -m fluxo_feliz       # só etapas do fluxo feliz documentado
pytest -m excecao           # desvios previstos (recusa, cancelamento, RBAC)
pytest -m integridade       # verificações estruturais (URLs, decorators)
```

Testes de navegador (Playwright):

```bash
pip install -r requirements-e2e.txt
python -m playwright install --with-deps chromium
pytest tests/e2e -m e2e -n auto
```

**Defeitos conhecidos:** cada defeito aberto é registrado em [`tests/known_bugs.py`](tests/known_bugs.py) e referenciado por testes com `@pytest.mark.known_bug("BUG-XXX")`. Quando o defeito é corrigido, o teste passa a dar XPASS e a suíte falha até o marcador ser removido. O relatório [`docs/qualidade/bugs_conhecidos.md`](docs/qualidade/bugs_conhecidos.md) é regenerado com:

```bash
pytest --known-bugs-report=docs/qualidade/bugs_conhecidos.md
```

Detalhes em [Estratégia de Testes](docs/qualidade/estrategia_testes.md).

---

## CI/CD

O pipeline ([`.github/workflows/deploy.yml`](.github/workflows/deploy.yml)) roda em todo push e PR para `main`:

1. Ruff (`ruff check .`)
2. Checagem de migrações pendentes (`makemigrations --check`)
3. `manage.py check --deploy`
4. Validação das definições de workflow (`workflow_validar`)
5. Suíte pytest com cobertura
6. Testes de navegador (Playwright)

O pipeline não faz deploy: a publicação é manual (ver [docs/operacoes/deploy.md](docs/operacoes/deploy.md)).

---

## Documentação

```bash
mkdocs serve
```

Acesse em `http://127.0.0.1:8000` para navegar pela wiki completa (arquitetura, fluxos, RBAC, referência de API, operações).

A versão HTML estática publicada via GitHub Pages está disponível em https://BS15.github.io/DjangoProject/. O diretório `site/` gerado por `mkdocs build` é ignorado pelo Git.

---

## Links

- [Guia de Contribuição](CONTRIBUTING.md)
- [Política de Segurança](SECURITY.md)
- [Changelog](CHANGELOG.md)
- [Documentação Estática (GitHub Pages)](https://BS15.github.io/DjangoProject/)
- [Wiki — Setup do Ambiente](docs/desenvolvedor/setup_ambiente.md)
- [Wiki — Padrões de Código](docs/desenvolvedor/padroes_codigo.md)
- [Wiki — Matriz de Permissões](docs/governanca/matriz_permissoes.md)
- [Wiki — Motor de Workflow](docs/desenvolvedor/motor_workflow.md)
- [Wiki — Bugs Conhecidos](docs/qualidade/bugs_conhecidos.md)

---

## Licença

Licenciado sob a **GNU General Public License v3.0 (GPL-3.0)** — consulte o arquivo [LICENSE](LICENSE) para o texto completo.

A GPL-3.0 é uma licença copyleft aprovada pela OSI, amplamente adotada em projetos de software livre. Ela assegura que redistribuições e trabalhos derivados mantenham as mesmas liberdades de uso, estudo, modificação e distribuição.

**Uso de terceiros:** todo software de terceiros referenciado por este projeto permanece sob as suas próprias licenças compatíveis. Consulte [`requirements.txt`](requirements.txt) para a lista completa de dependências.
