# Registro de Defeitos Conhecidos

!!! info "Arquivo gerado"
    Gerado por `pytest --known-bugs-report=docs/qualidade/bugs_conhecidos.md`.
    A fonte da verdade é `tests/known_bugs.py`; não edite este arquivo à mão.

Última geração: 2026-12-07 · Total de defeitos: 3

## Resumo por severidade

| Severidade | Significado | Qtd. |
|---|---|---|
| S1-CRÍTICA | Quebra o fluxo feliz documentado ou viola controle financeiro/segurança. | 0 |
| S2-ALTA | Exceção documentada não é tratada (erro 500, estado inconsistente). | 1 |
| S3-MÉDIA | Divergência funcional com contorno disponível. | 2 |
| S4-BAIXA | Divergência documentação × código sem impacto funcional direto. | 0 |

## Índice

| ID | Sev. | Área | Título | Status na última execução |
|---|---|---|---|---|
| [BUG-062](#bug-062) | S2-ALTA | pagamentos / cadastro | Novo processo: empenho digitado na capa é descartado sem aviso | 🔴 reproduz |
| [BUG-027](#bug-027) | S3-MÉDIA | suprimentos / governança | Suprimento: hub barra o backoffice e grupo canônico não concede suprimento | 🔴 reproduz |
| [BUG-028](#bug-028) | S3-MÉDIA | suprimentos | Suprimento: despesa aceita após envio da prestação | 🔴 reproduz |

## Detalhamento

### BUG-062

**Novo processo: empenho digitado na capa é descartado sem aviso**

- **Severidade:** S2-ALTA
- **Área:** pagamentos / cadastro
- **Comportamento documentado:** Nota, data e ano de empenho informados ao criar (ou editar a capa de) um processo ficam gravados, ou o formulário recusa e explica como registrar o empenho.
- **Comportamento observado:** _salvar_processo_completo chama ProcessoForm.save(commit=False), e o empenho só é gravado com commit=True: o processo vai para A Pagar sem documento orçamentário e a tela informa sucesso. Gravar exige um DocumentoOrcamentario com arquivo (registrar_documento_orcamentario), que não existe na criação.
- **Referência na documentação:** docs/fluxos (empenho); apps/pagamentos/forms.py ProcessoForm.save
- **Local provável no código:** apps/pagamentos/views/pre_payment/helpers.py:34; apps/pagamentos/forms.py:123
- **Testes que reproduzem:**
    - `tests/e2e/test_jornada_novo_processo.py::test_empenho_na_capa_leva_processo_para_a_pagar`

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

