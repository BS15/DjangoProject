# Mapa de segurança do GeCap

Revisão defensiva do código em `main` (commit `955e4a6`, 2026-12-09), estilo OWASP Top 10 / ASVS.
Ambiente de desenvolvimento, sem produção. A seção "Situação das correções" registra o que foi corrigido depois da revisão.

## Método

- Leitura de `DjangoProject/settings.py`, `urls.py`, middleware, decoradores de acesso
  (`apps/pagamentos/views/acesso_fluxo.py`, `commons/workflow/engine.py`, `commons/ui/fluxo.py`),
  download de arquivos, uploads, templates com JS inline, integrações (sistema de processos/1Doc,
  Autentique, SISCAC), admin, CI, `Dockerfile`, `docker-compose.yml`, `nginx/nginx.conf` e o código de
  simulação (branch `simulacao`).
- `python manage.py check --deploy` com `DEBUG=False` e `DEBUG=True`.
- `pip-audit -r requirements.txt` e `-r requirements-dev.txt`; `bandit -ll` em `apps`, `commons`, `DjangoProject`.
- `pytest tests/rbac`: 803 testes passaram (anônimo → login; usuário sem permissão → 403 em toda rota
  fora da lista de acesso contextual).
- Reprodução em nginx 1.24 da entrega por `X-Accel-Redirect` com a configuração do repositório.

## Resumo

