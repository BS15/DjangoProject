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
    # ------------------------------------------------------------------ S2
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
    "BUG-042": {
        "titulo": "Painel de comprovantes usa tolerâncias diferentes para destacar e para bloquear",
        "severidade": "S4-BAIXA", "area": "pagamentos",
        "esperado": "Um mesmo critério de igualdade (R$ 0,01) para destaque e para validação.",
        "observado": "O destaque exige |diferença| < 0,01; o bloqueio só ocorre com > 0,01. Diferença de exatamente "
                  "R$ 0,01 não é destacada, mas é aceita (e o turnpike também aceita).",
        "doc": "docs/desenvolvedor/processamento_comprovantes_pagamento.md §7",
        "local": "apps/retencoes/templates/fiscal/painel_comprovantes.html (atualizarBarraTotal, solicitarVinculo)",
    },
    "BUG-056": {
        "titulo": "Actions de aprovação/recusa e etapas da esteira sem formulário na interface",
        "severidade": "S1-CRÍTICA", "area": "pagamentos / verbas / suprimentos",
        "esperado": "Toda action POST do fluxo é alcançável por um formulário ou botão em algum template.",
        "observado": "Nenhum template referencia: autorizar/recusar autorização, aprovar conferência, aprovar/recusar "
                  "contabilização e conselho, montar pauta, arquivar, avançar para pagamento, analisar contingência "
                  "(pagamentos); autorizar diária (verbas); fechar suprimento (suprimentos). Os painéis listam os "
                  "processos mas não oferecem a ação; ex.: autorizacao.html só tem o link para o detalhe.",
        "doc": "docs/fluxos/pagamentos.md §§5, 9-11, 14-17; docs/fluxos/diarias.md; docs/fluxos/suprimento_fundos.md",
        "local": "apps/pagamentos/templates/pagamentos/*.html; tests/integridade/test_integridade_rotas.py "
                 "(test_action_post_tem_formulario_na_interface)",
        "sugestao": "Adicionar os formulários nos painéis/hubs de cada etapa (mesmo padrão do BUG-043).",
    },
    # ------------------------------------------------- Retenções (diagnóstico 2026-12)
    "BUG-054": {
        "titulo": "EFD-Reinf: botão 'Gerar Lote' envia a competência em formato que a action recusa (HTTP 400)",
        "severidade": "S2-ALTA", "area": "retencoes / reinf",
        "esperado": "O botão do painel Reinf gera o ZIP da competência exibida.",
        "observado": "painel_reinf_view envia competencia='MM/AAAA'; gerar_lote_reinf_action só aceita 'AAAA-MM' e "
                  "responde 400. A documentação (dicionarios_operacionais.md) promete os dois formatos.",
        "doc": "docs/desenvolvedor/dicionarios_operacionais.md (gerar_lote_reinf_action)",
        "local": "apps/retencoes/views/reinf/panels.py:20; apps/retencoes/views/reinf/actions.py:18-31",
        "sugestao": "Aceitar MM/AAAA e AAAA-MM em _parse_competencia_post (plano, item 9.6).",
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
