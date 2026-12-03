"""Registro único de defeitos conhecidos (fonte da verdade do bug register).

Cada entrada é referenciada por testes via ``@pytest.mark.known_bug("BUG-XXX")``.
O relatório Markdown em ``docs/qualidade/bugs_conhecidos.md`` é gerado a partir
deste arquivo com ``pytest --known-bugs-report=docs/qualidade/bugs_conhecidos.md``.

Ao corrigir um defeito:
  1. o teste marcado passa a dar XPASS(strict) e a suíte falha;
  2. remova o marcador ``known_bug`` do(s) teste(s);
  3. remova a entrada daqui e regenere o relatório.
"""

SEVERIDADES = {
    "S1-CRÍTICA": "Quebra o fluxo feliz documentado ou viola controle financeiro/segurança.",
    "S2-ALTA": "Exceção documentada não é tratada (erro 500, estado inconsistente).",
    "S3-MÉDIA": "Divergência funcional com contorno disponível.",
    "S4-BAIXA": "Divergência documentação × código sem impacto funcional direto.",
}

BUGS: dict[str, dict] = {
    # ------------------------------------------------------------------ S1
    "BUG-001": {
        "titulo": "Redirects da esteira de pagamentos apontam para nomes de URL inexistentes (HTTP 500)",
        "severidade": "S1-CRÍTICA", "area": "pagamentos",
        "esperado": "Após cada transição (autorizar, recusar, lançar, conferir, contabilizar, conselho) a action "
                 "redireciona ao painel da etapa com mensagem.",
        "observado": "Actions e templates usam nomes legados sem namespace/renomeados ('painel_autorizacao', "
                  "'painel_contabilizacao', 'painel_conselho', 'painel_conferencia', 'lancamento_bancario', "
                  "'contas_a_pagar', 'painel_comprovantes', 'analise_reuniao', 'processo_detail', "
                  "'documentos_fiscais', 'criar_reuniao_action', 'api_*' ...). O reverse() levanta NoReverseMatch e "
                  "o usuário recebe HTTP 500 — muitas vezes DEPOIS de o status já ter sido gravado.",
        "doc": "docs/fluxos/pagamentos.md §§9-16; docs/arquitetura/manager_worker.md",
        "local": "apps/pagamentos/views/** (actions e helpers de redirect) e apps/pagamentos/templates/**",
        "sugestao": "Trocar todos os nomes pelos registrados em apps/pagamentos/urls.py (namespace 'pagamentos:'). "
                 "tests/integridade/test_integridade_rotas.py lista cada referência quebrada.",
    },
    "BUG-002": {
        "titulo": "Hub/painéis de Diárias e Verbas referenciam nomes de URL inexistentes (HTTP 500)",
        "severidade": "S1-CRÍTICA", "area": "verbas_indenizatorias",
        "esperado": "Hub da diária, importação e recusa de autorização funcionam e redirecionam corretamente.",
        "observado": "'gerar_pcd', 'painel_autorizacao_diarias', 'download_template_diarias_xlsx', "
                  "'painel_contingencias_diarias', 'painel_revisar_solicitacoes', 'verbas_indenizatorias:importar_diarias', "
                  "'...:sincronizar_diarias', '...:prestacao_detail', '...:processo_verbas_*' não existem. O hub "
                  "diaria_detail e a tela de importação dão 500; negar autorização (terceiro ou fora de SOLICITADA) dá 500.",
        "doc": "docs/fluxos/diarias.md; docs/arquitetura/controle_acesso_contextual.md §1.2",
        "local": "apps/verbas_indenizatorias/views/** e templates/verbas/**",
        "sugestao": "Alinhar com apps/verbas_indenizatorias/urls.py.",
    },
    "BUG-003": {
        "titulo": "Prestação de contas de suprimento referencia nomes de URL inexistentes (HTTP 500)",
        "severidade": "S1-CRÍTICA", "area": "suprimentos",
        "esperado": "Painel de revisão de prestações e aprovação/recusa funcionam (suprimento_fundos.md §4).",
        "observado": "'revisar_prestacao_suprimento', 'revisar_prestacoes_suprimento', 'painel_revisar_prestacoes', "
                  "'adicionar_despesa_view', 'gerar_relatorio_prestacao_contas', 'gerar_termo_prestacao_contas' "
                  "não existem: /suprimentos/prestacoes/revisar/ e a aprovação da prestação dão 500.",
        "doc": "docs/fluxos/suprimento_fundos.md §4",
        "local": "apps/suprimentos/views/prestacao_contas/** e templates/suprimentos/**",
    },
    "BUG-004": {
        "titulo": "Renomeação incompleta status_choice → opcao_status em StatusChoicesProcesso (FieldError/500)",
        "severidade": "S1-CRÍTICA", "area": "pagamentos / retencoes / suprimentos",
        "esperado": "Separar para lançamento, agrupar retenções e conceder suprimento criam/movem processos.",
        "observado": "StatusChoicesProcesso é alias de StatusOpcoesProcesso (campo 'opcao_status'), mas chamadas "
                  "get_or_create(status_choice__iexact=...) permanecem: FieldError → HTTP 500. Concessão de "
                  "suprimento, agrupamento de retenções e separação para lançamento bancário estão inoperantes.",
        "doc": "docs/fluxos/pagamentos.md §12; retencoes.md §4; suprimento_fundos.md §2",
        "local": "apps/suprimentos/services/processo_integration.py:15; apps/retencoes/views/impostos/actions.py:68; "
              "apps/pagamentos/views/payment/lancamento/panels.py:23-26",
        "sugestao": "grep -rn 'status_choice' em consultas a StatusChoicesProcesso e trocar por opcao_status.",
    },
    "BUG-005": {
        "titulo": "Recusa de autorização aceita processo em qualquer status (máquina de estados violada)",
        "severidade": "S1-CRÍTICA", "area": "pagamentos",
        "esperado": "Recusa do ordenador só vale para 'A PAGAR - ENVIADO PARA AUTORIZAÇÃO'.",
        "observado": "Processo ARQUIVADO, PAGO - EM CONFERÊNCIA ou A EMPENHAR volta para 'A PAGAR - PENDENTE AUTORIZAÇÃO'.",
        "doc": "docs/fluxos/pagamentos.md §11",
        "local": "apps/pagamentos/views/payment/autorizacao/actions.py:30 (recusar_autorizacao_action)",
        "sugestao": "Validar status de origem antes de transicionar (como as actions em lote fazem).",
    },
    "BUG-006": {
        "titulo": "Aprovação direta de contabilização aceita processo fora de 'PAGO - A CONTABILIZAR'",
        "severidade": "S1-CRÍTICA", "area": "pagamentos",
        "esperado": "Só processos PAGO - A CONTABILIZAR podem ser contabilizados.",
        "observado": "Processos A EMPENHAR / A PAGAR - AUTORIZADO saltam para 'CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL'.",
        "doc": "docs/fluxos/pagamentos.md §15",
        "local": "apps/pagamentos/views/post_payment/contabilizacao/actions.py:46",
    },
    "BUG-007": {
        "titulo": "Aprovação direta do conselho ignora status e reunião ativa",
        "severidade": "S1-CRÍTICA", "area": "pagamentos",
        "esperado": "Conselho aprova apenas processos CONTABILIZADO incluídos em pauta de reunião ativa.",
        "observado": "Processo sem reunião, ou ainda em A PAGAR - PENDENTE AUTORIZAÇÃO, vira 'APROVADO - PENDENTE ARQUIVAMENTO'.",
        "doc": "docs/fluxos/pagamentos.md §16",
        "local": "apps/pagamentos/views/post_payment/conselho/actions.py:13",
    },
    "BUG-008": {
        "titulo": "Registro de empenho impossível: metadado criado antes do arquivo (ValidationError → 500)",
        "severidade": "S1-CRÍTICA", "area": "pagamentos",
        "esperado": "Upload do PDF SISCAC com nº/data de empenho leva o processo a AGUARDANDO LIQUIDAÇÃO; sem "
                 "documento orçamentário a transição é recusada com mensagem.",
        "observado": "registrar_empenho_action salva DocumentoOrcamentario sem arquivo/tipo; o selo de domínio "
                  "levanta ValidationError não tratada → HTTP 500 nos dois cenários. Toda a esteira para na etapa 2.",
        "doc": "docs/fluxos/pagamentos.md §8",
        "local": "apps/pagamentos/views/pre_payment/empenho/actions.py:22",
    },
    "BUG-009": {
        "titulo": "Vínculo de comprovante falha com IntegrityError (tipo_id NULL)",
        "severidade": "S1-CRÍTICA", "area": "pagamentos",
        "esperado": "Vincular comprovante leva LANÇADO → PAGO - EM CONFERÊNCIA; valor divergente é bloqueado pelo turnpike.",
        "observado": "ComprovantePagamento é criado sem 'tipo' (NOT NULL) → IntegrityError → HTTP 500.",
        "doc": "docs/fluxos/pagamentos.md §13",
        "local": "apps/pagamentos/views/payment/comprovantes/** (api_vincular_comprovantes)",
    },
    "BUG-010": {
        "titulo": "Etapas sem rota: ateste de NF e painel de comprovantes",
        "severidade": "S1-CRÍTICA", "area": "pagamentos",
        "esperado": "alternar_ateste_nota_action e painel_comprovantes_view acessíveis pela UI.",
        "observado": "As views existem mas não estão em urls.py; ateste e vínculo de comprovantes inviáveis pela interface.",
        "doc": "docs/fluxos/pagamentos.md §§9, 13",
        "local": "apps/pagamentos/urls.py",
    },
    "BUG-011": {
        "titulo": "Perfis canônicos de backoffice não criam nem editam processos (403)",
        "severidade": "S1-CRÍTICA", "area": "pagamentos / governança",
        "esperado": "FUNCIONARIO(A) CONTAS A PAGAR e SUPERVISOR(A) criam processos e acessam o hub de edição.",
        "observado": "processo_create, add_process_action, processo_edit_detail e spokes exigem permissão que "
                  "setup_headstart não concede aos grupos canônicos → 403.",
        "doc": "docs/fluxos/pagamentos.md §§6-7; docs/governanca/catalogo_permissoes_grupos.md",
        "local": "commons/management/commands/setup_headstart.py; apps/pagamentos/views/pre_payment/cadastro/**",
    },
    "BUG-012": {
        "titulo": "Contingência fica APROVADA mesmo quando a aplicação dos dados falha",
        "severidade": "S1-CRÍTICA", "area": "pagamentos",
        "esperado": "Aprovação final e aplicação dos dados propostos são atômicas.",
        "observado": "processar_aprovacao_contingencia marca APROVADA e libera em_contingencia sem aplicar os dados.",
        "doc": "docs/fluxos/pagamentos.md §5",
        "local": "apps/pagamentos/views/helpers/contingencias.py:228",
    },
    "BUG-013": {
        "titulo": "Diária: solicitar autorização a partir de qualquer status",
        "severidade": "S1-CRÍTICA", "area": "verbas_indenizatorias",
        "esperado": "solicitar_autorizacao_diaria_action só faz RASCUNHO → SOLICITADA.",
        "observado": "Diárias APROVADA, PAGA e CANCELADA voltam para SOLICITADA.",
        "doc": "docs/fluxos/diarias.md (diagrama de estados)",
        "local": "apps/verbas_indenizatorias/views/diarias/actions.py:167",
    },
    "BUG-014": {
        "titulo": "Permissão retencoes.acesso_backoffice não é provisionada — módulo fiscal só para superusuário",
        "severidade": "S1-CRÍTICA", "area": "retencoes / governança",
        "esperado": "Permissão existe no banco (Meta.permissions/migração/bootstrap) e é atribuída ao operador fiscal.",
        "observado": "Nenhum modelo de 'retencoes' declara a permissão e setup_headstart não a cria.",
        "doc": "docs/governanca/catalogo_permissoes_grupos.md (Observação); matriz_permissoes.md",
        "local": "apps/retencoes/models.py; commons/management/commands/setup_headstart.py",
    },
    "BUG-015": {
        "titulo": "Processo de IMPOSTOS nunca satisfaz o turnpike de comprovantes",
        "severidade": "S1-CRÍTICA", "area": "retencoes",
        "esperado": "Após anexar guia+comprovante+relatório (§5), o processo pode ir para PAGO - EM CONFERÊNCIA (§6).",
        "observado": "A anexação cria DocumentoProcesso (ordens 97-99), mas o turnpike exige DocumentoPagamentoImposto; "
                  "criar_documentos_pagamento_impostos não é chamado por nenhum código de produção.",
        "doc": "docs/fluxos/retencoes.md §§5-6",
        "local": "apps/retencoes/services/impostos.py:115,163; apps/retencoes/views/impostos/actions.py",
    },
    "BUG-016": {
        "titulo": "Preparar revisão de agrupamento redireciona para nome inexistente (500)",
        "severidade": "S1-CRÍTICA", "area": "retencoes",
        "esperado": "Redirect para retencoes:revisar_agrupamento_detail?ids=...",
        "observado": "reverse('revisar_agrupamento_retencoes_view') → NoReverseMatch.",
        "doc": "docs/fluxos/retencoes.md §3.1",
        "local": "apps/retencoes/views/impostos/actions.py:34",
    },
    # ------------------------------------------------------------------ S2
    "BUG-017": {
        "titulo": "Gestão de reuniões do conselho quebrada (campo 'data' inexistente)",
        "severidade": "S2-ALTA", "area": "pagamentos",
        "esperado": "Conselheiro lista e cria reuniões (pagamentos.md §16.1).",
        "observado": "Consulta/criação usa 'data' em vez de 'data_reuniao' → FieldError/500 em reunioes_list e na criação.",
        "doc": "docs/fluxos/pagamentos.md §16.1",
        "local": "apps/pagamentos/views/post_payment/reunioes/{panels,actions}.py",
    },
    "BUG-018": {
        "titulo": "Contingência: ordenador, contador e conselheiro canônicos recebem 403 na análise",
        "severidade": "S2-ALTA", "area": "pagamentos / governança",
        "esperado": "Cada aprovador canônico alcança analisar_contingencia_action na sua etapa.",
        "observado": "A action exige permissão que só o backoffice possui; a cadeia trava em PENDENTE_ORDENADOR.",
        "doc": "docs/fluxos/pagamentos.md §5 (tabela de permissões por etapa)",
        "local": "apps/pagamentos/views/support/contingencia/actions.py:103",
    },
    "BUG-019": {
        "titulo": "Abertura de contingência com novo valor líquido: Decimal não serializável (500)",
        "severidade": "S2-ALTA", "area": "pagamentos",
        "esperado": "Proposta com valor monetário é aceita.",
        "observado": "dados_propostos recebe Decimal → TypeError: Object of type Decimal is not JSON serializable.",
        "doc": "docs/fluxos/pagamentos.md §5",
        "local": "apps/pagamentos/views/support/contingencia/actions.py (abertura)",
        "sugestao": "Serializar com DjangoJSONEncoder ou converter para str.",
    },
    "BUG-020": {
        "titulo": "Extrator de devolução duplicado em commons lê campos errados",
        "severidade": "S2-ALTA", "area": "suprimentos / verbas",
        "esperado": "Campos 'comprovante_devolucao' e 'motivo_devolucao' (cancelamento.md §1).",
        "observado": "commons/shared/views.py lê 'comprovante' e 'motivo' — cancelar suprimento/jeton/reembolso/auxílio "
                  "pago com devolução é sempre recusado ('O comprovante da devolução é obrigatório').",
        "doc": "docs/fluxos/cancelamento.md §1",
        "local": "commons/shared/views.py:58",
        "sugestao": "Remover a cópia e usar apps.pagamentos.services.cancelamentos.extrair_dados_devolucao_do_post.",
    },
    "BUG-021": {
        "titulo": "IDs não numéricos em ações de lote causam 500",
        "severidade": "S2-ALTA", "area": "pagamentos",
        "esperado": "Entrada inválida gera mensagem, não erro de servidor.",
        "observado": "int('abc') não tratado em separar_para_lancamento_bancario_action → ValueError/500.",
        "doc": "docs/fluxos/pagamentos.md §12",
        "local": "apps/pagamentos/views/payment/lancamento/actions.py:15",
    },
    "BUG-022": {
        "titulo": "Templates/telas quebradas fora da esteira (500)",
        "severidade": "S2-ALTA", "area": "cadastros / desenvolvedor",
        "esperado": "Todas as páginas GET abrem para o superusuário.",
        "observado": "cadastros:template_csv_credores: NameError 'csv' não importado; desenvolvedor:gerar_dados_fake_list "
                  "e templates do painel dev referenciam 'gerar_dados_fake', 'painel_permissoes_dev', 'painel_teste_pdfs', "
                  "'gerar_pdf_fake' sem namespace.",
        "doc": "docs/arquitetura/manager_worker.md (contrato de páginas)",
        "local": "apps/cadastros/views/**; apps/desenvolvedor/**",
    },
    "BUG-023": {
        "titulo": "Views sem @permission_required",
        "severidade": "S2-ALTA", "area": "verbas_indenizatorias",
        "esperado": "Toda view declara permissão (domain_knowledge.md §4).",
        "observado": "api_add_documento_verba e tabela_valores_unitarios_list ficam acessíveis a qualquer usuário logado.",
        "doc": "docs/arquitetura/domain_knowledge.md §4; docs/governanca/matriz_permissoes.md",
        "local": "apps/verbas_indenizatorias/views/**",
    },
    # ------------------------------------------------------------------ S3
    "BUG-024": {
        "titulo": "Pauta do conselho aceita processos não contabilizados",
        "severidade": "S3-MÉDIA", "area": "pagamentos",
        "esperado": "Somente CONTABILIZADO - PARA APRECIAÇÃO entra em pauta.",
        "observado": "Processo em outro status recebe reuniao_conselho.",
        "doc": "docs/fluxos/pagamentos.md §16.2",
        "local": "apps/pagamentos/views/post_payment/reunioes/actions.py",
    },
    "BUG-025": {
        "titulo": "Cancelamento de processo arquivado ou já cancelado é aceito",
        "severidade": "S3-MÉDIA", "area": "pagamentos",
        "esperado": "ARQUIVADO não pode ser cancelado; cancelar duas vezes não gera segundo CancelamentoProcessual.",
        "observado": "ARQUIVADO vira CANCELADO / ANULADO; repetir a action cria um segundo registro.",
        "doc": "docs/fluxos/pagamentos.md §§3, 18; cancelamento.md",
        "local": "apps/pagamentos/views/support/cancelamento/actions.py:23",
    },
    "BUG-026": {
        "titulo": "Contingência pré-autorização sem ordenador pula a contadora",
        "severidade": "S3-MÉDIA", "area": "pagamentos",
        "esperado": "Supervisor → PENDENTE_CONTADOR (a contadora sempre revisa).",
        "observado": "Supervisor aprova e a contingência vai direto para APROVADA.",
        "doc": "docs/fluxos/pagamentos.md §5",
        "local": "apps/pagamentos/views/helpers/contingencias.py",
    },
    "BUG-027": {
        "titulo": "Suprimento: hub barra o backoffice e grupo canônico não concede suprimento",
        "severidade": "S3-MÉDIA", "area": "suprimentos / governança",
        "esperado": "Backoffice com pode_gerenciar_concessao_suprimento acessa qualquer suprimento; FUNCIONARIO(A) "
                 "CONTAS A PAGAR concede suprimentos.",
        "observado": "suprimento_detail exige pode_adicionar_despesas_suprimento (permissão do suprido) → 403 ao "
                  "backoffice; o grupo canônico não recebe pode_gerenciar_concessao_suprimento.",
        "doc": "docs/arquitetura/controle_acesso_contextual.md §3.1; catalogo_permissoes_grupos.md",
        "local": "apps/suprimentos/views/prestacao_contas/panels.py:45; setup_headstart.py",
    },
    "BUG-028": {
        "titulo": "Suprimento: despesa aceita após envio da prestação",
        "severidade": "S3-MÉDIA", "area": "suprimentos",
        "esperado": "Despesas só com prestação ABERTA.",
        "observado": "Nova despesa é gravada com prestação ENVIADA.",
        "doc": "docs/fluxos/suprimento_fundos.md §3",
        "local": "apps/suprimentos/views/prestacao_contas/actions.py",
    },
    "BUG-029": {
        "titulo": "Cancelamento de suprimento grava tipo divergente",
        "severidade": "S3-MÉDIA", "area": "suprimentos",
        "esperado": "CancelamentoProcessual.tipo == TIPO_SUPRIMENTO ('SUPRIMENTO').",
        "observado": "Gravado como 'suprimento_fundos' — filtros/relatórios por tipo não o encontram.",
        "doc": "docs/fluxos/cancelamento.md",
        "local": "apps/suprimentos/services/cancelamentos.py",
    },
    "BUG-030": {
        "titulo": "Diária em RASCUNHO sem processo não pode ser cancelada",
        "severidade": "S3-MÉDIA", "area": "verbas_indenizatorias",
        "esperado": "RASCUNHO → CANCELADA via cancelar_diaria_action.",
        "observado": "cancelar_verba exige processo vinculado; a diária permanece RASCUNHO.",
        "doc": "docs/fluxos/diarias.md (diagrama)",
        "local": "apps/pagamentos/services/cancelamentos.py (cancelar_verba)",
    },
    # ------------------------------------------------------------------ S4
    "BUG-031": {
        "titulo": "Agrupamento de retenções redireciona ao detalhe, não à edição do processo",
        "severidade": "S4-BAIXA", "area": "retencoes",
        "esperado": "Redirect para editar_processo (retencoes.md §4).",
        "observado": "Redireciona para pagamentos:processo_detail. (Hoje mascarado por BUG-004.)",
        "doc": "docs/fluxos/retencoes.md §4",
        "local": "apps/retencoes/views/impostos/actions.py:104",
        "sugestao": "Decidir qual é o correto e alinhar código ou documentação.",
    },
}
