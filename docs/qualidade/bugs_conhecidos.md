# Registro de Defeitos Conhecidos

!!! info "Arquivo gerado"
    Gerado por `pytest --known-bugs-report=docs/qualidade/bugs_conhecidos.md`.
    A fonte da verdade é `tests/known_bugs.py`; não edite este arquivo à mão.

Última geração: 2026-12-03 · Total de defeitos: 27

## Resumo por severidade

| Severidade | Significado | Qtd. |
|---|---|---|
| S1-CRÍTICA | Quebra o fluxo feliz documentado ou viola controle financeiro/segurança. | 12 |
| S2-ALTA | Exceção documentada não é tratada (erro 500, estado inconsistente). | 7 |
| S3-MÉDIA | Divergência funcional com contorno disponível. | 7 |
| S4-BAIXA | Divergência documentação × código sem impacto funcional direto. | 1 |

## Índice

| ID | Sev. | Área | Título | Status na última execução |
|---|---|---|---|---|
| [BUG-005](#bug-005) | S1-CRÍTICA | pagamentos | Recusa de autorização aceita processo em qualquer status (máquina de estados violada) | 🔴 reproduz |
| [BUG-006](#bug-006) | S1-CRÍTICA | pagamentos | Aprovação direta de contabilização aceita processo fora de 'PAGO - A CONTABILIZAR' | 🔴 reproduz |
| [BUG-007](#bug-007) | S1-CRÍTICA | pagamentos | Aprovação direta do conselho ignora status e reunião ativa | 🔴 reproduz |
| [BUG-008](#bug-008) | S1-CRÍTICA | pagamentos | Registro de empenho impossível: metadado criado antes do arquivo (ValidationError → 500) | 🔴 reproduz |
| [BUG-009](#bug-009) | S1-CRÍTICA | pagamentos | Vínculo de comprovante falha com IntegrityError (tipo_id NULL) | 🔴 reproduz |
| [BUG-010](#bug-010) | S1-CRÍTICA | pagamentos | Etapa sem rota: ateste de nota fiscal | 🔴 reproduz |
| [BUG-011](#bug-011) | S1-CRÍTICA | pagamentos / governança | Perfis canônicos de backoffice não criam nem editam processos (403) | 🔴 reproduz |
| [BUG-012](#bug-012) | S1-CRÍTICA | pagamentos | Contingência fica APROVADA mesmo quando a aplicação dos dados falha | 🔴 reproduz |
| [BUG-013](#bug-013) | S1-CRÍTICA | verbas_indenizatorias | Diária: solicitar autorização a partir de qualquer status | 🔴 reproduz |
| [BUG-014](#bug-014) | S1-CRÍTICA | retencoes / governança | Permissão retencoes.acesso_backoffice não é provisionada — módulo fiscal só para superusuário | 🔴 reproduz |
| [BUG-015](#bug-015) | S1-CRÍTICA | retencoes | Processo de IMPOSTOS nunca satisfaz o turnpike de comprovantes | 🔴 reproduz |
| [BUG-016](#bug-016) | S1-CRÍTICA | retencoes | Preparar revisão de agrupamento redireciona para nome inexistente (500) | 🔴 reproduz |
| [BUG-017](#bug-017) | S2-ALTA | pagamentos | Gestão de reuniões do conselho quebrada (campo 'data' inexistente) | 🔴 reproduz |
| [BUG-018](#bug-018) | S2-ALTA | pagamentos / governança | Contingência: ordenador, contador e conselheiro canônicos recebem 403 na análise | 🔴 reproduz |
| [BUG-019](#bug-019) | S2-ALTA | pagamentos | Abertura de contingência com novo valor líquido: Decimal não serializável (500) | 🔴 reproduz |
| [BUG-020](#bug-020) | S2-ALTA | suprimentos / verbas | Extrator de devolução duplicado em commons lê campos errados | 🔴 reproduz |
| [BUG-021](#bug-021) | S2-ALTA | pagamentos | IDs não numéricos em ações de lote causam 500 | 🔴 reproduz |
| [BUG-022](#bug-022) | S2-ALTA | cadastros / desenvolvedor | Templates/telas quebradas fora da esteira (500) | 🔴 reproduz |
| [BUG-023](#bug-023) | S2-ALTA | verbas_indenizatorias | Views sem @permission_required | 🔴 reproduz |
| [BUG-024](#bug-024) | S3-MÉDIA | pagamentos | Pauta do conselho aceita processos não contabilizados | 🔴 reproduz |
| [BUG-025](#bug-025) | S3-MÉDIA | pagamentos | Cancelamento de processo arquivado ou já cancelado é aceito | 🔴 reproduz |
| [BUG-026](#bug-026) | S3-MÉDIA | pagamentos | Contingência pré-autorização sem ordenador pula a contadora | 🔴 reproduz |
| [BUG-027](#bug-027) | S3-MÉDIA | suprimentos / governança | Suprimento: hub barra o backoffice e grupo canônico não concede suprimento | 🔴 reproduz |
| [BUG-028](#bug-028) | S3-MÉDIA | suprimentos | Suprimento: despesa aceita após envio da prestação | 🔴 reproduz |
| [BUG-029](#bug-029) | S3-MÉDIA | suprimentos | Cancelamento de suprimento grava tipo divergente | 🔴 reproduz |
| [BUG-030](#bug-030) | S3-MÉDIA | verbas_indenizatorias | Diária em RASCUNHO sem processo não pode ser cancelada | 🔴 reproduz |
| [BUG-031](#bug-031) | S4-BAIXA | retencoes | Agrupamento de retenções redireciona ao detalhe, não à edição do processo | 🔴 reproduz |

## Detalhamento

### BUG-005

**Recusa de autorização aceita processo em qualquer status (máquina de estados violada)**

- **Severidade:** S1-CRÍTICA
- **Área:** pagamentos
- **Comportamento documentado:** Recusa do ordenador só vale para 'A PAGAR - ENVIADO PARA AUTORIZAÇÃO'.
- **Comportamento observado:** Processo ARQUIVADO, PAGO - EM CONFERÊNCIA ou A EMPENHAR volta para 'A PAGAR - PENDENTE AUTORIZAÇÃO'.
- **Referência na documentação:** docs/fluxos/pagamentos.md §11
- **Local provável no código:** apps/pagamentos/views/payment/autorizacao/actions.py:30 (recusar_autorizacao_action)
- **Sugestão de correção:** Validar status de origem antes de transicionar (como as actions em lote fazem).
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_excecoes.py::TestMaquinaDeEstados::test_recusa_de_autorizacao_so_vale_para_processo_enviado[A EMPENHAR]`
    - `tests/fluxos/test_pagamentos_excecoes.py::TestMaquinaDeEstados::test_recusa_de_autorizacao_so_vale_para_processo_enviado[ARQUIVADO]`
    - `tests/fluxos/test_pagamentos_excecoes.py::TestMaquinaDeEstados::test_recusa_de_autorizacao_so_vale_para_processo_enviado[PAGO - EM CONFER\xcaNCIA]`

### BUG-006

**Aprovação direta de contabilização aceita processo fora de 'PAGO - A CONTABILIZAR'**

- **Severidade:** S1-CRÍTICA
- **Área:** pagamentos
- **Comportamento documentado:** Só processos PAGO - A CONTABILIZAR podem ser contabilizados.
- **Comportamento observado:** Processos A EMPENHAR / A PAGAR - AUTORIZADO saltam para 'CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL'.
- **Referência na documentação:** docs/fluxos/pagamentos.md §15
- **Local provável no código:** apps/pagamentos/views/post_payment/contabilizacao/actions.py:46
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_excecoes.py::TestMaquinaDeEstados::test_aprovacao_direta_de_contabilizacao_exige_status_a_contabilizar[A EMPENHAR]`
    - `tests/fluxos/test_pagamentos_excecoes.py::TestMaquinaDeEstados::test_aprovacao_direta_de_contabilizacao_exige_status_a_contabilizar[A PAGAR - AUTORIZADO]`

### BUG-007

**Aprovação direta do conselho ignora status e reunião ativa**

- **Severidade:** S1-CRÍTICA
- **Área:** pagamentos
- **Comportamento documentado:** Conselho aprova apenas processos CONTABILIZADO incluídos em pauta de reunião ativa.
- **Comportamento observado:** Processo sem reunião, ou ainda em A PAGAR - PENDENTE AUTORIZAÇÃO, vira 'APROVADO - PENDENTE ARQUIVAMENTO'.
- **Referência na documentação:** docs/fluxos/pagamentos.md §16
- **Local provável no código:** apps/pagamentos/views/post_payment/conselho/actions.py:13
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_excecoes.py::TestMaquinaDeEstados::test_aprovacao_direta_do_conselho_exige_reuniao_ativa`
    - `tests/fluxos/test_pagamentos_excecoes.py::TestMaquinaDeEstados::test_aprovacao_direta_do_conselho_exige_status_contabilizado`

### BUG-008

**Registro de empenho impossível: metadado criado antes do arquivo (ValidationError → 500)**

- **Severidade:** S1-CRÍTICA
- **Área:** pagamentos
- **Comportamento documentado:** Upload do PDF SISCAC com nº/data de empenho leva o processo a AGUARDANDO LIQUIDAÇÃO; sem documento orçamentário a transição é recusada com mensagem.
- **Comportamento observado:** registrar_empenho_action salva DocumentoOrcamentario sem arquivo/tipo; o selo de domínio levanta ValidationError não tratada → HTTP 500 nos dois cenários. Toda a esteira para na etapa 2.
- **Referência na documentação:** docs/fluxos/pagamentos.md §8
- **Local provável no código:** apps/pagamentos/views/pre_payment/empenho/actions.py:22
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_excecoes.py::TestTurnpikes::test_empenho_sem_documento_orcamentario_e_bloqueado`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_empenho_com_pdf_siscac_avanca_para_aguardando_liquidacao`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::test_esteira_completa_via_http`

### BUG-009

**Vínculo de comprovante falha com IntegrityError (tipo_id NULL)**

- **Severidade:** S1-CRÍTICA
- **Área:** pagamentos
- **Comportamento documentado:** Vincular comprovante leva LANÇADO → PAGO - EM CONFERÊNCIA; valor divergente é bloqueado pelo turnpike.
- **Comportamento observado:** ComprovantePagamento é criado sem 'tipo' (NOT NULL) → IntegrityError → HTTP 500.
- **Referência na documentação:** docs/fluxos/pagamentos.md §13
- **Local provável no código:** apps/pagamentos/views/payment/comprovantes/** (api_vincular_comprovantes)
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_excecoes.py::TestTurnpikes::test_comprovante_com_valor_divergente_e_bloqueado`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_vincular_comprovante_avanca_para_pago_em_conferencia`

### BUG-010

**Etapa sem rota: ateste de nota fiscal**

- **Severidade:** S1-CRÍTICA
- **Área:** pagamentos
- **Comportamento documentado:** alternar_ateste_nota_action acessível pela UI.
- **Comportamento observado:** A view existe mas não está em urls.py; o ateste é inviável pela interface. (Painel e vínculo de comprovantes foram roteados na correção do BUG-001.)
- **Referência na documentação:** docs/fluxos/pagamentos.md §9
- **Local provável no código:** apps/pagamentos/urls.py
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_ateste_de_nota_fiscal_pelo_painel`

### BUG-011

**Perfis canônicos de backoffice não criam nem editam processos (403)**

- **Severidade:** S1-CRÍTICA
- **Área:** pagamentos / governança
- **Comportamento documentado:** FUNCIONARIO(A) CONTAS A PAGAR e SUPERVISOR(A) criam processos e acessam o hub de edição.
- **Comportamento observado:** processo_create, add_process_action, processo_edit_detail e spokes exigem permissão que setup_headstart não concede aos grupos canônicos → 403.
- **Referência na documentação:** docs/fluxos/pagamentos.md §§6-7; docs/governanca/catalogo_permissoes_grupos.md
- **Local provável no código:** commons/management/commands/setup_headstart.py; apps/pagamentos/views/pre_payment/cadastro/**
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_hub_de_edicao_abre_para_operador`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_operador_contas_a_pagar_consegue_criar_processo`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_spoke_documentos_fiscais_abre`
    - `tests/rbac/test_matriz_permissoes.py::test_matriz_de_permissoes[add_process_action-operador-permite]`
    - `tests/rbac/test_matriz_permissoes.py::test_matriz_de_permissoes[add_process_action-supervisor-permite]`
    - `tests/rbac/test_matriz_permissoes.py::test_matriz_de_permissoes[processo_create-operador-permite]`
    - `tests/rbac/test_matriz_permissoes.py::test_matriz_de_permissoes[processo_create-supervisor-permite]`
    - `tests/rbac/test_matriz_permissoes.py::test_matriz_de_permissoes[processo_edit_detail-operador-permite]`
    - `tests/rbac/test_matriz_permissoes.py::test_matriz_de_permissoes[processo_edit_detail-supervisor-permite]`

### BUG-012

**Contingência fica APROVADA mesmo quando a aplicação dos dados falha**

- **Severidade:** S1-CRÍTICA
- **Área:** pagamentos
- **Comportamento documentado:** Aprovação final e aplicação dos dados propostos são atômicas.
- **Comportamento observado:** processar_aprovacao_contingencia marca APROVADA e libera em_contingencia sem aplicar os dados.
- **Referência na documentação:** docs/fluxos/pagamentos.md §5
- **Local provável no código:** apps/pagamentos/views/helpers/contingencias.py:228
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_excecoes.py::TestContingencia::test_aprovacao_que_falha_na_aplicacao_nao_deixa_contingencia_aprovada`

### BUG-013

**Diária: solicitar autorização a partir de qualquer status**

- **Severidade:** S1-CRÍTICA
- **Área:** verbas_indenizatorias
- **Comportamento documentado:** solicitar_autorizacao_diaria_action só faz RASCUNHO → SOLICITADA.
- **Comportamento observado:** Diárias APROVADA, PAGA e CANCELADA voltam para SOLICITADA.
- **Referência na documentação:** docs/fluxos/diarias.md (diagrama de estados)
- **Local provável no código:** apps/verbas_indenizatorias/views/diarias/actions.py:167
- **Testes que reproduzem:**
    - `tests/fluxos/test_diarias.py::TestExcecoesDiaria::test_solicitar_autorizacao_so_a_partir_de_rascunho[APROVADA]`
    - `tests/fluxos/test_diarias.py::TestExcecoesDiaria::test_solicitar_autorizacao_so_a_partir_de_rascunho[CANCELADO / ANULADO]`
    - `tests/fluxos/test_diarias.py::TestExcecoesDiaria::test_solicitar_autorizacao_so_a_partir_de_rascunho[PAGA]`

### BUG-014

**Permissão retencoes.acesso_backoffice não é provisionada — módulo fiscal só para superusuário**

- **Severidade:** S1-CRÍTICA
- **Área:** retencoes / governança
- **Comportamento documentado:** Permissão existe no banco (Meta.permissions/migração/bootstrap) e é atribuída ao operador fiscal.
- **Comportamento observado:** Nenhum modelo de 'retencoes' declara a permissão e setup_headstart não a cria.
- **Referência na documentação:** docs/governanca/catalogo_permissoes_grupos.md (Observação); matriz_permissoes.md
- **Local provável no código:** apps/retencoes/models.py; commons/management/commands/setup_headstart.py
- **Testes que reproduzem:**
    - `tests/fluxos/test_retencoes.py::test_permissao_backoffice_fiscal_esta_provisionada`

### BUG-015

**Processo de IMPOSTOS nunca satisfaz o turnpike de comprovantes**

- **Severidade:** S1-CRÍTICA
- **Área:** retencoes
- **Comportamento documentado:** Após anexar guia+comprovante+relatório (§5), o processo pode ir para PAGO - EM CONFERÊNCIA (§6).
- **Comportamento observado:** A anexação cria DocumentoProcesso (ordens 97-99), mas o turnpike exige DocumentoPagamentoImposto; criar_documentos_pagamento_impostos não é chamado por nenhum código de produção.
- **Referência na documentação:** docs/fluxos/retencoes.md §§5-6
- **Local provável no código:** apps/retencoes/services/impostos.py:115,163; apps/retencoes/views/impostos/actions.py
- **Testes que reproduzem:**
    - `tests/fluxos/test_retencoes.py::TestFluxoFelizRetencoes::test_processo_impostos_documentado_passa_no_turnpike_de_comprovantes`

### BUG-016

**Preparar revisão de agrupamento redireciona para nome inexistente (500)**

- **Severidade:** S1-CRÍTICA
- **Área:** retencoes
- **Comportamento documentado:** Redirect para retencoes:revisar_agrupamento_detail?ids=...
- **Comportamento observado:** reverse('revisar_agrupamento_retencoes_view') → NoReverseMatch.
- **Referência na documentação:** docs/fluxos/retencoes.md §3.1
- **Local provável no código:** apps/retencoes/views/impostos/actions.py:34
- **Testes que reproduzem:**
    - `tests/fluxos/test_retencoes.py::TestFluxoFelizRetencoes::test_preparar_revisao_redireciona_com_ids`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[revisar_agrupamento_retencoes_view]`

### BUG-017

**Gestão de reuniões do conselho quebrada (campo 'data' inexistente)**

- **Severidade:** S2-ALTA
- **Área:** pagamentos
- **Comportamento documentado:** Conselheiro lista e cria reuniões (pagamentos.md §16.1).
- **Comportamento observado:** Consulta/criação usa 'data' em vez de 'data_reuniao' → FieldError/500 em reunioes_list e na criação.
- **Referência na documentação:** docs/fluxos/pagamentos.md §16.1
- **Local provável no código:** apps/pagamentos/views/post_payment/reunioes/{panels,actions}.py
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_conselheiro_cria_reuniao`
    - `tests/integridade/test_smoke_paginas.py::test_pagina_abre_sem_erro[pagamentos:reunioes_list]`

### BUG-018

**Contingência: ordenador, contador e conselheiro canônicos recebem 403 na análise**

- **Severidade:** S2-ALTA
- **Área:** pagamentos / governança
- **Comportamento documentado:** Cada aprovador canônico alcança analisar_contingencia_action na sua etapa.
- **Comportamento observado:** A action exige permissão que só o backoffice possui; a cadeia trava em PENDENTE_ORDENADOR.
- **Referência na documentação:** docs/fluxos/pagamentos.md §5 (tabela de permissões por etapa)
- **Local provável no código:** apps/pagamentos/views/support/contingencia/actions.py:103
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_excecoes.py::TestContingencia::test_cadeia_completa_pos_pagamento_aplica_dados_propostos`
    - `tests/rbac/test_matriz_permissoes.py::test_matriz_de_permissoes[analisar_contingencia_action-conselheiro-permite]`
    - `tests/rbac/test_matriz_permissoes.py::test_matriz_de_permissoes[analisar_contingencia_action-contador-permite]`
    - `tests/rbac/test_matriz_permissoes.py::test_matriz_de_permissoes[analisar_contingencia_action-ordenador-permite]`

### BUG-019

**Abertura de contingência com novo valor líquido: Decimal não serializável (500)**

- **Severidade:** S2-ALTA
- **Área:** pagamentos
- **Comportamento documentado:** Proposta com valor monetário é aceita.
- **Comportamento observado:** dados_propostos recebe Decimal → TypeError: Object of type Decimal is not JSON serializable.
- **Referência na documentação:** docs/fluxos/pagamentos.md §5
- **Local provável no código:** apps/pagamentos/views/support/contingencia/actions.py (abertura)
- **Sugestão de correção:** Serializar com DjangoJSONEncoder ou converter para str.
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_excecoes.py::TestContingencia::test_abertura_propondo_novo_valor_liquido`

### BUG-020

**Extrator de devolução duplicado em commons lê campos errados**

- **Severidade:** S2-ALTA
- **Área:** suprimentos / verbas
- **Comportamento documentado:** Campos 'comprovante_devolucao' e 'motivo_devolucao' (cancelamento.md §1).
- **Comportamento observado:** commons/shared/views.py lê 'comprovante' e 'motivo' — cancelar suprimento/jeton/reembolso/auxílio pago com devolução é sempre recusado ('O comprovante da devolução é obrigatório').
- **Referência na documentação:** docs/fluxos/cancelamento.md §1
- **Local provável no código:** commons/shared/views.py:58
- **Sugestão de correção:** Remover a cópia e usar apps.pagamentos.services.cancelamentos.extrair_dados_devolucao_do_post.
- **Testes que reproduzem:**
    - `tests/fluxos/test_suprimentos.py::TestCancelamentoSuprimento::test_suprimento_encerrado_com_devolucao_cancela_atomicamente`

### BUG-021

**IDs não numéricos em ações de lote causam 500**

- **Severidade:** S2-ALTA
- **Área:** pagamentos
- **Comportamento documentado:** Entrada inválida gera mensagem, não erro de servidor.
- **Comportamento observado:** int('abc') não tratado em separar_para_lancamento_bancario_action → ValueError/500.
- **Referência na documentação:** docs/fluxos/pagamentos.md §12
- **Local provável no código:** apps/pagamentos/views/payment/lancamento/actions.py:15
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_excecoes.py::TestMaquinaDeEstados::test_ids_invalidos_na_separacao_de_lancamento_nao_quebram`

### BUG-022

**Templates/telas quebradas fora da esteira (500)**

- **Severidade:** S2-ALTA
- **Área:** cadastros / desenvolvedor
- **Comportamento documentado:** Todas as páginas GET abrem para o superusuário.
- **Comportamento observado:** cadastros:template_csv_credores: NameError 'csv' não importado; desenvolvedor:gerar_dados_fake_list e templates do painel dev referenciam 'gerar_dados_fake', 'painel_permissoes_dev', 'painel_teste_pdfs', 'gerar_pdf_fake' sem namespace.
- **Referência na documentação:** docs/arquitetura/manager_worker.md (contrato de páginas)
- **Local provável no código:** apps/cadastros/views/**; apps/desenvolvedor/**
- **Testes que reproduzem:**
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[desenvolvedor:gerar_dados_fake]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[desenvolvedor:painel_permissoes_dev]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[desenvolvedor:painel_teste_pdfs]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[documentos_fiscais]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[gerar_pdf_fake]`
    - `tests/integridade/test_smoke_paginas.py::test_pagina_abre_sem_erro[cadastros:template_csv_credores]`
    - `tests/integridade/test_smoke_paginas.py::test_pagina_abre_sem_erro[desenvolvedor:gerar_dados_fake_list]`

### BUG-023

**Views sem @permission_required**

- **Severidade:** S2-ALTA
- **Área:** verbas_indenizatorias
- **Comportamento documentado:** Toda view declara permissão (domain_knowledge.md §4).
- **Comportamento observado:** api_add_documento_verba e tabela_valores_unitarios_list ficam acessíveis a qualquer usuário logado.
- **Referência na documentação:** docs/arquitetura/domain_knowledge.md §4; docs/governanca/matriz_permissoes.md
- **Local provável no código:** apps/verbas_indenizatorias/views/**
- **Testes que reproduzem:**
    - `tests/integridade/test_integridade_rotas.py::test_view_declara_permission_required[verbas_indenizatorias:api_add_documento_verba]`
    - `tests/integridade/test_integridade_rotas.py::test_view_declara_permission_required[verbas_indenizatorias:tabela_valores_unitarios_list]`

### BUG-024

**Pauta do conselho aceita processos não contabilizados**

- **Severidade:** S3-MÉDIA
- **Área:** pagamentos
- **Comportamento documentado:** Somente CONTABILIZADO - PARA APRECIAÇÃO entra em pauta.
- **Comportamento observado:** Processo em outro status recebe reuniao_conselho.
- **Referência na documentação:** docs/fluxos/pagamentos.md §16.2
- **Local provável no código:** apps/pagamentos/views/post_payment/reunioes/actions.py
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_excecoes.py::TestMaquinaDeEstados::test_pauta_do_conselho_aceita_somente_processos_contabilizados`

### BUG-025

**Cancelamento de processo arquivado ou já cancelado é aceito**

- **Severidade:** S3-MÉDIA
- **Área:** pagamentos
- **Comportamento documentado:** ARQUIVADO não pode ser cancelado; cancelar duas vezes não gera segundo CancelamentoProcessual.
- **Comportamento observado:** ARQUIVADO vira CANCELADO / ANULADO; repetir a action cria um segundo registro.
- **Referência na documentação:** docs/fluxos/pagamentos.md §§3, 18; cancelamento.md
- **Local provável no código:** apps/pagamentos/views/support/cancelamento/actions.py:23
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_excecoes.py::TestCancelamento::test_processo_arquivado_nao_pode_ser_cancelado`
    - `tests/fluxos/test_pagamentos_excecoes.py::TestCancelamento::test_processo_ja_cancelado_nao_gera_segundo_cancelamento`

### BUG-026

**Contingência pré-autorização sem ordenador pula a contadora**

- **Severidade:** S3-MÉDIA
- **Área:** pagamentos
- **Comportamento documentado:** Supervisor → PENDENTE_CONTADOR (a contadora sempre revisa).
- **Comportamento observado:** Supervisor aprova e a contingência vai direto para APROVADA.
- **Referência na documentação:** docs/fluxos/pagamentos.md §5
- **Local provável no código:** apps/pagamentos/views/helpers/contingencias.py
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_excecoes.py::TestContingencia::test_supervisor_aprova_e_segue_para_contadora`

### BUG-027

**Suprimento: hub barra o backoffice e grupo canônico não concede suprimento**

- **Severidade:** S3-MÉDIA
- **Área:** suprimentos / governança
- **Comportamento documentado:** Backoffice com pode_gerenciar_concessao_suprimento acessa qualquer suprimento; FUNCIONARIO(A) CONTAS A PAGAR concede suprimentos.
- **Comportamento observado:** suprimento_detail exige pode_adicionar_despesas_suprimento (permissão do suprido) → 403 ao backoffice; o grupo canônico não recebe pode_gerenciar_concessao_suprimento.
- **Referência na documentação:** docs/arquitetura/controle_acesso_contextual.md §3.1; catalogo_permissoes_grupos.md
- **Local provável no código:** apps/suprimentos/views/prestacao_contas/panels.py:45; setup_headstart.py
- **Testes que reproduzem:**
    - `tests/fluxos/test_suprimentos.py::TestExcecoesSuprimento::test_backoffice_com_gestao_de_concessao_acessa_qualquer_suprimento`
    - `tests/fluxos/test_suprimentos.py::TestExcecoesSuprimento::test_operador_canonico_concede_suprimento`
    - `tests/fluxos/test_suprimentos.py::TestFluxoFelizSuprimento::test_hub_do_suprimento_abre`

### BUG-028

**Suprimento: despesa aceita após envio da prestação**

- **Severidade:** S3-MÉDIA
- **Área:** suprimentos
- **Comportamento documentado:** Despesas só com prestação ABERTA.
- **Comportamento observado:** Nova despesa é gravada com prestação ENVIADA.
- **Referência na documentação:** docs/fluxos/suprimento_fundos.md §3
- **Local provável no código:** apps/suprimentos/views/prestacao_contas/actions.py
- **Testes que reproduzem:**
    - `tests/fluxos/test_suprimentos.py::TestExcecoesSuprimento::test_despesa_bloqueada_apos_envio_da_prestacao`

### BUG-029

**Cancelamento de suprimento grava tipo divergente**

- **Severidade:** S3-MÉDIA
- **Área:** suprimentos
- **Comportamento documentado:** CancelamentoProcessual.tipo == TIPO_SUPRIMENTO ('SUPRIMENTO').
- **Comportamento observado:** Gravado como 'suprimento_fundos' — filtros/relatórios por tipo não o encontram.
- **Referência na documentação:** docs/fluxos/cancelamento.md
- **Local provável no código:** apps/suprimentos/services/cancelamentos.py
- **Testes que reproduzem:**
    - `tests/fluxos/test_suprimentos.py::TestCancelamentoSuprimento::test_cancelamento_de_suprimento_aberto`

### BUG-030

**Diária em RASCUNHO sem processo não pode ser cancelada**

- **Severidade:** S3-MÉDIA
- **Área:** verbas_indenizatorias
- **Comportamento documentado:** RASCUNHO → CANCELADA via cancelar_diaria_action.
- **Comportamento observado:** cancelar_verba exige processo vinculado; a diária permanece RASCUNHO.
- **Referência na documentação:** docs/fluxos/diarias.md (diagrama)
- **Local provável no código:** apps/pagamentos/services/cancelamentos.py (cancelar_verba)
- **Testes que reproduzem:**
    - `tests/fluxos/test_diarias.py::TestCancelamentoDiaria::test_rascunho_sem_processo_pode_ser_cancelado`

### BUG-031

**Agrupamento de retenções redireciona ao detalhe, não à edição do processo**

- **Severidade:** S4-BAIXA
- **Área:** retencoes
- **Comportamento documentado:** Redirect para editar_processo (retencoes.md §4).
- **Comportamento observado:** Redireciona para pagamentos:processo_detail.
- **Referência na documentação:** docs/fluxos/retencoes.md §4
- **Local provável no código:** apps/retencoes/views/impostos/actions.py:104
- **Sugestão de correção:** Decidir qual é o correto e alinhar código ou documentação.
- **Testes que reproduzem:**
    - `tests/fluxos/test_retencoes.py::TestFluxoFelizRetencoes::test_agrupar_redireciona_para_edicao_do_processo`

