# ADR-0002: Definições de workflow em YAML versionado, com overlays por instalação

**Status:** Proposto · **Data:** 2026-12-06

## Contexto

As definições precisam ser legíveis por quem não programa, revisáveis, auditáveis e adaptáveis
por órgão sem *fork* do código. Mudanças de fluxo num conselho são raras (ordem de uma por ano).

## Decisão

- Definições base em `workflows/*.yaml`, versionadas no repositório.
- Ajustes por instalação em `<WORKFLOW_OVERLAY_DIR>/*.override.yaml` (diretório configurável em
  settings), aplicados por merge declarativo (`adicionar_*`, `remover_*`, `alterar_*`).
- Mapeamento papel → grupo/cargo em arquivo próprio da instalação (`papeis.yaml`).
- Tudo validado no startup (Django system check) e em CI (`manage.py workflow_validar`).
- Sem edição de definições pelo admin ou banco de dados.

## Alternativas consideradas

- **Definições em banco, editáveis no admin:** flexível, mas sem revisão, sem histórico legível,
  sujeita a configuração inválida em produção e difícil de testar. Rejeitada para a V1.
- **Módulos Python declarativos:** melhor tipagem, porém menos acessível a não desenvolvedores e
  convida a lógica arbitrária dentro da definição. Mantida como alternativa se o YAML se mostrar
  limitante.

## Consequências

- Toda mudança de fluxo passa por revisão (PR) e por `workflow_validar`.
- Diagramas de fluxo podem ser gerados a partir da definição real.
- Dependência explícita de PyYAML em `requirements.txt`.
