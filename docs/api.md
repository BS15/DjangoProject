# Referência de API

## Autenticação e Autorização

Todas as rotas da aplicação requerem autenticação (via `GlobalLoginRequiredMiddleware`). Requisições sem sessão válida recebem redirecionamento para `/accounts/login/`.

Além da autenticação, os endpoints usam `@permission_required('app_label.codename', raise_exception=True)` como permissão-base e, em alguns fluxos, guardas contextuais adicionais (ownership ou permissão por etapa). Em fluxos HTML, negações contextuais podem retornar `messages + redirect` em vez de `HTTP 403` direto.

Consulte a [Matriz de Permissões](governanca/matriz_permissoes.md) para o mapeamento completo de codenames por perfil.

---

## Contrato de Erros Comuns

| Código | Significado | Como a UI trata |
|---|---|---|
| `400` | Entrada inválida (payload mal formado, parâmetro ausente) | Resposta JSON com `{"error": "mensagem"}` nos endpoints JSON; mensagem flash nos fluxos de formulário |
| `403` | Permissão negada (usuário autenticado mas sem codename) | HTTP 403 direto quando a negação ocorre no decorator |
| `404` | Recurso não encontrado | HTTP 404 padrão do Django |

Fluxos de formulário HTML surfaceiam erros de negócio via sistema de mensagens Django (`messages.error` / `messages.warning`) renderizados pelo partial `layouts/_messages.html`.

---

## Restrições de Upload de Arquivo

- **Formatos aceitos:** PDF, JPEG, PNG (validados por magic bytes).
- **Tamanho máximo:** 20 MB (configurado no Nginx via `client_max_body_size`).
- **Storage:** volume Docker `media_volume`, servido em `/media/` pelo Nginx.

---

## Domínio Fiscal

