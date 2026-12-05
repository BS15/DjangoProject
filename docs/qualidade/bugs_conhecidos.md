# Registro de Defeitos Conhecidos

!!! info "Arquivo gerado"
    Gerado por `pytest --known-bugs-report=docs/qualidade/bugs_conhecidos.md`.
    A fonte da verdade é `tests/known_bugs.py`; não edite este arquivo à mão.

Última geração: 2026-12-05 · Total de defeitos: 5

## Resumo por severidade

| Severidade | Significado | Qtd. |
|---|---|---|
| S1-CRÍTICA | Quebra o fluxo feliz documentado ou viola controle financeiro/segurança. | 0 |
| S2-ALTA | Exceção documentada não é tratada (erro 500, estado inconsistente). | 0 |
| S3-MÉDIA | Divergência funcional com contorno disponível. | 5 |
| S4-BAIXA | Divergência documentação × código sem impacto funcional direto. | 0 |

## Índice

| ID | Sev. | Área | Título | Status na última execução |
|---|---|---|---|---|
| [BUG-027](#bug-027) | S3-MÉDIA | suprimentos / governança | Suprimento: hub barra o backoffice e grupo canônico não concede suprimento | 🔴 reproduz |
| [BUG-028](#bug-028) | S3-MÉDIA | suprimentos | Suprimento: despesa aceita após envio da prestação | 🔴 reproduz |
| [BUG-029](#bug-029) | S3-MÉDIA | retenções / listagens | Painel fiscal (visão NF): filtro Emitente/Credor sempre responde 500 | 🔴 reproduz |
| [BUG-030](#bug-030) | S3-MÉDIA | retenções / listagens | Painel fiscal (visão individual): filtro Emitente/Credor responde 500 com nome | 🔴 reproduz |
| [BUG-031](#bug-031) | S3-MÉDIA | retenções / listagens | Painel fiscal: Nº do Processo não numérico responde 500 | 🔴 reproduz |

## Detalhamento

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

**Painel fiscal (visão NF): filtro Emitente/Credor sempre responde 500**

- **Severidade:** S3-MÉDIA
- **Área:** retenções / listagens
- **Comportamento documentado:** Busca parcial pelo nome do emitente filtra as notas fiscais.
- **Comportamento observado:** RetencaoNotaFilter.emitente aplica icontains sobre a FK nome_emitente → FieldError (Unsupported lookup) para qualquer valor digitado.
- **Referência na documentação:** tests/integridade/test_filtros_listagem.py
- **Local provável no código:** apps/retencoes/filters.py (RetencaoNotaFilter.emitente)
- **Testes que reproduzem:**
    - `tests/integridade/test_filtros_listagem.py::test_entrada_tipica_nao_levanta_excecao[retencoes.RetencaoNotaFilter.emitente]`
    - `tests/integridade/test_filtros_listagem.py::test_painel_impostos_com_filtros_responde_200[nf-emitente]`

### BUG-030

**Painel fiscal (visão individual): filtro Emitente/Credor responde 500 com nome**

- **Severidade:** S3-MÉDIA
- **Área:** retenções / listagens
- **Comportamento documentado:** Busca pelo nome do emitente filtra as retenções.
- **Comportamento observado:** RetencaoIndividualFilter.emitente compara texto exato com a FK nota_fiscal__nome_emitente → ValueError (Field 'id' expected a number).
- **Referência na documentação:** tests/integridade/test_filtros_listagem.py
- **Local provável no código:** apps/retencoes/filters.py (RetencaoIndividualFilter.emitente)
- **Testes que reproduzem:**
    - `tests/integridade/test_filtros_listagem.py::test_entrada_tipica_nao_levanta_excecao[retencoes.RetencaoIndividualFilter.emitente]`
    - `tests/integridade/test_filtros_listagem.py::test_painel_impostos_com_filtros_responde_200[individual-emitente]`

### BUG-031

**Painel fiscal: Nº do Processo não numérico responde 500**

- **Severidade:** S3-MÉDIA
- **Área:** retenções / listagens
- **Comportamento documentado:** Valor não numérico vira erro de formulário (ou lista vazia).
- **Comportamento observado:** Os filtros processo/processo_lancamento são CharFilter sobre campo inteiro → ValueError (Field 'id' expected a number) com entrada como '12a'.
- **Referência na documentação:** tests/integridade/test_filtros_listagem.py
- **Local provável no código:** apps/retencoes/filters.py (RetencaoNota/Processo/IndividualFilter)
- **Testes que reproduzem:**
    - `tests/integridade/test_filtros_listagem.py::test_entrada_tipica_nao_levanta_excecao[retencoes.RetencaoIndividualFilter.processo_lancamento]`
    - `tests/integridade/test_filtros_listagem.py::test_entrada_tipica_nao_levanta_excecao[retencoes.RetencaoNotaFilter.processo]`
    - `tests/integridade/test_filtros_listagem.py::test_entrada_tipica_nao_levanta_excecao[retencoes.RetencaoProcessoFilter.processo]`
    - `tests/integridade/test_filtros_listagem.py::test_painel_impostos_com_filtros_responde_200[processo-numero-invalido]`