| ID | Severidade | Tema | Local principal | Situação |
|---|---|---|---|---|
| SEG-01 | Crítica | Arquivo enviado é servido como `text/html`: XSS armazenado por upload | `apps/pagamentos/views/security/__init__.py`, `commons/shared/file_validators.py` | Corrigido (#434) |
| SEG-02 | Alta | Uploads gravados sem validação de tipo | `apps/pagamentos/views/fluxo_generico.py`, `apps/pagamentos/views/pre_payment/helpers.py` | Corrigido (#434) |
| SEG-03 | Alta | Dados bancários lidos do cadastro no momento do pagamento, editáveis por quem paga | `apps/pagamentos/views/helpers/audit_builders.py`, `apps/cadastros/actions.py` | Corrigido (#436) |
| SEG-04 | Alta | Dependências com vulnerabilidades conhecidas (Django, Pillow, pypdf) | `requirements.txt` | Corrigido (#434) |
| SEG-05 | Média | XSS por `innerHTML` sem escape na tela de lançamento | `apps/pagamentos/templates/pagamentos/contas_a_pagar.html` | Corrigido (#436) |
| SEG-06 | Média | Segregação de funções incompleta | `workflows/processo_pagamento.yaml`, `commons/workflow/engine.py` | Corrigido (#444), configurável |
| SEG-07 | Média | Admin permite contornar o workflow e alterar a trilha | `apps/pagamentos/admin.py` | Corrigido (#436, #443) |
| SEG-08 | Média | Propriedade de registro decidida por igualdade de e-mail | `commons/shared/access_utils.py` | Corrigido (#443) |
| SEG-09 | Média | Autenticação sem limite de tentativas, sem MFA, sessão longa | `settings.py` | Parcial (#443): sem MFA |
| SEG-10 | Média | `SECRET_KEY` de reserva pública aceita com `DEBUG=False` | `settings.py` | Corrigido (#443) |
| SEG-11 | Baixa | `CSRF_TRUSTED_ORIGINS` fixos para qualquer Codespace e localhost | `settings.py` | Corrigido (#443) |
| SEG-12 | Baixa | Redirecionamento aberto em `next` | `apps/pagamentos/views/fluxo_generico.py` | Corrigido (#434) |
| SEG-13 | Baixa | Injeção de fórmula em XLSX/CSV exportados | `apps/pagamentos/services/dossie_conselho.py`, `commons/integracoes/conciliacao.py`, `apps/pagamentos/views/helpers/reports.py` | Corrigido (#443) |
| SEG-14 | Baixa | Registro de acesso a arquivo grava o IP do nginx | `apps/pagamentos/views/security/__init__.py` | Corrigido (#443) |
| SEG-15 | Baixa | Vazamentos menores de informação a qualquer usuário logado | `apps/verbas_indenizatorias/views/diarias/apis.py`, `forms.py` | Corrigido |
| SEG-16 | Baixa | Valor da diária digitado pelo solicitante prevalece sem tabela | `apps/verbas_indenizatorias/models.py` | Corrigido (#443) |
| SEG-17 | Baixa | Endurecimento de infraestrutura | `Dockerfile`, `docker-compose.yml`, `nginx/nginx.conf`, `settings.py` | Corrigido; TLS opcional |
| SEG-18 | Baixa | Repositório público, `main` sem proteção, CI sem auditoria de dependências | GitHub, `.github/workflows/ci.yml` | Parcial: proteção de `main` pendente |

## Situação das correções

Atualizado em 2026-12-09.

| ID | PR | O que mudou |
|---|---|---|
| SEG-01 | #434 | `resposta_x_accel` define `Content-Type` explícito (PDF/JPEG/PNG inline, demais como anexo binário) e `nosniff`. |
| SEG-02 | #434 | Extensão precisa corresponder ao tipo real; receptor `pre_save` (`commons/shared/arquivos_guard.py`) valida todo arquivo novo, inclusive em `objects.create`. |
| SEG-03 | #436 | Destino do pagamento congelado na autorização (`destino_autorizado`); `lancar` recusa destino diferente; transição `revogar_autorizacao` para nova autorização. |
| SEG-04 | #434, #443 | Django 6.0.11, Pillow 13.0.0, pypdf 6.21.4; `pip-audit` na CI. |
| SEG-05 | #436 | Escape em `contas_a_pagar.html`. |
| SEG-06 | #444 | Guarda `nao_alterou_o_registro` em `autorizar` (`PAGAMENTOS_AUTORIZADOR_NAO_EDITOU_PROCESSO`); `WORKFLOW_SUPERUSUARIO_TEM_PAPEIS=False` tira os papéis de workflow do superusuário; conferência ≠ pagamento já existia (`PAGAMENTOS_CONFERENTE_DIFERENTE_DE_QUEM_PAGOU`), desligada no CRECI-SC por decisão do órgão: a separação entre quem lança/registra o comprovante e quem confere fica a cargo da distribuição interna de tarefas do setor. Guarda "pagador ≠ quem alterou dados bancários" descartada: o congelamento do destino (SEG-03) cobre o risco. |
| SEG-07 | #436, #443 | `ProcessoAdmin` com estado/destino somente leitura; registro de acesso a arquivo só leitura; "reverter" do histórico desabilitado. |
| SEG-08 | #443 | Propriedade só por vínculo explícito (`credor.usuario` ou o próprio usuário no campo). |
| SEG-09 | #443 | `django-axes`: bloqueio temporário por usuário + IP após falhas; sessão expira por inatividade e ao fechar o navegador. MFA adiado por decisão. |
| SEG-10 | #443 | `ImproperlyConfigured` com `DEBUG=False` e chave ausente, de exemplo ou `django-insecure`. |
| SEG-11 | #443 | Origens CSRF padrão só com `DEBUG=True`. |
| SEG-12 | #434 | `next` validado com `url_has_allowed_host_and_scheme`. |
| SEG-13 | #443 | `commons/shared/planilha.py` neutraliza fórmulas no dossiê, conciliação e CSV. |
| SEG-14 | #443 | `commons/shared/rede.ip_do_cliente` com `PROXIES_CONFIAVEIS`. |
| SEG-15 | #443, #446 | API de diárias iniciais limitada ao que o usuário pode ver; beneficiário só pessoa física. Download devolve 403 tanto para registro inexistente quanto para acesso negado. |
| SEG-16 | #443 | Valor da diária sem entrada manual em nenhum formulário; vale sempre a tabela de valores unitários. |
| SEG-17 | #443, #446 | Usuário sem privilégio no `Dockerfile`; `debug_toolbar` só com `DEBUG=True`; `LOGGING` na saída padrão; CSP em modo report-only com relatórios em `/csp-relatorio/`; TLS no nginx por `docker-compose.tls.yml` (ver docs/operacoes/deploy.md). Próximo passo: migrar os scripts inline e ativar a CSP bloqueante. |
| SEG-18 | #443, #446 | `permissions: contents: read` nos workflows, `pip-audit` na CI, actions fixadas por SHA. Pendente: proteção de `main` (configuração do GitHub). |

---

## Achados

### SEG-01 · Crítica · Arquivo enviado é servido como `text/html` (XSS armazenado por upload)

**Onde:** `apps/pagamentos/views/security/__init__.py` (`resposta_x_accel`), `nginx/nginx.conf` (`location /media/`),
`commons/shared/file_validators.py`.

**Problema:** `resposta_x_accel` cria `HttpResponse()` sem `Content-Type`; o Django usa o padrão
`text/html; charset=utf-8`. Com `X-Accel-Redirect`, o nginx mantém o `Content-Type` da resposta do
upstream. Reproduzido em nginx 1.24 com a configuração do repositório: `a.pdf` e `a.html` saem os dois
como `Content-Type: text/html; charset=utf-8` com `X-Content-Type-Options: nosniff`. O `nosniff` não
impede a renderização: o navegador interpreta o arquivo como HTML.

A validação de upload só olha os primeiros 2048 bytes com libmagic. Um arquivo que começa com `%PDF-`
seguido de `<script>` é aceito como `application/pdf` (verificado). A extensão original também é
mantida (`_safe_filename` preserva `.html`, `.svg`).

**Impacto:** qualquer funcionário com acesso contextual de upload (beneficiário na prestação de contas
da diária, dono da diária em rascunho, suprido) envia um "PDF" que executa script no domínio do GeCap
quando aberto pelo analista, operador, ordenador ou conselheiro. O preview abre o documento em `iframe`
da mesma origem (`xframe_options_sameorigin`), então basta visualizar. O script age com a sessão de
quem abriu: autorizar pagamentos, alterar dados bancários, ler qualquer processo. Efeito colateral: PDFs
legítimos também chegam como `text/html` atrás do nginx.

**Correção:**
1. Em `resposta_x_accel`, definir `Content-Type` explícito a partir do tipo validado (`application/pdf`,
   `image/jpeg`, `image/png`) e recusar qualquer outro.
2. No upload, exigir extensão coerente com o MIME detectado e regravar o nome com a extensão canônica
   (`.pdf`, `.jpg`, `.png`). Para PDF, validar a estrutura (abrir com `pypdf`) além da assinatura.
3. No nginx, em `location /media/`: `types { application/pdf pdf; image/jpeg jpg jpeg; image/png png; }`,
   `default_type application/octet-stream;` e `add_header Content-Security-Policy "sandbox" always;`.
4. Opcional: servir arquivos de um subdomínio separado sem cookies de sessão.
5. Teste automatizado: upload de polyglot `%PDF-...<script>` com nome `.html` deve ser recusado; resposta
   de download deve ter `Content-Type` diferente de `text/html`.

### SEG-02 · Alta · Uploads gravados sem validação de tipo

**Onde:**
- `apps/pagamentos/views/fluxo_generico.py` `_anexar` (campo `anexo` de transição genérica):
  `DocumentoProcesso.objects.create(arquivo=...)`.
- `apps/pagamentos/views/pre_payment/helpers.py` `_registrar_empenho_e_anexar_siscac`
  (arquivo SISCAC no empenho): `DocumentoProcesso.objects.create(arquivo=siscac_file)`.

**Problema:** o validador `validar_arquivo_seguro` está no campo do modelo, mas validadores de campo só
rodam em `full_clean()`/`ModelForm`. `objects.create()` grava qualquer arquivo, com qualquer extensão.
Em `executar_transicao_action` o arquivo é gravado antes de o motor conferir papel e guardas; a
transação desfaz a linha no banco, mas o arquivo fica no disco.

**Impacto:** HTML/SVG arbitrário no armazenamento; com SEG-01, XSS sem precisar de polyglot. Arquivos
órfãos gravados por qualquer usuário com leitura de processos.

**Correção:** chamar `validar_arquivo_seguro` (ou `full_clean`) antes de gravar; em
`executar_transicao_action`, rodar `wf.verificar(...)`/checar papel antes de anexar. Teste de varredura:
todo caminho que grava `FileField` recusa `.html`.

### SEG-03 · Alta · Dados bancários lidos do cadastro na hora do pagamento

**Onde:** `apps/pagamentos/views/helpers/audit_builders.py` (`detalhe_valor` lê `processo.credor.chave_pix`
e `processo.conta` no momento do lançamento); `apps/cadastros/actions.py` (`edit_credor_action`) e
`apps/cadastros/imports.py` (importação CSV atualiza `chave_pix`) exigem a mesma permissão
`pagamentos.operador_contas_a_pagar` usada para lançar.

**Problema:** a autorização do ordenador não congela o destino do dinheiro. Depois de autorizado, quem
opera contas a pagar pode trocar a chave PIX ou a conta do credor e lançar o pagamento para o novo
destino. O histórico (`simple_history`) registra a troca, mas nada bloqueia nem alerta.

**Impacto:** desvio de pagamento por um único usuário interno, o cenário de fraude mais comum em
setores financeiros.

**Correção:**
1. Na transição `autorizar`, gravar no processo um instantâneo do destino (forma, chave PIX ou
   banco/agência/conta, titular, CPF/CNPJ) e incluí-lo no termo de autorização.
2. O lançamento e a conferência usam o instantâneo; divergência entre instantâneo e cadastro atual
   gera bloqueio ou nova autorização.
3. Alteração de dados bancários de credor com processo em andamento: permissão própria, separada de
   lançar, com aviso na tela do ordenador.
4. Conferência compara o destino do comprovante com o instantâneo.

### SEG-04 · Alta · Dependências com vulnerabilidades conhecidas

**Onde:** `requirements.txt`. Resultado do `pip-audit` (2026-12-09):

| Pacote | Versão fixada | Avisos | Ação |
|---|---|---|---|---|
| Django | 6.0.3 | 35 (correções em 6.0.4 a 6.0.8) | atualizar para 6.0.11 (última da série) ou 6.1.x |
| Pillow | 11.1.0 | 72 | atualizar para a última versão estável |
| pypdf | 6.8.0 | 73 (correções até 6.21.4) | atualizar para ≥ 6.21.4 |

`requirements-dev.txt`: nenhum aviso.

**Impacto:** PDFs enviados por usuários são processados dentro da requisição (boleto, SISCAC,
comprovantes bancários, pdfplumber/pypdf): os avisos do pypdf incluem laços infinitos e consumo de
memória, ou seja, negação de serviço com um único arquivo. Os avisos do Django cobrem
`MultiPartParser`, cabeçalhos de cache e outros.

**Correção:** atualizar as três; adicionar `pip-audit` ao CI (falha em aviso novo); Dependabot ou
Renovate; limite de tempo/memória no processamento de PDF (worker separado ou `resource.setrlimit`).

### SEG-05 · Média · XSS por `innerHTML` sem escape na tela de lançamento

**Onde:** `apps/pagamentos/templates/pagamentos/contas_a_pagar.html`, linhas ~255–285: `p.credor`,
`p.detalhe_valor` (chave PIX/código de barras), `p.empenho`, `p.forma` entram em template literal
atribuído a `innerHTML` e em atributo `data-clipboard` sem escape.

**Problema:** nome de credor e chave PIX vêm de cadastro manual, importação CSV e caixa de demandas.
Um valor com `<img src=x onerror=...>` executa na sessão de quem abre o lote de pagamento.

**Correção:** usar `textContent`/`createElement`, ou a função `escapeHtml` já usada em
`apps/retencoes/templates/fiscal/painel_comprovantes.html`. Varredura dos 51 usos de `innerHTML`/
`insertAdjacentHTML`: os demais casos observados usam texto fixo, `escapeHtml` ou nomes de arquivo já
saneados; `home.html` e `partials/preview_modal.html` inserem `doc.tipo` sem escape (nome de tipo de
documento, cadastrado por administrador: baixo risco, mesma correção).

### SEG-06 · Média · Segregação de funções incompleta

**Onde:** `workflows/processo_pagamento.yaml`, `apps/pagamentos/workflow_regras.py` (`executor_diferente`),
`commons/workflow/engine.py` (`usuario_tem_papel`).

**Problema:**
- A única guarda de segregação é `executor_diferente` na conferência, desligada por padrão
  (`PAGAMENTOS_CONFERENTE_DIFERENTE_DE_QUEM_PAGOU=False`).
- Nada impede o mesmo usuário de cadastrar o processo, alterar o credor e autorizar, se tiver as duas
  permissões; ou de autorizar e lançar.
- Superusuário tem todos os papéis do workflow e passa por todas as telas.

**Correção:** matriz mínima de conflitos como guardas configuráveis (ligadas na instalação CRECI-SC):
autorizar ≠ quem cadastrou/editou o processo; lançar ≠ quem alterou dados bancários do credor (SEG-03);
conferir ≠ quem lançou. Contas de superusuário só para administração, sem operar processos
(`usuario_tem_papel` pode ignorar `is_superuser` por configuração). Relatório periódico de usuários com
papéis conflitantes.

**Configuração CRECI-SC:** `PAGAMENTOS_AUTORIZADOR_NAO_EDITOU_PROCESSO=True`,
`WORKFLOW_SUPERUSUARIO_TEM_PAPEIS=False`, autorização conjunta pelo overlay `workflows/instalacoes/creci_sc`.
`PAGAMENTOS_CONFERENTE_DIFERENTE_DE_QUEM_PAGOU=False`: a separação entre quem lança ou registra o
comprovante e quem confere fica a cargo da distribuição interna de tarefas do setor.

### SEG-07 · Média · Admin permite contornar o workflow e alterar a trilha

**Onde:** `apps/pagamentos/admin.py`.

**Problema:** `ProcessoAdmin` não declara `readonly_fields`, ao contrário de demandas, suprimentos,
verbas, retenções e valores a receber (todos com `estado` e `workflow_versao` somente leitura). O campo
`estado` de `Processo` pode ser trocado pelo admin sem transição, papel ou guarda. `SimpleHistoryAdmin`
permite reverter registros para versões antigas. `RegistroAcessoArquivoProcessual` está registrado com
edição e exclusão.

**Correção:** `readonly_fields = ("estado", "workflow_versao")` em `ProcessoAdmin`; registros de
auditoria (`RegistroAcessoArquivoProcessual`, histórico, transições) só leitura no admin
(`has_change_permission`/`has_delete_permission` → `False`); desabilitar "reverter" do histórico em
modelos financeiros; admin restrito a poucas contas, idealmente em caminho não padrão.

### SEG-08 · Média · Propriedade de registro decidida por igualdade de e-mail

**Onde:** `commons/shared/access_utils.py` `user_is_entity_owner`, usada como regra final em
`_has_access` do download seguro.

**Problema:** um usuário é tratado como dono de um processo, suprimento ou verba quando o e-mail do
credor/beneficiário vinculado é igual ao e-mail do usuário. E-mail de credor é campo livre editado por
contas a pagar e pela importação CSV, sem unicidade. Quem controla esse campo concede acesso aos
documentos de qualquer processo do credor a qualquer usuário.

**Correção:** decidir propriedade só por vínculo explícito (`credor.usuario_id == user.pk`,
`criado_por_id`), como já faz `apps/verbas_indenizatorias/views/diarias/access.py`; remover a
comparação por e-mail.

### SEG-09 · Média · Autenticação

**Onde:** `settings.py`, `django.contrib.auth.urls`.

**Problema:** sem limite de tentativas de login; sem segundo fator; sessão padrão de 2 semanas sem
expiração por inatividade (`SESSION_COOKIE_AGE`, `SESSION_EXPIRE_AT_BROWSER_CLOSE` não definidos).
Para ordenador de despesa e superusuário, uma senha vazada basta.

**Correção:** `django-axes` (ou limite no nginx em `/accounts/login/`); MFA (`django-otp`) obrigatório
para papéis que autorizam, lançam ou administram; `SESSION_COOKIE_AGE` de algumas horas com
`SESSION_SAVE_EVERY_REQUEST=True`.

### SEG-10 · Média · `SECRET_KEY` de reserva pública aceita com `DEBUG=False`

**Onde:** `settings.py`, linhas 28–40.

**Problema:** sem `SECRET_KEY` no ambiente, o sistema sobe com uma chave fixa presente no repositório
público, mesmo com `DEBUG=False`; há apenas um `warnings.warn`. `check --deploy` acusa `security.W009`.
Com a chave conhecida, valores assinados (cookie de mensagens, `signing`, tokens que dependem dela)
podem ser forjados.

**Correção:** `raise ImproperlyConfigured` quando `not DEBUG` e a chave estiver ausente ou começar
com `django-insecure`.

### SEG-11 · Baixa · `CSRF_TRUSTED_ORIGINS` fixos

**Onde:** `settings.py`, `_default_csrf_origins`.

**Problema:** `https://*.app.github.dev` (qualquer Codespace de qualquer pessoa) e origens `http://`
de localhost entram em todos os ambientes. O token CSRF continua exigido, então o efeito é perder a
checagem de origem como segunda barreira.

**Correção:** usar a lista padrão só com `DEBUG=True`; em produção, apenas `CSRF_TRUSTED_ORIGINS` do
ambiente.

### SEG-12 · Baixa · Redirecionamento aberto

**Onde:** `apps/pagamentos/views/fluxo_generico.py` `executar_transicao_action`: aceita `next` que
começa com `/`, o que inclui `//site-externo`.

**Correção:** `url_has_allowed_host_and_scheme`, como em `apps/pagamentos/views/pre_payment/helpers.py`.

### SEG-13 · Baixa · Injeção de fórmula em planilhas exportadas

**Onde:** `apps/pagamentos/services/dossie_conselho.py`, `commons/integracoes/conciliacao.py`
(`openpyxl ws.append`), `apps/pagamentos/views/helpers/reports.py` (CSV).

**Problema:** texto iniciado por `=`, `+`, `-`, `@` vira fórmula no Excel (openpyxl grava como fórmula).
Nome de credor ou descrição controlados por usuário chegam ao dossiê do Conselho Fiscal.

**Correção:** prefixar `'` em células de texto que começam com esses caracteres.

### SEG-14 · Baixa · IP do registro de acesso a arquivo

**Onde:** `download_arquivo_seguro` grava `REMOTE_ADDR`, que atrás do nginx é sempre o IP do proxy.

**Correção:** ler o IP real de `X-Forwarded-For`/`X-Real-IP` apenas quando a requisição vem do proxy
confiável (setting com IPs do proxy).

### SEG-15 · Baixa · Vazamentos menores a qualquer usuário logado

- `api_diarias_iniciais_por_beneficiario` lista número e datas de viagem das diárias de qualquer
  beneficiário (por id sequencial).
- O formulário de diária (aberto a qualquer funcionário) lista todos os credores no campo beneficiário,
  inclusive pessoas jurídicas e terceiros.
- `download_arquivo_seguro` devolve 404 antes de checar acesso (revela quais ids existem).

**Correção:** limitar a API e o campo beneficiário ao próprio usuário fora do backoffice; checar
acesso antes de distinguir inexistente de proibido.

### SEG-16 · Baixa · Valor da diária digitado pelo solicitante

**Onde:** `Diaria.save` recalcula `valor_total` só quando há valor unitário para o cargo; sem tabela,
prevalece o valor digitado em `DiariaForm` (campo aberto a qualquer funcionário).

**Correção:** tirar `valor_total` do formulário do solicitante; valor manual só pelo backoffice, com
registro de quem informou.

### SEG-17 · Baixa · Endurecimento de infraestrutura

- `Dockerfile`: processo roda como `root`; criar usuário sem privilégio (`USER app`).
- `docker-compose.yml`/`nginx.conf`: só porta 80, sem TLS; terminar TLS no nginx ou em proxy à frente,
  com `USE_X_FORWARDED_PROTO=True`.
- `debug_toolbar` em `INSTALLED_APPS` e primeiro no `MIDDLEWARE` em qualquer ambiente; hoje inerte sem
  `INTERNAL_IPS`, mas deve entrar só com `DEBUG=True`.
- Sem `Content-Security-Policy`. O volume de JS inline exige começar por `Content-Security-Policy-Report-Only`.
- Sem `LOGGING` configurado: eventos de 403, falhas de login e recusas de webhook não têm destino definido.
- `check --deploy` com `DEBUG=False` e chave definida não acusa outros problemas: HSTS, cookies
  seguros, `nosniff` e `X-Frame-Options` estão ligados.

### SEG-18 · Baixa · Repositório e CI

- Repositório `BS15/DjangoProject` é **público**; `main` sem proteção de branch (sem revisão
  obrigatória nem checks exigidos antes do merge).
- CI sem `pip-audit` e sem bloco `permissions:` (token com permissões padrão); actions referenciadas
  por tag, não por SHA.
- Histórico do git verificado: nenhuma chave ou senha real encontrada; `.env` está no `.gitignore`.
- O acervo de simulação (branch `simulacao`) usa CPFs fictícios com dígito verificador válido; podem
  coincidir com CPFs reais. Preferir CPFs de faixa inválida ou marcados como fictícios.

**Correção:** proteção de `main` com CI obrigatório; `permissions: contents: read` no workflow;
`pip-audit` no CI. Avaliar repositório privado enquanto houver achados críticos abertos, coerente com
`SECURITY.md` (que pede reporte privado de vulnerabilidades).

---

## Informativos (sem ação necessária ou falso positivo)

- **Webhook do sistema de processos** (`commons/integracoes/views.py` `aviso_view`): HMAC-SHA256 com
  `hmac.compare_digest`, recusa sem segredo configurado; corpo só sinaliza o evento e o conteúdo é
  buscado pelo adaptador. Sem proteção contra repetição, o que só reprocessa a busca. Único `csrf_exempt`.
- **Autentique**: token só por variável de ambiente, `https` fixo, `timeout=15`.
- **Simulação** (branch `simulacao`): chave Anthropic lida de `ANTHROPIC_API_KEY`/`SIMULACAO_ANTHROPIC_API_KEY`,
  nunca gravada; `--zerar-banco` exige `DEBUG=True`; sem `eval`/`exec`/`subprocess`.
- **bandit B318** em `apps/retencoes/services/reinf.py`: falso positivo (o XML analisado é gerado pelo
  próprio sistema).

## Controles verificados que funcionam

- `GlobalLoginRequiredMiddleware`: toda rota exige login, exceto login, estáticos e o webhook HMAC.
- Varredura RBAC automatizada (`tests/rbac/test_rbac_global.py`, 803 casos): usuário sem permissão
  recebe 403 em toda rota fora da lista de acesso contextual.
- Rotas de acesso contextual (diária, reembolso, prestação, suprimento) conferem o vínculo do objeto
  dentro da transação (`_pode_ver_diaria`, `_pode_editar_solicitacao`, `_pode_acessar_prestacao`,
  `pode_ver_reembolso`).
- Todas as 125 views `*_action` exigem POST; CSRF ativo.
- Motor de workflow confere papel, origem e guardas com `select_for_update` em toda transição.
- Download seguro: checagem de caminho contra `MEDIA_ROOT`, nome saneado no `Content-Disposition`,
  `location /media/` marcado `internal` no nginx.
- Arquivos temporários de comprovantes: caminho validado por expressão regular antes de abrir.
- Templates: sem `|safe` em dado de usuário (só `help_text` de formulário); `escapejs` onde há JS inline.
- Sem SQL bruto, `eval`, `pickle` ou `yaml.load` inseguro; YAML carregado com `safe_load`.
- `next` validado com `url_has_allowed_host_and_scheme` nas demais telas.
- Histórico (`simple_history`) em modelos financeiros e cadastrais.

## Ordem sugerida de correção

1. SEG-01 e SEG-02 juntos (Content-Type explícito, extensão canônica, validação em todo caminho de
   upload, cabeçalhos no nginx, testes).
2. SEG-04 (atualizar Django, Pillow, pypdf; `pip-audit` no CI).
3. SEG-03 e SEG-06 (instantâneo do destino na autorização; guardas de segregação configuráveis).
4. SEG-05, SEG-07, SEG-08, SEG-10 (correções pontuais).
5. SEG-09 antes de qualquer uso com dados reais (limite de tentativas, MFA para papéis críticos).
6. Demais itens de baixa severidade.
