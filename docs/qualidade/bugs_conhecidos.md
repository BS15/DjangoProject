# Registro de Defeitos Conhecidos

!!! info "Arquivo gerado"
    Gerado por `pytest --known-bugs-report=docs/qualidade/bugs_conhecidos.md`.
    A fonte da verdade é `tests/known_bugs.py`; não edite este arquivo à mão.

Última geração: 2026-12-03 · Total de defeitos: 31

## Resumo por severidade

| Severidade | Significado | Qtd. |
|---|---|---|
| S1-CRÍTICA | Quebra o fluxo feliz documentado ou viola controle financeiro/segurança. | 14 |
| S2-ALTA | Exceção documentada não é tratada (erro 500, estado inconsistente). | 6 |
| S3-MÉDIA | Divergência funcional com contorno disponível. | 10 |
| S4-BAIXA | Divergência documentação × código sem impacto funcional direto. | 1 |

## Índice

| ID | Sev. | Área | Título | Status na última execução |
|---|---|---|---|---|
| [BUG-001](#bug-001) | S1-CRÍTICA | pagamentos | Redirects da esteira de pagamentos apontam para nomes de URL inexistentes (HTTP 500) | 🔴 reproduz |
| [BUG-002](#bug-002) | S1-CRÍTICA | verbas_indenizatorias | Hub/painéis de Diárias e Verbas referenciam nomes de URL inexistentes (HTTP 500) | 🔴 reproduz |
| [BUG-003](#bug-003) | S1-CRÍTICA | suprimentos | Prestação de contas de suprimento referencia nomes de URL inexistentes (HTTP 500) | 🔴 reproduz |
| [BUG-004](#bug-004) | S1-CRÍTICA | pagamentos / retencoes / suprimentos | Renomeação incompleta status_choice → opcao_status em StatusChoicesProcesso (FieldError/500) | 🔴 reproduz |
| [BUG-005](#bug-005) | S1-CRÍTICA | pagamentos | Recusa de autorização aceita processo em qualquer status (máquina de estados violada) | 🔴 reproduz |
| [BUG-006](#bug-006) | S1-CRÍTICA | pagamentos | Aprovação direta de contabilização aceita processo fora de 'PAGO - A CONTABILIZAR' | 🔴 reproduz |
| [BUG-007](#bug-007) | S1-CRÍTICA | pagamentos | Aprovação direta do conselho ignora status e reunião ativa | 🔴 reproduz |
| [BUG-008](#bug-008) | S1-CRÍTICA | pagamentos | Registro de empenho impossível: metadado criado antes do arquivo (ValidationError → 500) | 🔴 reproduz |
| [BUG-010](#bug-010) | S1-CRÍTICA | pagamentos | Etapas sem rota: ateste de NF e painel de comprovantes | 🔴 reproduz |
| [BUG-011](#bug-011) | S1-CRÍTICA | pagamentos / governança | Perfis canônicos de backoffice não criam nem editam processos (403) | 🔴 reproduz |
| [BUG-012](#bug-012) | S1-CRÍTICA | pagamentos | Contingência fica APROVADA mesmo quando a aplicação dos dados falha | 🔴 reproduz |
| [BUG-013](#bug-013) | S1-CRÍTICA | verbas_indenizatorias | Diária: solicitar autorização a partir de qualquer status | 🔴 reproduz |
| [BUG-014](#bug-014) | S1-CRÍTICA | retencoes / governança | Permissão retencoes.acesso_backoffice não é provisionada — módulo fiscal só para superusuário | 🔴 reproduz |
| [BUG-015](#bug-015) | S1-CRÍTICA | retencoes | Processo de IMPOSTOS nunca satisfaz o turnpike de comprovantes | 🔴 reproduz |
| [BUG-018](#bug-018) | S2-ALTA | pagamentos / governança | Contingência: ordenador, contador e conselheiro canônicos recebem 403 na análise | 🔴 reproduz |
| [BUG-019](#bug-019) | S2-ALTA | pagamentos | Abertura de contingência com novo valor líquido: Decimal não serializável (500) | 🔴 reproduz |
| [BUG-022](#bug-022) | S2-ALTA | cadastros / desenvolvedor | Templates/telas quebradas fora da esteira (500) | 🔴 reproduz |
| [BUG-023](#bug-023) | S2-ALTA | verbas_indenizatorias | Views sem @permission_required | 🔴 reproduz |
| [BUG-033](#bug-033) | S2-ALTA | pagamentos | Painel de comprovantes descarta edições do operador e envia comprovantes filtrados zerados | não executado |
| [BUG-035](#bug-035) | S2-ALTA | pagamentos | Vinculação de comprovantes sem bloqueio: duas submissões simultâneas duplicam a baixa | não executado |
| [BUG-024](#bug-024) | S3-MÉDIA | pagamentos | Pauta do conselho aceita processos não contabilizados | 🔴 reproduz |
| [BUG-025](#bug-025) | S3-MÉDIA | pagamentos | Cancelamento de processo arquivado ou já cancelado é aceito | 🔴 reproduz |
| [BUG-026](#bug-026) | S3-MÉDIA | pagamentos | Contingência pré-autorização sem ordenador pula a contadora | 🔴 reproduz |
| [BUG-027](#bug-027) | S3-MÉDIA | suprimentos / governança | Suprimento: hub barra o backoffice e grupo canônico não concede suprimento | 🔴 reproduz |
| [BUG-028](#bug-028) | S3-MÉDIA | suprimentos | Suprimento: despesa aceita após envio da prestação | 🔴 reproduz |
| [BUG-030](#bug-030) | S3-MÉDIA | verbas_indenizatorias | Diária em RASCUNHO sem processo não pode ser cancelada | 🔴 reproduz |
| [BUG-036](#bug-036) | S3-MÉDIA | pagamentos / infraestrutura | Pré-visualização dos comprovantes fatiados responde 404 em produção (/media/ internal) | 🔴 reproduz |
| [BUG-038](#bug-038) | S3-MÉDIA | pagamentos | Sugestão de credor falha em formatos comuns de agência, conta e CPF/CNPJ | 🔴 reproduz |
| [BUG-040](#bug-040) | S3-MÉDIA | pagamentos / infraestrutura | Comprovantes fatiados e não vinculados acumulam em temp/ sem limpeza | não executado |
| [BUG-041](#bug-041) | S3-MÉDIA | pagamentos / segurança | Fatiamento de comprovantes não limita tamanho nem número de páginas do PDF | não executado |
| [BUG-031](#bug-031) | S4-BAIXA | retencoes | Agrupamento de retenções redireciona ao detalhe, não à edição do processo | 🔴 reproduz |

## Detalhamento

### BUG-001

**Redirects da esteira de pagamentos apontam para nomes de URL inexistentes (HTTP 500)**

- **Severidade:** S1-CRÍTICA
- **Área:** pagamentos
- **Comportamento documentado:** Após cada transição (autorizar, recusar, lançar, conferir, contabilizar, conselho) a action redireciona ao painel da etapa com mensagem.
- **Comportamento observado:** Actions e templates usam nomes legados sem namespace/renomeados ('painel_autorizacao', 'painel_contabilizacao', 'painel_conselho', 'painel_conferencia', 'lancamento_bancario', 'contas_a_pagar', 'painel_comprovantes', 'analise_reuniao', 'processo_detail', 'documentos_fiscais', 'api_*' ...). O reverse() levanta NoReverseMatch e o usuário recebe HTTP 500 — muitas vezes DEPOIS de o status já ter sido gravado.
- **Referência na documentação:** docs/fluxos/pagamentos.md §§9-16; docs/arquitetura/manager_worker.md
- **Local provável no código:** apps/pagamentos/views/** (actions e helpers de redirect) e apps/pagamentos/templates/**
- **Sugestão de correção:** Trocar todos os nomes pelos registrados em apps/pagamentos/urls.py (namespace 'pagamentos:'). tests/integridade/test_integridade_rotas.py lista cada referência quebrada.
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_excecoes.py::TestMaquinaDeEstados::test_selecao_vazia_em_lote_emite_aviso`
    - `tests/fluxos/test_pagamentos_excecoes.py::TestRecusas::test_desfazer_lancamento_volta_para_autorizado`
    - `tests/fluxos/test_pagamentos_excecoes.py::TestRecusas::test_recusa_de_autorizacao_volta_para_pendente_com_pendencia`
    - `tests/fluxos/test_pagamentos_excecoes.py::TestRecusas::test_recusa_de_contabilizacao_na_fila_volta_para_conferencia`
    - `tests/fluxos/test_pagamentos_excecoes.py::TestRecusas::test_recusa_de_contabilizacao_rota_direta`
    - `tests/fluxos/test_pagamentos_excecoes.py::TestRecusas::test_recusa_do_conselho_volta_para_contabilizar`
    - `tests/fluxos/test_pagamentos_excecoes.py::TestRecusas::test_recusa_sem_dados_de_pendencia_nao_altera_status`
    - `tests/fluxos/test_pagamentos_excecoes.py::TestTurnpikes::test_liquidacao_bloqueada_via_http_informa_sem_erro`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_avancar_para_pagamento_com_notas_atestadas`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_conferencia_aprova_para_pago_a_contabilizar`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_contabilizacao_aprova_via_fila`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_contabilizacao_aprova_via_rota_direta`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_envio_em_lote_para_autorizacao`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_fila_contas_a_pagar_abre`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_marcar_como_lancado`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_montar_pauta_e_aprovar_no_conselho`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_ordenador_autoriza_em_lote`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[analise_reuniao]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[api_fatiar_comprovantes]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[api_salvar_nota_fiscal]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[api_toggle_documento_fiscal]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[api_vincular_comprovantes]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[conferencia_processo]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[conselho_processo]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[contabilizacao_processo]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[contas_a_pagar]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[gerar_parecer_conselho]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[lancamento_bancario]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[pagamentos:processo_detail]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[painel_autorizacao]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[painel_comprovantes]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[painel_conferencia]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[painel_conselho]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[painel_contabilizacao]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[painel_pendencias_action]`
    - `tests/integridade/test_smoke_paginas.py::test_pagina_abre_sem_erro[pagamentos:contas_a_pagar_list]`
    - `tests/integridade/test_smoke_paginas.py::test_tela_de_processo_abre_sem_erro[processo_fiscais_detail[A EMPENHAR]]`
    - `tests/integridade/test_smoke_paginas.py::test_tela_de_processo_abre_sem_erro[processo_fiscais_detail[A PAGAR - PENDENTE AUTORIZA\xc7\xc3O]]`
    - `tests/integridade/test_smoke_paginas.py::test_tela_de_processo_abre_sem_erro[processo_fiscais_detail[ARQUIVADO]]`
    - `tests/integridade/test_smoke_paginas.py::test_tela_de_processo_abre_sem_erro[processo_fiscais_detail[PAGO - EM CONFER\xcaNCIA]]`

### BUG-002

**Hub/painéis de Diárias e Verbas referenciam nomes de URL inexistentes (HTTP 500)**

- **Severidade:** S1-CRÍTICA
- **Área:** verbas_indenizatorias
- **Comportamento documentado:** Hub da diária, importação e recusa de autorização funcionam e redirecionam corretamente.
- **Comportamento observado:** 'gerar_pcd', 'painel_autorizacao_diarias', 'download_template_diarias_xlsx', 'painel_contingencias_diarias', 'painel_revisar_solicitacoes', 'verbas_indenizatorias:importar_diarias', '...:sincronizar_diarias', '...:prestacao_detail', '...:processo_verbas_*' não existem. O hub diaria_detail e a tela de importação dão 500; negar autorização (terceiro ou fora de SOLICITADA) dá 500.
- **Referência na documentação:** docs/fluxos/diarias.md; docs/arquitetura/controle_acesso_contextual.md §1.2
- **Local provável no código:** apps/verbas_indenizatorias/views/** e templates/verbas/**
- **Sugestão de correção:** Alinhar com apps/verbas_indenizatorias/urls.py.
- **Testes que reproduzem:**
    - `tests/fluxos/test_diarias.py::TestExcecoesDiaria::test_autorizacao_exige_status_solicitada`
    - `tests/fluxos/test_diarias.py::TestExcecoesDiaria::test_somente_o_proponente_autoriza`
    - `tests/fluxos/test_diarias.py::TestFluxoFelizDiaria::test_hub_e_spokes_da_diaria_abrem`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[download_template_diarias_xlsx]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[gerar_pcd]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[painel_autorizacao_diarias]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[painel_contingencias_diarias]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[painel_revisar_solicitacoes]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[verbas_indenizatorias:importar_diarias]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[verbas_indenizatorias:prestacao_detail]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[verbas_indenizatorias:processo_verbas_detail]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[verbas_indenizatorias:processo_verbas_edit_capa]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[verbas_indenizatorias:processo_verbas_edit_documentos]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[verbas_indenizatorias:processo_verbas_edit_pendencias]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[verbas_indenizatorias:sincronizar_diarias]`
    - `tests/integridade/test_smoke_paginas.py::test_pagina_abre_sem_erro[verbas_indenizatorias:importar_diarias_detail]`

### BUG-003

**Prestação de contas de suprimento referencia nomes de URL inexistentes (HTTP 500)**

- **Severidade:** S1-CRÍTICA
- **Área:** suprimentos
- **Comportamento documentado:** Painel de revisão de prestações e aprovação/recusa funcionam (suprimento_fundos.md §4).
- **Comportamento observado:** 'revisar_prestacao_suprimento', 'revisar_prestacoes_suprimento', 'painel_revisar_prestacoes', 'adicionar_despesa_view', 'gerar_relatorio_prestacao_contas', 'gerar_termo_prestacao_contas' não existem: /suprimentos/prestacoes/revisar/ e a aprovação da prestação dão 500.
- **Referência na documentação:** docs/fluxos/suprimento_fundos.md §4
- **Local provável no código:** apps/suprimentos/views/prestacao_contas/** e templates/suprimentos/**
- **Testes que reproduzem:**
    - `tests/fluxos/test_suprimentos.py::TestExcecoesSuprimento::test_aprovacao_de_prestacao_nao_enviada_e_recusada`
    - `tests/fluxos/test_suprimentos.py::TestFluxoFelizSuprimento::test_aprovacao_encerra_suprimento_e_leva_processo_para_conferencia`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[adicionar_despesa_view]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[gerar_relatorio_prestacao_contas]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[gerar_termo_prestacao_contas]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[painel_revisar_prestacoes]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[revisar_prestacao_suprimento]`
    - `tests/integridade/test_integridade_rotas.py::test_nome_de_url_referenciado_existe[revisar_prestacoes_suprimento]`

### BUG-004

**Renomeação incompleta status_choice → opcao_status em StatusChoicesProcesso (FieldError/500)**

- **Severidade:** S1-CRÍTICA
- **Área:** pagamentos / retencoes / suprimentos
- **Comportamento documentado:** Separar para lançamento, agrupar retenções e conceder suprimento criam/movem processos.
- **Comportamento observado:** StatusChoicesProcesso é alias de StatusOpcoesProcesso (campo 'opcao_status'), mas chamadas get_or_create(status_choice__iexact=...) permanecem: FieldError → HTTP 500. Concessão de suprimento, agrupamento de retenções e separação para lançamento bancário estão inoperantes.
- **Referência na documentação:** docs/fluxos/pagamentos.md §12; retencoes.md §4; suprimento_fundos.md §2
- **Local provável no código:** apps/suprimentos/services/processo_integration.py:15; apps/retencoes/views/impostos/actions.py:68; apps/pagamentos/views/payment/lancamento/panels.py:23-26
- **Sugestão de correção:** grep -rn 'status_choice' em consultas a StatusChoicesProcesso e trocar por opcao_status.
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_separar_para_lancamento_e_abrir_painel`
    - `tests/fluxos/test_retencoes.py::TestFluxoFelizRetencoes::test_agrupar_cria_processo_impostos`
    - `tests/fluxos/test_suprimentos.py::TestFluxoFelizSuprimento::test_concessao_cria_processo_a_empenhar`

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

### BUG-010

**Etapas sem rota: ateste de NF e painel de comprovantes**

- **Severidade:** S1-CRÍTICA
- **Área:** pagamentos
- **Comportamento documentado:** alternar_ateste_nota_action e painel_comprovantes_view acessíveis pela UI.
- **Comportamento observado:** As views existem mas não estão em urls.py; ateste e vínculo de comprovantes inviáveis pela interface.
- **Referência na documentação:** docs/fluxos/pagamentos.md §§9, 13; docs/desenvolvedor/processamento_comprovantes_pagamento.md §1
- **Local provável no código:** apps/pagamentos/urls.py
- **Testes que reproduzem:**
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_ateste_de_nota_fiscal_pelo_painel`
    - `tests/fluxos/test_pagamentos_fluxo_feliz.py::TestEtapasHTTP::test_painel_de_comprovantes_esta_roteado`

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

### BUG-033

**Painel de comprovantes descarta edições do operador e envia comprovantes filtrados zerados**

- **Severidade:** S2-ALTA
- **Área:** pagamentos
- **Comportamento documentado:** Credor, valor e data revisados pelo operador são os enviados na vinculação (§7.2).
- **Comportamento observado:** Os campos editáveis não gravam em comprovantesEmMemoria: filtrar ou ordenar redesenha a tabela com os valores extraídos e perde as edições. Soma e payload leem o DOM, então um comprovante selecionado mas oculto por filtro conta como R$ 0,00 e vai com credor e data vazios (data errada altera a competência das retenções).
- **Referência na documentação:** docs/desenvolvedor/processamento_comprovantes_pagamento.md §7
- **Local provável no código:** apps/retencoes/templates/fiscal/painel_comprovantes.html (renderizarTabela, calcularSomaSelecionados, solicitarVinculo)
- **Sugestão de correção:** Gravar cada edição em comprovantesEmMemoria (listener input/change) e calcular soma e payload a partir do estado em memória.

### BUG-035

**Vinculação de comprovantes sem bloqueio: duas submissões simultâneas duplicam a baixa**

- **Severidade:** S2-ALTA
- **Área:** pagamentos
- **Comportamento documentado:** Um processo recebe uma única baixa; a segunda tentativa é recusada por status.
- **Comportamento observado:** O status é checado fora do transaction.atomic e sem select_for_update. Duas requisições concorrentes passam na checagem e gravam comprovantes em dobro; a segunda transição parte de PAGO - EM CONFERÊNCIA, para a qual o turnpike não tem regra.
- **Referência na documentação:** docs/desenvolvedor/processamento_comprovantes_pagamento.md §8.1
- **Local provável no código:** apps/pagamentos/views/payment/comprovantes/actions.py:35-52
- **Sugestão de correção:** Mover a checagem para dentro do atomic com Processo.objects.select_for_update().get(pk=...).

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

### BUG-036

**Pré-visualização dos comprovantes fatiados responde 404 em produção (/media/ internal)**

- **Severidade:** S3-MÉDIA
- **Área:** pagamentos / infraestrutura
- **Comportamento documentado:** O operador visualiza cada página fatiada antes de vincular (§3).
- **Comportamento observado:** split_pdf_to_temp_pages devolve default_storage.url (/media/temp/...), mas nginx/nginx.conf declara location /media/ como internal: iframe e botão 'Abrir PDF' recebem 404. Contorno: abrir o PDF original.
- **Referência na documentação:** docs/desenvolvedor/processamento_comprovantes_pagamento.md §§3, 4.1, 9
- **Local provável no código:** commons/shared/pdf_tools.py:166; nginx/nginx.conf:17-18
- **Sugestão de correção:** Servir os temporários por view autenticada (permissão operador_contas_a_pagar) com X-Accel-Redirect.
- **Testes que reproduzem:**
    - `tests/fluxos/test_comprovantes_pagamento.py::TestArquivosTemporarios::test_url_do_temporario_nao_depende_de_media_interno`

### BUG-038

**Sugestão de credor falha em formatos comuns de agência, conta e CPF/CNPJ**

- **Severidade:** S3-MÉDIA
- **Área:** pagamentos
- **Comportamento documentado:** O credor é sugerido quando CPF/CNPJ ou agência/conta do comprovante existem no cadastro (§6).
- **Comportamento observado:** A regex de agência não aceita dígito 'X' (comum no BB) e só casa 'AGENCIA:'/'CONTA:' em maiúsculas e sem acento; CPF/CNPJ é consultado com máscara e a agência sem normalização, mas o cadastro aceita qualquer formato. Contorno: digitar o credor.
- **Referência na documentação:** docs/desenvolvedor/processamento_comprovantes_pagamento.md §§5.1, 6
- **Local provável no código:** apps/pagamentos/views/payment/comprovantes/helpers.py:34,73,89; commons/shared/text_tools.py:30
- **Sugestão de correção:** Regex case-insensitive e tolerante a acento, agência [\dXx-]+; comparar CPF/CNPJ, agência e conta só por dígitos (e X).
- **Testes que reproduzem:**
    - `tests/fluxos/test_comprovantes_pagamento.py::TestSugestaoDeCredor::test_agencia_cadastrada_em_formato_diferente`
    - `tests/fluxos/test_comprovantes_pagamento.py::TestSugestaoDeCredor::test_agencia_com_digito_verificador_x`
    - `tests/fluxos/test_comprovantes_pagamento.py::TestSugestaoDeCredor::test_cpf_cnpj_cadastrado_sem_mascara`
    - `tests/fluxos/test_comprovantes_pagamento.py::TestSugestaoDeCredor::test_rotulos_com_acento_ou_caixa_mista`

### BUG-040

**Comprovantes fatiados e não vinculados acumulam em temp/ sem limpeza**

- **Severidade:** S3-MÉDIA
- **Área:** pagamentos / infraestrutura
- **Comportamento documentado:** Arquivos temporários têm ciclo de vida limitado.
- **Comportamento observado:** Só os temporários usados numa vinculação bem-sucedida são apagados; os demais (com dados bancários e CPF/CNPJ de terceiros) permanecem indefinidamente em temp/.
- **Referência na documentação:** docs/desenvolvedor/processamento_comprovantes_pagamento.md §9
- **Local provável no código:** commons/shared/pdf_tools.py (split_pdf_to_temp_pages); apps/pagamentos/views/payment/comprovantes/
- **Sugestão de correção:** Comando de gestão/cron que remova temp/temp_comprovante_* com mais de N horas.

### BUG-041

**Fatiamento de comprovantes não limita tamanho nem número de páginas do PDF**

- **Severidade:** S3-MÉDIA
- **Área:** pagamentos / segurança
- **Comportamento documentado:** Uploads de comprovantes têm limites de tamanho e de páginas.
- **Comportamento observado:** api_fatiar_comprovantes processa qualquer arquivo recebido, gravando uma cópia por página e rodando pdfplumber em cada uma dentro da requisição.
- **Referência na documentação:** docs/desenvolvedor/processamento_comprovantes_pagamento.md §4
- **Local provável no código:** apps/pagamentos/views/payment/comprovantes/apis.py:52-67
- **Sugestão de correção:** Validar tamanho e assinatura (validar_arquivo_seguro) e recusar PDFs acima de um limite de páginas.

### BUG-031

**Agrupamento de retenções redireciona ao detalhe, não à edição do processo**

- **Severidade:** S4-BAIXA
- **Área:** retencoes
- **Comportamento documentado:** Redirect para editar_processo (retencoes.md §4).
- **Comportamento observado:** Redireciona para pagamentos:processo_detail. (Hoje mascarado por BUG-004.)
- **Referência na documentação:** docs/fluxos/retencoes.md §4
- **Local provável no código:** apps/retencoes/views/impostos/actions.py:104
- **Sugestão de correção:** Decidir qual é o correto e alinhar código ou documentação.
- **Testes que reproduzem:**
    - `tests/fluxos/test_retencoes.py::TestFluxoFelizRetencoes::test_agrupar_redireciona_para_edicao_do_processo`

