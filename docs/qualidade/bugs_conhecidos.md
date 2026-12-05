# Registro de Defeitos Conhecidos

!!! info "Arquivo gerado"
    Gerado por `pytest --known-bugs-report=docs/qualidade/bugs_conhecidos.md`.
    A fonte da verdade é `tests/known_bugs.py`; não edite este arquivo à mão.

Última geração: 2026-12-05 · Total de defeitos: 10

## Resumo por severidade

| Severidade | Significado | Qtd. |
|---|---|---|
| S1-CRÍTICA | Quebra o fluxo feliz documentado ou viola controle financeiro/segurança. | 1 |
| S2-ALTA | Exceção documentada não é tratada (erro 500, estado inconsistente). | 1 |
| S3-MÉDIA | Divergência funcional com contorno disponível. | 6 |
| S4-BAIXA | Divergência documentação × código sem impacto funcional direto. | 2 |

## Índice

| ID | Sev. | Área | Título | Status na última execução |
|---|---|---|---|---|
| [BUG-033](#bug-033) | S2-ALTA | pagamentos | Painel de comprovantes descarta edições do operador e envia comprovantes filtrados zerados | não executado |
| [BUG-027](#bug-027) | S3-MÉDIA | suprimentos / governança | Suprimento: hub barra o backoffice e grupo canônico não concede suprimento | 🔴 reproduz |
| [BUG-028](#bug-028) | S3-MÉDIA | suprimentos | Suprimento: despesa aceita após envio da prestação | 🔴 reproduz |
| [BUG-036](#bug-036) | S3-MÉDIA | pagamentos / infraestrutura | Pré-visualização dos comprovantes fatiados responde 404 em produção (/media/ internal) | 🔴 reproduz |
| [BUG-038](#bug-038) | S3-MÉDIA | pagamentos | Sugestão de credor falha em formatos comuns de agência, conta e CPF/CNPJ | 🔴 reproduz |
| [BUG-039](#bug-039) | S3-MÉDIA | pagamentos | Número de autenticação do comprovante é extraído mas nunca gravado | não executado |
| [BUG-040](#bug-040) | S3-MÉDIA | pagamentos / infraestrutura | Comprovantes fatiados e não vinculados acumulam em temp/ sem limpeza | não executado |
| [BUG-042](#bug-042) | S4-BAIXA | pagamentos | Painel de comprovantes usa tolerâncias diferentes para destacar e para bloquear | não executado |
| [BUG-056](#bug-056) | S1-CRÍTICA | pagamentos / verbas / suprimentos | Actions de aprovação/recusa e etapas da esteira sem formulário na interface | 🔴 reproduz |
| [BUG-057](#bug-057) | S4-BAIXA | desenvolvedor / RBAC | Health checks de integrações exigem a permissão inexistente 'auth.staff' | 🔴 reproduz |

## Detalhamento

### BUG-033

**Painel de comprovantes descarta edições do operador e envia comprovantes filtrados zerados**

- **Severidade:** S2-ALTA
- **Área:** pagamentos
- **Comportamento documentado:** Credor, valor e data revisados pelo operador são os enviados na vinculação (§7.2).
- **Comportamento observado:** Os campos editáveis não gravam em comprovantesEmMemoria: filtrar ou ordenar redesenha a tabela com os valores extraídos e perde as edições. Soma e payload leem o DOM, então um comprovante selecionado mas oculto por filtro conta como R$ 0,00 e vai com credor e data vazios (data errada altera a competência das retenções).
- **Referência na documentação:** docs/desenvolvedor/processamento_comprovantes_pagamento.md §7
- **Local provável no código:** apps/retencoes/templates/fiscal/painel_comprovantes.html (renderizarTabela, calcularSomaSelecionados, solicitarVinculo)
- **Sugestão de correção:** Gravar cada edição em comprovantesEmMemoria (listener input/change) e calcular soma e payload a partir do estado em memória.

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

### BUG-057

**Health checks de integrações exigem a permissão inexistente 'auth.staff'**

- **Severidade:** S4-BAIXA
- **Área:** desenvolvedor / RBAC
- **Comportamento documentado:** As telas de status das integrações ficam acessíveis ao perfil definido (ex.: is_staff).
- **Comportamento observado:** @permission_required('auth.staff') nunca é satisfeito: só superusuário acessa.
- **Referência na documentação:** docs/governanca/matriz_permissoes.md
- **Local provável no código:** apps/desenvolvedor/health_check_views.py:20, 81
- **Sugestão de correção:** Decidir o público (staff ou superusuário) e usar staff_member_required/user_passes_test.
- **Testes que reproduzem:**
    - `tests/integridade/test_integridade_rotas.py::test_permissao_citada_existe[auth.staff]`

