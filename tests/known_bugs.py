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
                  "'contas_a_pagar', 'painel_comprovantes', 'analise_reuniao', "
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
        "doc": "docs/fluxos/pagamentos.md §13; docs/desenvolvedor/processamento_comprovantes_pagamento.md §8",
        "local": "apps/pagamentos/views/payment/comprovantes/** (api_vincular_comprovantes)",
    },
    "BUG-010": {
        "titulo": "Etapas sem rota: ateste de NF e painel de comprovantes",
        "severidade": "S1-CRÍTICA", "area": "pagamentos",
        "esperado": "alternar_ateste_nota_action e painel_comprovantes_view acessíveis pela UI.",
        "observado": "As views existem mas não estão em urls.py; ateste e vínculo de comprovantes inviáveis pela interface.",
        "doc": "docs/fluxos/pagamentos.md §§9, 13; docs/desenvolvedor/processamento_comprovantes_pagamento.md §1",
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
    # ------------------------------------------------------------------ S2
    "BUG-032": {
        "titulo": "Vínculo de comprovantes aceita temp_path arbitrário (leitura de qualquer arquivo do storage)",
        "severidade": "S1-CRÍTICA", "area": "pagamentos / segurança",
        "esperado": "A vinculação só aceita os PDFs gerados pelo fatiamento (temp/temp_comprovante_*.pdf).",
        "observado": "temp_path vem do JSON do navegador e é lido de default_storage sem validação: um operador pode "
                  "anexar ao processo (e depois baixar) qualquer arquivo do storage, inclusive documentos de outros "
                  "processos. Hoje mascarado por BUG-009/BUG-010.",
        "doc": "docs/desenvolvedor/processamento_comprovantes_pagamento.md §§8.1-8.2",
        "local": "apps/pagamentos/views/payment/comprovantes/actions.py:54-65",
        "sugestao": "Aceitar apenas caminhos que casem com ^temp/temp_comprovante_[0-9a-f]{8}_pag\\d+\\.pdf$ (sem '..'); "
                 "idealmente devolver ao front um identificador opaco em vez do caminho.",
    },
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
    "BUG-033": {
        "titulo": "Painel de comprovantes descarta edições do operador e envia comprovantes filtrados zerados",
        "severidade": "S2-ALTA", "area": "pagamentos",
        "esperado": "Credor, valor e data revisados pelo operador são os enviados na vinculação (§7.2).",
        "observado": "Os campos editáveis não gravam em comprovantesEmMemoria: filtrar ou ordenar redesenha a tabela "
                  "com os valores extraídos e perde as edições. Soma e payload leem o DOM, então um comprovante "
                  "selecionado mas oculto por filtro conta como R$ 0,00 e vai com credor e data vazios "
                  "(data errada altera a competência das retenções).",
        "doc": "docs/desenvolvedor/processamento_comprovantes_pagamento.md §7",
        "local": "apps/retencoes/templates/fiscal/painel_comprovantes.html (renderizarTabela, calcularSomaSelecionados, solicitarVinculo)",
        "sugestao": "Gravar cada edição em comprovantesEmMemoria (listener input/change) e calcular soma e payload a partir do estado em memória.",
    },
    "BUG-034": {
        "titulo": "Falha do turnpike na vinculação de comprovantes vira HTTP 500 ('Erro de conexão')",
        "severidade": "S2-ALTA", "area": "pagamentos",
        "esperado": "Soma divergente ou documentação de impostos incompleta é recusada com mensagem ao operador.",
        "observado": "A action captura só OSError/TypeError/ValueError; o ValidationError de avancar_status sobe como 500. "
                  "404 (processo inexistente) e 403 também não são JSON: no navegador, r.json() falha e aparece "
                  "'Erro de conexão'.",
        "doc": "docs/desenvolvedor/processamento_comprovantes_pagamento.md §8.3",
        "local": "apps/pagamentos/views/payment/comprovantes/actions.py:101-105; painel_comprovantes.html (fetch de vínculo)",
        "sugestao": "Capturar ValidationError e devolver {'sucesso': False, 'erro': '; '.join(exc.messages)}; no front, checar r.ok antes de r.json().",
    },
    "BUG-035": {
        "titulo": "Vinculação de comprovantes sem bloqueio: duas submissões simultâneas duplicam a baixa",
        "severidade": "S2-ALTA", "area": "pagamentos",
        "esperado": "Um processo recebe uma única baixa; a segunda tentativa é recusada por status.",
        "observado": "O status é checado fora do transaction.atomic e sem select_for_update. Duas requisições "
                  "concorrentes passam na checagem e gravam comprovantes em dobro; a segunda transição parte de "
                  "PAGO - EM CONFERÊNCIA, para a qual o turnpike não tem regra.",
        "doc": "docs/desenvolvedor/processamento_comprovantes_pagamento.md §8.1",
        "local": "apps/pagamentos/views/payment/comprovantes/actions.py:35-52",
        "sugestao": "Mover a checagem para dentro do atomic com Processo.objects.select_for_update().get(pk=...).",
    },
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
    "BUG-036": {
        "titulo": "Pré-visualização dos comprovantes fatiados responde 404 em produção (/media/ internal)",
        "severidade": "S3-MÉDIA", "area": "pagamentos / infraestrutura",
        "esperado": "O operador visualiza cada página fatiada antes de vincular (§3).",
        "observado": "split_pdf_to_temp_pages devolve default_storage.url (/media/temp/...), mas nginx/nginx.conf declara "
                  "location /media/ como internal: iframe e botão 'Abrir PDF' recebem 404. Contorno: abrir o PDF original.",
        "doc": "docs/desenvolvedor/processamento_comprovantes_pagamento.md §§3, 4.1, 9",
        "local": "commons/shared/pdf_tools.py:166; nginx/nginx.conf:17-18",
        "sugestao": "Servir os temporários por view autenticada (permissão operador_contas_a_pagar) com X-Accel-Redirect.",
    },
    "BUG-037": {
        "titulo": "Comprovante selecionado cujo arquivo temporário sumiu é ignorado em silêncio",
        "severidade": "S3-MÉDIA", "area": "pagamentos",
        "esperado": "A vinculação recusa (ou avisa) quando um comprovante enviado não pode ser gravado.",
        "observado": "Itens sem temp_path ou com arquivo inexistente são pulados sem aviso. Fora de suprimento o turnpike "
                  "barra pela soma; em suprimento (sem checagem de soma) o processo avança com menos comprovantes "
                  "do que o operador confirmou.",
        "doc": "docs/desenvolvedor/processamento_comprovantes_pagamento.md §8.2",
        "local": "apps/pagamentos/views/payment/comprovantes/actions.py:55-63",
        "sugestao": "Validar a existência de todos os arquivos antes do atomic e recusar listando os ausentes.",
    },
    "BUG-038": {
        "titulo": "Sugestão de credor falha em formatos comuns de agência, conta e CPF/CNPJ",
        "severidade": "S3-MÉDIA", "area": "pagamentos",
        "esperado": "O credor é sugerido quando CPF/CNPJ ou agência/conta do comprovante existem no cadastro (§6).",
        "observado": "A regex de agência não aceita dígito 'X' (comum no BB) e só casa 'AGENCIA:'/'CONTA:' em maiúsculas "
                  "e sem acento; CPF/CNPJ é consultado com máscara e a agência sem normalização, mas o cadastro aceita "
                  "qualquer formato. Contorno: digitar o credor.",
        "doc": "docs/desenvolvedor/processamento_comprovantes_pagamento.md §§5.1, 6",
        "local": "apps/pagamentos/views/payment/comprovantes/helpers.py:34,73,89; commons/shared/text_tools.py:30",
        "sugestao": "Regex case-insensitive e tolerante a acento, agência [\\dXx-]+; comparar CPF/CNPJ, agência e conta só por dígitos (e X).",
    },
    "BUG-039": {
        "titulo": "Número de autenticação do comprovante é extraído mas nunca gravado",
        "severidade": "S3-MÉDIA", "area": "pagamentos",
        "esperado": "numero_comprovante extraído no modo auto é persistido em ComprovantePagamento.",
        "observado": "O payload de solicitarVinculo não inclui numero_comprovante; o campo fica NULL.",
        "doc": "docs/desenvolvedor/processamento_comprovantes_pagamento.md §7",
        "local": "apps/retencoes/templates/fiscal/painel_comprovantes.html (solicitarVinculo)",
        "sugestao": "Incluir numero_comprovante no payload (e torná-lo editável no modo manual).",
    },
    "BUG-040": {
        "titulo": "Comprovantes fatiados e não vinculados acumulam em temp/ sem limpeza",
        "severidade": "S3-MÉDIA", "area": "pagamentos / infraestrutura",
        "esperado": "Arquivos temporários têm ciclo de vida limitado.",
        "observado": "Só os temporários usados numa vinculação bem-sucedida são apagados; os demais (com dados "
                  "bancários e CPF/CNPJ de terceiros) permanecem indefinidamente em temp/.",
        "doc": "docs/desenvolvedor/processamento_comprovantes_pagamento.md §9",
        "local": "commons/shared/pdf_tools.py (split_pdf_to_temp_pages); apps/pagamentos/views/payment/comprovantes/",
        "sugestao": "Comando de gestão/cron que remova temp/temp_comprovante_* com mais de N horas.",
    },
    "BUG-041": {
        "titulo": "Fatiamento de comprovantes não limita tamanho nem número de páginas do PDF",
        "severidade": "S3-MÉDIA", "area": "pagamentos / segurança",
        "esperado": "Uploads de comprovantes têm limites de tamanho e de páginas.",
        "observado": "api_fatiar_comprovantes processa qualquer arquivo recebido, gravando uma cópia por página e "
                  "rodando pdfplumber em cada uma dentro da requisição.",
        "doc": "docs/desenvolvedor/processamento_comprovantes_pagamento.md §4",
        "local": "apps/pagamentos/views/payment/comprovantes/apis.py:52-67",
        "sugestao": "Validar tamanho e assinatura (validar_arquivo_seguro) e recusar PDFs acima de um limite de páginas.",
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
    "BUG-042": {
        "titulo": "Painel de comprovantes usa tolerâncias diferentes para destacar e para bloquear",
        "severidade": "S4-BAIXA", "area": "pagamentos",
        "esperado": "Um mesmo critério de igualdade (R$ 0,01) para destaque e para validação.",
        "observado": "O destaque exige |diferença| < 0,01; o bloqueio só ocorre com > 0,01. Diferença de exatamente "
                  "R$ 0,01 não é destacada, mas é aceita (e o turnpike também aceita).",
        "doc": "docs/desenvolvedor/processamento_comprovantes_pagamento.md §7",
        "local": "apps/retencoes/templates/fiscal/painel_comprovantes.html (atualizarBarraTotal, solicitarVinculo)",
    },
    # ------------------------------------------------- Retenções (diagnóstico 2026-12)
    "BUG-052": {
        "titulo": "Cadastro de nota fiscal e retenções sem rota: a aba 'Liquidações e retenções' quebra",
        "severidade": "S1-CRÍTICA", "area": "pagamentos / retencoes",
        "esperado": "Na spoke documentos_fiscais o operador marca o documento como fiscal e salva a nota com as "
                 "retenções (retencoes.md §1) — é a origem de toda retenção.",
        "observado": "As views toggle_documento_fiscal_action e salvar_nota_fiscal_action existem (expostas como "
                  "api_toggle_documento_fiscal / api_salvar_nota_fiscal), mas não há rota em apps/pagamentos/urls.py. "
                  "O template usa {% url 'api_toggle_documento_fiscal' %} → NoReverseMatch: a tela dá HTTP 500 nos "
                  "status editáveis e nenhuma retenção pode ser registrada pela interface.",
        "doc": "docs/fluxos/retencoes.md §1; docs/fluxos/pagamentos.md §9",
        "local": "apps/pagamentos/urls.py; apps/retencoes/templates/fiscal/documentos_fiscais.html:205, 219, 416",
        "sugestao": "Rotear as duas actions (POST, nomes *_action no namespace pagamentos) e cobrir "
                 "salvar_nota_fiscal_action com testes antes de liberar: hoje esse código nunca executou.",
    },
    "BUG-043": {
        "titulo": "Anexação de guia e comprovante de retenções sem formulário na interface",
        "severidade": "S1-CRÍTICA", "area": "retencoes",
        "esperado": "O operador anexa guia e comprovante do recolhimento pela tela (retencoes.md §5).",
        "observado": "A rota retencoes:anexar_documentos_retencoes_action existe, mas nenhum template a referencia: "
                  "a etapa só é alcançável por POST manual e o processo de IMPOSTOS nunca é documentado pela UI.",
        "doc": "docs/fluxos/retencoes.md §5",
        "local": "apps/retencoes/templates/fiscal/painel_impostos.html",
        "sugestao": "Ver docs/qualidade/plano_correcao_retencoes.md, Etapa 7.",
    },
    "BUG-044": {
        "titulo": "Status da retenção nunca sai de 'A RETER'",
        "severidade": "S3-MÉDIA", "area": "retencoes",
        "esperado": "A retenção reflete o ciclo registrada → agrupada → recolhida (diagrama de retencoes.md).",
        "observado": "Só salvar_nota_fiscal_action atribui status ('A RETER', na criação). Agrupamento e anexação "
                  "não alteram o status; filtros por status e o filtro 'com retenção' da conferência "
                  "(status != 'PAGO') ficam sem significado.",
        "doc": "docs/fluxos/retencoes.md (diagrama de workflow)",
        "local": "apps/retencoes/views/impostos/actions.py; apps/pagamentos/views/post_payment/conferencia/panels.py:22",
        "sugestao": "Ver docs/qualidade/plano_correcao_retencoes.md, Etapa 8.",
    },
    "BUG-045": {
        "titulo": "Coluna 'documentação completa' do painel de retenções nunca fica verdadeira",
        "severidade": "S3-MÉDIA", "area": "retencoes",
        "esperado": "Após anexar guia, comprovante e relatório, a retenção aparece como documentada (retencoes.md §2).",
        "observado": "O painel consulta DocumentoPagamentoImposto, que nenhum código de produção cria (mesma causa do BUG-015).",
        "doc": "docs/fluxos/retencoes.md §2",
        "local": "apps/retencoes/views/impostos/panels.py:115-130",
        "sugestao": "Ver docs/qualidade/plano_correcao_retencoes.md, Etapa 6.",
    },
    "BUG-046": {
        "titulo": "EFD-Reinf: pagamento a pessoa física é declarado no evento de pessoa jurídica (R-4020)",
        "severidade": "S2-ALTA", "area": "retencoes / reinf",
        "esperado": "Retenções série 4000 de beneficiário PF geram R-4010 (evtRetPF).",
        "observado": "get_serie_4000_data classifica PF como R-4010, mas gerar_lotes_reinf só emite _build_r4020_xml "
                  "(evtRetPJ) para todos os emitentes.",
        "doc": "docs/modulos/modulo_fiscal.md (Integração EFD-Reinf)",
        "local": "apps/retencoes/services/reinf.py:112, 333-339",
        "sugestao": "Bloquear PF com mensagem até existir o builder de R-4010 (plano, item 9.4).",
    },
    "BUG-047": {
        "titulo": "EFD-Reinf: eventos sem atributo Id e com tpAmb fixo em 2 (produção restrita)",
        "severidade": "S2-ALTA", "area": "retencoes / reinf",
        "esperado": "Cada evento tem Id no formato do leiaute e o ambiente é configurável.",
        "observado": "Os builders R-2010/R-4020 não definem Id em evtServTom/evtRetPJ e gravam tpAmb='2' fixo.",
        "doc": "docs/modulos/modulo_fiscal.md (Integração EFD-Reinf)",
        "local": "apps/retencoes/services/reinf.py:131, 174",
        "sugestao": "settings.REINF_TP_AMB e geração de Id (plano, itens 9.2 e 9.3).",
    },
    "BUG-048": {
        "titulo": "Ações de pendência em lote quebram: status_choice em StatusChoicesPendencias (FieldError/500)",
        "severidade": "S2-ALTA", "area": "pagamentos",
        "esperado": "Resolver/excluir pendências em lote atualiza o status e volta ao painel com mensagem.",
        "observado": "StatusChoicesPendencias é alias de StatusOpcoesPendencia (campo 'opcao_status'); o "
                  "get_or_create(status_choice__iexact=...) levanta FieldError → HTTP 500. Mesma causa raiz do BUG-004.",
        "doc": "docs/fluxos/pagamentos.md (pendências)",
        "local": "apps/pagamentos/views/support/pendencia/actions.py:39-42",
        "sugestao": "Trocar por opcao_status.",
    },
    "BUG-049": {
        "titulo": "Painel EFD-Reinf sem acesso pelo menu",
        "severidade": "S4-BAIXA", "area": "retencoes",
        "esperado": "O painel Reinf é alcançável pela navegação do módulo de retenções.",
        "observado": "A sidebar só tem 'Retenção de Impostos'; retencoes:reinf_list só é acessível digitando a URL.",
        "doc": "docs/desenvolvedor/dicionarios_operacionais.md (gerar_lote_reinf_action)",
        "local": "commons/templates/partials/sidebar.html",
    },
    "BUG-050": {
        "titulo": "Agrupamento mistura códigos de imposto e competências num mesmo processo de recolhimento",
        "severidade": "S2-ALTA", "area": "retencoes",
        "esperado": "Regra de negócio: um recolhimento (guia + comprovante + relação) por código de imposto por "
                 "competência; logo, um processo de recolhimento por par (código, competência).",
        "observado": "agrupar_retencoes_action cria um único processo para qualquer seleção.",
        "doc": "docs/qualidade/plano_correcao_retencoes.md (decisões D3/D4)",
        "local": "apps/retencoes/views/impostos/actions.py (agrupar_retencoes_action)",
        "sugestao": "Ver docs/qualidade/plano_correcao_retencoes.md, Etapa 6.2.",
    },
    "BUG-051": {
        "titulo": "EFD-Reinf: XMLs não identificam o prestador do serviço",
        "severidade": "S2-ALTA", "area": "retencoes / reinf",
        "esperado": "R-4020 informa o CNPJ do beneficiário em idePJ/cnpjPrestador; R-2010 informa o prestador em idePrestServ.",
        "observado": "R-4020 grava em cnpjPrestador o CNPJ do próprio órgão (o mesmo de ideContrib); R-2010 não tem "
                  "idePrestServ. Os arquivos são gerados um por prestador, mas o conteúdo não diz qual é.",
        "doc": "docs/modulos/modulo_fiscal.md (Integração EFD-Reinf)",
        "local": "apps/retencoes/services/reinf.py:123-157, 182-183, 326-339",
        "sugestao": "Passar o CNPJ do prestador aos builders; validar contra XSD (plano, item 9.1).",
    },
}