**Permissões:** por ação — ver [Catálogo de Permissões](governanca/catalogo_permissoes_grupos.md#fiscal).

### Endpoints de Formulário (HTML)

| Método | Path | Permissão | Descrição | Redirect sucesso |
|---|---|---|---|---|
| `POST` | `/retencoes/impostos/agrupar/action/` | `retencoes.pode_agrupar_retencoes` | Agrupa `RetencaoImposto` selecionadas em um `Processo` de recolhimento | `pagamentos:process_detail(pk)` |
| `POST` | `/retencoes/impostos/anexar-documentos/action/` | `retencoes.pode_registrar_recolhimento` | Anexa guia, comprovante e relatório mensal a processos de recolhimento | `painel_impostos_view` |

### Endpoints JSON / File Response

| Método | Path | Permissão | Descrição | Resposta sucesso |
|---|---|---|---|---|
| `POST` | `/retencoes/reinf/gerar-lotes/action/` | `retencoes.pode_gerar_reinf` | Gera XMLs de lotes EFD-Reinf para a competência informada | `200` + arquivo ZIP |
| `POST` | `/retencoes/reinf/transmitir-lotes/action/` | `retencoes.pode_transmitir_reinf` | Placeholder de transmissão EFD-Reinf (retorna aviso e redirect para painel) | Redirect `painel_reinf_view` |

**Parâmetros — `/retencoes/reinf/gerar-lotes/action/`:**

| Campo | Tipo | Obrigatório | Formato |
|---|---|---|---|
| `competencia` | string | sim | `AAAA-MM` |

**Erros — `/retencoes/reinf/gerar-lotes/action/`:** `400` quando competência ausente ou inválida; `404` quando não há lotes elegíveis.

---

## Domínio Verbas Indenizatórias

**Permissões:** ver [Matriz de Permissões](governanca/matriz_permissoes.md) — seção Verbas Indenizatórias.

### Endpoints de Formulário (HTML)

| Método | Path | Permissão | Descrição | Redirect sucesso |
|---|---|---|---|---|
| `POST` | `/verbas/diarias/nova/action/` | `verbas_indenizatorias.pode_criar_diarias` | Cria diária em status `RASCUNHO` | `gerenciar_diaria(pk)` |
| `POST` | `/verbas/diarias/<pk>/solicitar-autorizacao/` | `verbas_indenizatorias.pode_gerenciar_diarias` | Avança diária para `SOLICITADA` | `gerenciar_diaria(pk)` |
| `POST` | `/verbas/diarias/<pk>/autorizar/` | `verbas_indenizatorias.pode_gerenciar_diarias` | Avança diária para `APROVADA` apenas quando o usuário é o proponente vinculado da diária | `gerenciar_diaria(pk)` |
| `POST` | `/verbas/agrupar/<tipo_verba>/` | `verbas_indenizatorias.pode_agrupar_verbas` | Agrupa itens elegíveis em processo de pagamento | `editar_processo_verbas(pk)` |

---

## Domínio Suprimentos de Fundos

**Permissões:** `suprimentos.acesso_backoffice` (cadastro/cancelamento) + permissões granulares por etapa.

### Endpoints de Formulário (HTML)

| Método | Path | Permissão | Descrição | Redirect sucesso |
|---|---|---|---|---|
| `POST` | `/suprimentos/novo/action/` | `suprimentos.acesso_backoffice` | Cria `SuprimentoDeFundos` (status `ABERTO`) e `Processo` em `A EMPENHAR` | `gerenciar_suprimento_view(pk)` |
| `POST` | `/suprimentos/<pk>/despesas/adicionar/action/` | `suprimentos.pode_adicionar_despesas_suprimento` | Registra despesa e anexo de comprovante no suprimento | `gerenciar_suprimento_view(pk)` |
| `POST` | `/suprimentos/<pk>/fechar/action/` | `suprimentos.pode_encerrar_suprimento` | Encerra suprimento; Processo vai para `PAGO - EM CONFERÊNCIA` | `suprimentos_list` |
| `POST` | `/suprimentos/<pk>/prestacao/enviar/action/` | `suprimentos.pode_gerir_prestacao_contas_suprimento` | Suprido envia prestação para revisão (status `ENVIADA`) | `gerenciar_suprimento_view(pk)` |
| `POST` | `/suprimentos/prestacoes/<pk>/aprovar/action/` | `suprimentos.pode_gerir_prestacao_contas_suprimento` | Operador aprova prestação; gera devolução do saldo remanescente | `revisar_prestacoes_suprimento` |

---

## Domínio Pagamentos (Core)

**Permissões:** ver [Matriz de Permissões](governanca/matriz_permissoes.md) — seção Pagamentos.

> **Nota:** as permissões do fluxo principal usam o namespace `pagamentos.*`, conforme decorators e permissões declaradas no modelo financeiro principal.

### Endpoints de Formulário (HTML) — Seleção Principal

| Método | Path | Permissão | Descrição |
|---|---|---|---|
| `POST` | `/adicionar/action/` | `pagamentos.pode_editar_processos_pagamento` | Cria novo processo financeiro |
| `POST` | `/processos/enviar-autorizacao/action/` | `pagamentos.operador_contas_a_pagar` | Envia processos elegíveis para a etapa de autorização |
| `POST` | `/processo/<pk>/avancar-para-pagamento/action/` | `pagamentos.operador_contas_a_pagar` | Avança processo para próxima etapa (turnpike aplicado) |
| `POST` | `/processos/autorizar-pagamento/action/` | `pagamentos.pode_autorizar_pagamento` | Autoriza processos em lote |
| `POST` | `/liquidacoes/atestar/<pk>/` | acesso contextual: fiscal da liquidação (`liquidacao.fiscal_contrato`) ou backoffice com `pagamentos.operador_contas_a_pagar` | Alterna ateste da nota fiscal |
| `POST` | `/processos/contabilizacao/<pk>/aprovar/action/` | `pagamentos.pode_contabilizar` | Registro contábil pós-pagamento |
| `POST` | `/processos/arquivamento/<pk>/executar/action/` | `pagamentos.pode_arquivar` | Arquivamento definitivo |
| `POST` | `/contingencias/nova/enviar/action/` | `pagamentos.operador_contas_a_pagar` | Abre contingência processual |
| `POST` | `/contingencias/<pk>/analisar/action/` | `pagamentos.operador_contas_a_pagar` + permissão da etapa (`pode_aprovar_contingencia_supervisor`, `pode_aprovar_contingencia_ordenador`, `pode_aprovar_contingencia_conselho`, `pode_revisar_contingencia_contadora`) | Aprova/recusa contingência conforme etapa |

### Endpoints JSON

| Método | Path | Permissão | Descrição | Resposta sucesso |
|---|---|---|---|---|
| `POST` | `/api/detalhes-pagamento/` | `pagamentos.operador_contas_a_pagar` | Retorna resumo de detalhes de pagamento para processos selecionados | `200` JSON |
| `POST` | `/api/comprovantes/fatiar/` | `pagamentos.operador_contas_a_pagar` | Fatia o PDF de comprovantes do banco e devolve os dados extraídos | `200` JSON (`sucesso`, `comprovantes`) |
| `POST` | `/api/comprovantes/vincular/` | `pagamentos.operador_contas_a_pagar` | Vincula comprovantes ao processo e avança para `PAGO - EM CONFERÊNCIA` | `200` JSON (`sucesso`) |

---

## Domínio Cadastros (Credores)

**Permissão base:** `pagamentos.operador_contas_a_pagar`

### Endpoints de Formulário (HTML)

| Método | Path | Permissão | Descrição | Redirect sucesso |
|---|---|---|---|---|
| `POST` | `/cadastros/credores/novo/action/` | `pagamentos.operador_contas_a_pagar` | Cadastra novo credor | `gerenciar_credor_view(pk)` |
| `POST` | `/cadastros/credores/<pk>/editar/action/` | `pagamentos.operador_contas_a_pagar` | Atualiza dados cadastrais e bancários | `gerenciar_credor_view(pk)` |

---

## Referência Automática de Módulos

::: commons

::: apps.cadastros

::: apps.retencoes

::: apps.pagamentos

::: apps.suprimentos

::: apps.verbas_indenizatorias
