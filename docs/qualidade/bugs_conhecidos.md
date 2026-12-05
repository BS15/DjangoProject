# Registro de Defeitos Conhecidos

!!! info "Arquivo gerado"
    Gerado por `pytest --known-bugs-report=docs/qualidade/bugs_conhecidos.md`.
    A fonte da verdade é `tests/known_bugs.py`; não edite este arquivo à mão.

Última geração: 2026-12-05 · Total de defeitos: 19

## Resumo por severidade

| Severidade | Significado | Qtd. |
|---|---|---|
| S1-CRÍTICA | Quebra o fluxo feliz documentado ou viola controle financeiro/segurança. | 1 |
| S2-ALTA | Exceção documentada não é tratada (erro 500, estado inconsistente). | 9 |
| S3-MÉDIA | Divergência funcional com contorno disponível. | 8 |
| S4-BAIXA | Divergência documentação × código sem impacto funcional direto. | 1 |

## Índice

| ID | Sev. | Área | Título | Status na última execução |
|---|---|---|---|---|
| [BUG-020](#bug-020) | S2-ALTA | suprimentos / verbas | Extrator de devolução duplicado em commons lê campos errados | 🔴 reproduz |
| [BUG-021](#bug-021) | S2-ALTA | pagamentos | IDs não numéricos em ações de lote causam 500 | 🔴 reproduz |
| [BUG-023](#bug-023) | S2-ALTA | verbas_indenizatorias | Views sem @permission_required | 🔴 reproduz |
| [BUG-033](#bug-033) | S2-ALTA | pagamentos | Painel de comprovantes descarta edições do operador e envia comprovantes filtrados zerados | não executado |
| [BUG-035](#bug-035) | S2-ALTA | pagamentos | Vinculação de comprovantes sem bloqueio: duas submissões simultâneas duplicam a baixa | não executado |
| [BUG-027](#bug-027) | S3-MÉDIA | suprimentos / governança | Suprimento: hub barra o backoffice e grupo canônico não concede suprimento | 🔴 reproduz |
| [BUG-028](#bug-028) | S3-MÉDIA | suprimentos | Suprimento: despesa aceita após envio da prestação | 🔴 reproduz |
| [BUG-029](#bug-029) | S3-MÉDIA | suprimentos | Cancelamento de suprimento grava tipo divergente | 🔴 reproduz |
| [BUG-036](#bug-036) | S3-MÉDIA | pagamentos / infraestrutura | Pré-visualização dos comprovantes fatiados responde 404 em produção (/media/ internal) | 🔴 reproduz |
| [BUG-038](#bug-038) | S3-MÉDIA | pagamentos | Sugestão de credor falha em formatos comuns de agência, conta e CPF/CNPJ | 🔴 reproduz |
| [BUG-039](#bug-039) | S3-MÉDIA | pagamentos | Número de autenticação do comprovante é extraído mas nunca gravado | não executado |
| [BUG-040](#bug-040) | S3-MÉDIA | pagamentos / infraestrutura | Comprovantes fatiados e não vinculados acumulam em temp/ sem limpeza | não executado |
| [BUG-041](#bug-041) | S3-MÉDIA | pagamentos / segurança | Fatiamento de comprovantes não limita tamanho nem número de páginas do PDF | não executado |
| [BUG-042](#bug-042) | S4-BAIXA | pagamentos | Painel de comprovantes usa tolerâncias diferentes para destacar e para bloquear | não executado |
| [BUG-056](#bug-056) | S1-CRÍTICA | pagamentos / verbas / suprimentos | Actions de aprovação/recusa e etapas da esteira sem formulário na interface | 🔴 reproduz |
| [BUG-054](#bug-054) | S2-ALTA | retencoes / reinf | EFD-Reinf: botão 'Gerar Lote' envia a competência em formato que a action recusa (HTTP 400) | 🔴 reproduz |
| [BUG-046](#bug-046) | S2-ALTA | retencoes / reinf | EFD-Reinf: pagamento a pessoa física é declarado no evento de pessoa jurídica (R-4020) | 🔴 reproduz |
| [BUG-047](#bug-047) | S2-ALTA | retencoes / reinf | EFD-Reinf: eventos sem atributo Id e com tpAmb fixo em 2 (produção restrita) | 🔴 reproduz |
| [BUG-051](#bug-051) | S2-ALTA | retencoes / reinf | EFD-Reinf: XMLs não identificam o prestador do serviço | 🔴 reproduz |

## Detalhamento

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

### BUG-039

**Número de autenticação do comprovante é extraído mas nunca gravado**

- **Severidade:** S3-MÉDIA
- **Área:** pagamentos
- **Comportamento documentado:** numero_comprovante extraído no modo auto é persistido em ComprovantePagamento.
- **Comportamento observado:** O payload de solicitarVinculo não inclui numero_comprovante; o campo fica NULL.
- **Referência na documentação:** docs/desenvolvedor/processamento_comprovantes_pagamento.md §7
- **Local provável no código:** apps/retencoes/templates/fiscal/painel_comprovantes.html (solicitarVinculo)
- **Sugestão de correção:** Incluir numero_comprovante no payload (e torná-lo editável no modo manual).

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

### BUG-042

**Painel de comprovantes usa tolerâncias diferentes para destacar e para bloquear**

- **Severidade:** S4-BAIXA
- **Área:** pagamentos
- **Comportamento documentado:** Um mesmo critério de igualdade (R$ 0,01) para destaque e para validação.
- **Comportamento observado:** O destaque exige |diferença| < 0,01; o bloqueio só ocorre com > 0,01. Diferença de exatamente R$ 0,01 não é destacada, mas é aceita (e o turnpike também aceita).
- **Referência na documentação:** docs/desenvolvedor/processamento_comprovantes_pagamento.md §7
- **Local provável no código:** apps/retencoes/templates/fiscal/painel_comprovantes.html (atualizarBarraTotal, solicitarVinculo)

### BUG-056

**Actions de aprovação/recusa e etapas da esteira sem formulário na interface**

- **Severidade:** S1-CRÍTICA
- **Área:** pagamentos / verbas / suprimentos
- **Comportamento documentado:** Toda action POST do fluxo é alcançável por um formulário ou botão em algum template.
- **Comportamento observado:** Nenhum template referencia: autorizar/recusar autorização, aprovar conferência, aprovar/recusar contabilização e conselho, montar pauta, arquivar, avançar para pagamento, analisar contingência (pagamentos); autorizar diária (verbas); fechar suprimento (suprimentos). Os painéis listam os processos mas não oferecem a ação; ex.: autorizacao.html só tem o link para o detalhe.
- **Referência na documentação:** docs/fluxos/pagamentos.md §§5, 9-11, 14-17; docs/fluxos/diarias.md; docs/fluxos/suprimento_fundos.md
- **Local provável no código:** apps/pagamentos/templates/pagamentos/*.html; tests/integridade/test_integridade_rotas.py (test_action_post_tem_formulario_na_interface)
- **Sugestão de correção:** Adicionar os formulários nos painéis/hubs de cada etapa (mesmo padrão do BUG-043).
- **Testes que reproduzem:**
    - `tests/integridade/test_integridade_rotas.py::test_action_post_tem_formulario_na_interface[pagamentos:analisar_contingencia_action]`
    - `tests/integridade/test_integridade_rotas.py::test_action_post_tem_formulario_na_interface[pagamentos:aprovar_conferencia_action]`
    - `tests/integridade/test_integridade_rotas.py::test_action_post_tem_formulario_na_interface[pagamentos:aprovar_conselho_action]`
    - `tests/integridade/test_integridade_rotas.py::test_action_post_tem_formulario_na_interface[pagamentos:aprovar_contabilizacao_action]`
    - `tests/integridade/test_integridade_rotas.py::test_action_post_tem_formulario_na_interface[pagamentos:arquivar_processo_action]`
    - `tests/integridade/test_integridade_rotas.py::test_action_post_tem_formulario_na_interface[pagamentos:autorizar_pagamento_action]`
    - `tests/integridade/test_integridade_rotas.py::test_action_post_tem_formulario_na_interface[pagamentos:avancar_para_pagamento_action]`
    - `tests/integridade/test_integridade_rotas.py::test_action_post_tem_formulario_na_interface[pagamentos:montar_pauta_reuniao_action]`
    - `tests/integridade/test_integridade_rotas.py::test_action_post_tem_formulario_na_interface[pagamentos:recusar_autorizacao_action]`
    - `tests/integridade/test_integridade_rotas.py::test_action_post_tem_formulario_na_interface[pagamentos:recusar_conselho_action]`
    - `tests/integridade/test_integridade_rotas.py::test_action_post_tem_formulario_na_interface[pagamentos:recusar_contabilizacao_action]`
    - `tests/integridade/test_integridade_rotas.py::test_action_post_tem_formulario_na_interface[suprimentos:fechar_suprimento_action]`
    - `tests/integridade/test_integridade_rotas.py::test_action_post_tem_formulario_na_interface[verbas_indenizatorias:autorizar_diaria_action]`

### BUG-054

**EFD-Reinf: botão 'Gerar Lote' envia a competência em formato que a action recusa (HTTP 400)**

- **Severidade:** S2-ALTA
- **Área:** retencoes / reinf
- **Comportamento documentado:** O botão do painel Reinf gera o ZIP da competência exibida.
- **Comportamento observado:** painel_reinf_view envia competencia='MM/AAAA'; gerar_lote_reinf_action só aceita 'AAAA-MM' e responde 400. A documentação (dicionarios_operacionais.md) promete os dois formatos.
- **Referência na documentação:** docs/desenvolvedor/dicionarios_operacionais.md (gerar_lote_reinf_action)
- **Local provável no código:** apps/retencoes/views/reinf/panels.py:20; apps/retencoes/views/reinf/actions.py:18-31
- **Sugestão de correção:** Aceitar MM/AAAA e AAAA-MM em _parse_competencia_post (plano, item 9.6).
- **Testes que reproduzem:**
    - `tests/fluxos/test_reinf.py::test_botao_gerar_lote_do_painel_funciona`

### BUG-046

**EFD-Reinf: pagamento a pessoa física é declarado no evento de pessoa jurídica (R-4020)**

- **Severidade:** S2-ALTA
- **Área:** retencoes / reinf
- **Comportamento documentado:** Retenções série 4000 de beneficiário PF geram R-4010 (evtRetPF).
- **Comportamento observado:** get_serie_4000_data classifica PF como R-4010, mas gerar_lotes_reinf só emite _build_r4020_xml (evtRetPJ) para todos os emitentes.
- **Referência na documentação:** docs/modulos/modulo_fiscal.md (Integração EFD-Reinf)
- **Local provável no código:** apps/retencoes/services/reinf.py:112, 333-339
- **Sugestão de correção:** Bloquear PF com mensagem até existir o builder de R-4010 (plano, item 9.4).
- **Testes que reproduzem:**
    - `tests/fluxos/test_reinf.py::test_pessoa_fisica_nao_vai_para_evento_de_pessoa_juridica`

### BUG-047

**EFD-Reinf: eventos sem atributo Id e com tpAmb fixo em 2 (produção restrita)**

- **Severidade:** S2-ALTA
- **Área:** retencoes / reinf
- **Comportamento documentado:** Cada evento tem Id no formato do leiaute e o ambiente é configurável.
- **Comportamento observado:** Os builders R-2010/R-4020 não definem Id em evtServTom/evtRetPJ e gravam tpAmb='2' fixo.
- **Referência na documentação:** docs/modulos/modulo_fiscal.md (Integração EFD-Reinf)
- **Local provável no código:** apps/retencoes/services/reinf.py:131, 174
- **Sugestão de correção:** settings.REINF_TP_AMB e geração de Id (plano, itens 9.2 e 9.3).
- **Testes que reproduzem:**
    - `tests/fluxos/test_reinf.py::test_ambiente_reinf_e_configuravel`
    - `tests/fluxos/test_reinf.py::test_evento_tem_id[S2000-INSS_R2010/R2010_]`
    - `tests/fluxos/test_reinf.py::test_evento_tem_id[S4000-Federais_R4020/R4020_]`

### BUG-051

**EFD-Reinf: XMLs não identificam o prestador do serviço**

- **Severidade:** S2-ALTA
- **Área:** retencoes / reinf
- **Comportamento documentado:** R-4020 informa o CNPJ do beneficiário em idePJ/cnpjPrestador; R-2010 informa o prestador em idePrestServ.
- **Comportamento observado:** R-4020 grava em cnpjPrestador o CNPJ do próprio órgão (o mesmo de ideContrib); R-2010 não tem idePrestServ. Os arquivos são gerados um por prestador, mas o conteúdo não diz qual é.
- **Referência na documentação:** docs/modulos/modulo_fiscal.md (Integração EFD-Reinf)
- **Local provável no código:** apps/retencoes/services/reinf.py:123-157, 182-183, 326-339
- **Sugestão de correção:** Passar o CNPJ do prestador aos builders; validar contra XSD (plano, item 9.1).
- **Testes que reproduzem:**
    - `tests/fluxos/test_reinf.py::test_r2010_identifica_o_prestador`
    - `tests/fluxos/test_reinf.py::test_r4020_identifica_o_prestador`

