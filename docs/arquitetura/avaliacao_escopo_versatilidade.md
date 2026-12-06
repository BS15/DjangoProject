# Avaliação de Escopo e Versatilidade

> **Natureza:** diagnóstico arquitetural (dezembro/2026, fase Pré-V1).
> **Pergunta de origem:** a estrutura do GeCap é especializada demais no contas a pagar do CRECI,
> a ponto de torná-lo insustentável ou irreproduzível? Como ele se compara a plataformas de
> tramitação digital como SEI, eproc e SGPe (SC)?

## Resumo

A preocupação procede pela metade. **O domínio não é o problema; a forma como a especialização
está codificada é.** Sistemas verticais especializados podem durar décadas. O GeCap fica frágil
porque as regras específicas (status, papéis, integrações) estão escritas em código, e não em
configuração, e porque a manutenção depende de uma única pessoa.

---

## 1. SEI, eproc e SGPe são outra categoria de sistema

| | SEI / SGPe | eproc | GeCap |
|---|---|---|---|
| Natureza | Plataforma de protocolo e tramitação documental (GED) | Processo judicial eletrônico | Backoffice financeiro de uma esteira específica |
| Onde vivem as regras de negócio | Nas pessoas e nos documentos: unidades, despachos, tramitação. O sistema não sabe o que é um "pagamento". | No rito processual, configurado por tribunal | No código Python: 12 status fixos, validação de transições, PDFs gerados automaticamente |
| Estrutura organizacional | Unidades, setores, tramitação, NUP, níveis de sigilo | Órgãos julgadores, perfis | Apenas grupos de permissão. Sem unidades e sem tramitação. |
| Versatilidade | Muito alta: qualquer tipo de processo | Média | Baixa: feito para um fluxo exato |
| Controle embutido | Baixo: o SEI permite tramitar qualquer coisa para qualquer lugar | Médio | Alto: bloqueia transições inválidas, sela registros pagos, impede avanço sem documento de empenho, vincula retenções à EFD-Reinf |

O GeCap não deve ser medido contra o SEI. Ele está mais próximo de um módulo de ERP contábil
público (como o Implanta/SISCAC), situado a jusante do SEI. Órgãos que usam SEI continuam
precisando de algo como o GeCap para retenções, Reinf, conciliação e suprimento de fundos.
A força do SEI é a flexibilidade; a do GeCap é o controle imposto. É uma troca legítima, não um
defeito de projeto.

## 2. O domínio é mais amplo que "contas a pagar do CRECI"

A maior parte do que o GeCap modela segue regras nacionais, e não específicas do CRECI:

- **Empenho → liquidação → pagamento** é obrigatório para todo ente público (Lei 4.320/64).
- **Retenções de impostos e EFD-Reinf** (`apps/retencoes`) valem para todo ente que retém tributos.
- **Suprimento de fundos, diárias e reembolsos** existem em todo o setor público.
- **Jetons, apreciação pelo conselho fiscal e SISCAC** são comuns aos cerca de 500+ conselhos de
  fiscalização profissional (CRM, CREA, CRC, CRO, CRECI etc.): todos autarquias federais, sob as
  mesmas regras contábeis, auditados pelo TCU e majoritariamente usuários do Implanta.

O público natural é, portanto, o **setor de conselhos profissionais**, não um único CRECI. É um
nicho real, e um sistema especializado nele pode ser sustentável.

## 3. O risco real: regras escritas em código em vez de configuradas

Pontos que obrigariam um segundo conselho a fazer *fork* do código em vez de apenas ajustar
configurações:

1. **Workflow embutido no código.** `StatusProcesso`
   (`apps/pagamentos/domain_models/processos.py`) contém strings fixas como
   `"CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL"`. As transições são cadeias de `if` em
   `verificar_turnpike` (`apps/pagamentos/validators.py`) e um dicionário em
   `verificar_turnpike_diaria` (`apps/verbas_indenizatorias/validators.py`).
2. **Configurabilidade aparente.** `StatusOpcoesProcesso` é uma tabela, o que sugere status
   configuráveis, mas o código cria registros pelo nome com
   `get_or_create(opcao_status__iexact=...)`. Se alguém editar a tabela, o código recria os nomes
   originais.
3. **Pelo menos cinco mecanismos de status independentes:** processos, verbas indenizatórias,
   suprimentos, retenções e contingências, cada um implementado de um jeito. Falta um núcleo de
   workflow compartilhado.
4. **Papéis fixos.** `ContingenciaProcessual` tem campos fixos para supervisor, ordenador,
   conselho e contadora. Os PDFs imprimem "Presidente" como literal
   (`apps/verbas_indenizatorias/pdf_generators.py`). Outro conselho com cadeia de aprovação
   diferente precisaria alterar o schema.
5. **Cada novo tipo de verba exige mudanças em vários pontos.** `CancelamentoProcessual` tem uma
   FK por tipo de verba; `sincronizar_relacoes_apos_transicao`
   (`apps/verbas_indenizatorias/services/processo_integration.py`) lista os quatro querysets
   manualmente.
6. **Integrações dependentes de formatos frágeis.** `parse_siscac_report`
   (`apps/pagamentos/utils`) lê o relatório PDF com regex (`20\d{2}PG\d{5}`); qualquer mudança no
   layout do relatório do Implanta quebra a conciliação. A assinatura eletrônica está acoplada
   diretamente ao Autentique (`AssinaturaEletronica`).

**O que já está bem resolvido:** papel timbrado configurável (`LETTERHEAD_PATH`), trilha de
auditoria (django-simple-history), ~550 testes, ~6.600 linhas de documentação, Docker, e a
separação clara entre views e services (Manager-Worker, Hub-and-Spoke).

## 4. O maior risco de sustentabilidade é humano, não a especialização

- O histórico do git mostra **um único autor humano**; os demais commits são de agentes de IA
  (Claude, Copilot). Sem esse mantenedor, ninguém mais conhece o código.
- Há resíduos de iteração rápida: scripts avulsos na raiz (`fix_all.py`, `map_urls.py`,
  `fix_namespaces.py`, arquivos espúrios como `=4.0.0`) e blocos de "aliases legados" que
  contrariam a regra de não manter compatibilidade descrita em
  [Estado de Desenvolvimento](development_state.md).
- O *Clean Slate Protocol* é adequado agora, mas sem data ou critérios objetivos para a V1
  significa que ainda não há experiência com migrações sobre dados reais.

Um sistema altamente configurável mantido por uma pessoa com apoio de IA é **mais** frágil que um
especializado, porque mais variação significa mais casos de borda a dominar. A especificidade
ajuda. O que falta é separar o motor da configuração.

## 5. Recomendações (por ordem de valor)

1. **Não tentar virar SEI.** Integrar: armazenar o NUP do SEI/SGPe no `Processo` e, futuramente,
   usar os web services do SEI para anexar o processo consolidado. Deixar tramitação e unidades
   organizacionais para essas plataformas.
2. **Construir um núcleo de workflow único** que substitua os cinco mecanismos de status: máquina
   de estados declarada por entidade (estados, transições, guardas, papel exigido, ações na
   entrada). Opções: django-viewflow, django-fsm ou ~300 linhas próprias. O fluxo do CRECI passa a
   ser a definição padrão, não o próprio código.
3. **Mover papéis e signatários para configuração:** cadeia de aprovação, quem assina cada PDF,
   cargos dos signatários. Baixo custo e remove as premissas mais visivelmente específicas.
4. **Isolar integrações atrás de interfaces:** por exemplo `RelatorioPagamentosAdapter` (primeira
   implementação: PDF do SISCAC) e `ProvedorAssinatura` (primeira implementação: Autentique).
5. **Teste do segundo conselho.** Pedir a um CRC ou CREA (ou simular) a lista de onde o fluxo
   deles diverge. Tudo que exigir mudança de código vai para o backlog. Mede portabilidade muito
   melhor que a comparação com o SEI.
6. **Reduzir o risco de mantenedor único:** ADRs para as decisões centrais, limpeza da raiz do
   repositório, critérios objetivos para a V1 e ao menos um segundo revisor humano.

## Conclusão

O GeCap não é insustentável por ser especializado. Ele fica frágil porque a especialização está
no código (status, papéis, integrações), e não em configuração, e porque depende de um único
mantenedor. Corrigidos esses dois pontos, pode ser reaproveitado por outros conselhos
profissionais sem precisar competir com o SEI.
