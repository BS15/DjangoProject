# Inventário de Actions — Verbas / Demais trilhas

Este recorte cobre reembolsos, jetons, auxílios e a revisão operacional de solicitações agrupáveis.

## Visão do recorte

| Namespace | Actions |
|---|---:|
| `verbas/reembolsos` | 5 |
| `verbas/jetons` | 5 |
| `verbas/auxilios` | 5 |
| `verbas/solicitacoes` | 1 |
| **Total** | **16** |

## Namespace `verbas/reembolsos`

```mermaid
flowchart TD
    add_reembolso_action --> ReembolsoForm_save[ReembolsoForm.save]
    solicitar_autorizacao_reembolso_action -. mutacao de status .-> reembolso_solicitado["reembolso.transicionar('solicitar')"]
    autorizar_reembolso_action -. mutacao de status .-> reembolso_autorizado["reembolso.transicionar('autorizar')"]
    cancelar_reembolso_action --> cancelar_verba
    reembolso_documentos_action --> reordenar_documentos
```

| Action | Worker/helper/service acionado | Efeito principal |
|---|---|---|
| `add_reembolso_action` | `ReembolsoForm.save()` | cria reembolso |
| `solicitar_autorizacao_reembolso_action` | mutação de status | envia reembolso para autorização |
| `autorizar_reembolso_action` | mutação de status | autoriza reembolso |
| `cancelar_reembolso_action` | `cancelar_verba` | cancela reembolso e processa devolução quando couber |
| `reembolso_documentos_action` | editor padrão de documentos (formset + `reordenar_documentos`) | anexa, remove, tipa e ordena comprovantes (só em rascunho) |

## Namespace `verbas/jetons`

```mermaid
flowchart TD
    add_jeton_action --> JetonForm_save[JetonForm.save]
    solicitar_autorizacao_jeton_action -. mutacao de status .-> jeton_solicitado["jeton.transicionar('solicitar')"]
    autorizar_jeton_action -. mutacao de status .-> jeton_autorizado["jeton.transicionar('autorizar')"]
    cancelar_jeton_action --> cancelar_verba
    jeton_documentos_action --> reordenar_documentos
```

| Action | Worker/helper/service acionado | Efeito principal |
|---|---|---|
| `add_jeton_action` | `JetonForm.save()` | cria jeton |
| `solicitar_autorizacao_jeton_action` | mutação de status | envia jeton para autorização |
| `autorizar_jeton_action` | mutação de status | autoriza jeton |
| `cancelar_jeton_action` | `cancelar_verba` | cancela jeton |
| `jeton_documentos_action` | editor padrão de documentos (formset + `reordenar_documentos`) | anexa, remove, tipa e ordena documentos (só em rascunho) |

## Namespace `verbas/auxilios`

```mermaid
flowchart TD
    add_auxilio_action --> AuxilioForm_save[AuxilioForm.save]
    solicitar_autorizacao_auxilio_action -. mutacao de status .-> auxilio_solicitado["auxilio.transicionar('solicitar')"]
    autorizar_auxilio_action -. mutacao de status .-> auxilio_autorizado["auxilio.transicionar('autorizar')"]
    cancelar_auxilio_action --> cancelar_verba
    auxilio_documentos_action --> reordenar_documentos
```

| Action | Worker/helper/service acionado | Efeito principal |
|---|---|---|
| `add_auxilio_action` | `AuxilioForm.save()` | cria auxílio |
| `solicitar_autorizacao_auxilio_action` | mutação de status | envia auxílio para autorização |
| `autorizar_auxilio_action` | mutação de status | autoriza auxílio |
| `cancelar_auxilio_action` | `cancelar_verba` | cancela auxílio |
| `auxilio_documentos_action` | editor padrão de documentos (formset + `reordenar_documentos`) | anexa, remove, tipa e ordena documentos (só em rascunho) |

## Namespace `verbas/solicitacoes`

```mermaid
flowchart TD
    aprovar_revisao_solicitacao_action --> _emitir_pcd_e_enviar_para_assinatura_beneficiario
    _emitir_pcd_e_enviar_para_assinatura_beneficiario --> gerar_e_anexar_pcd_diaria
    _emitir_pcd_e_enviar_para_assinatura_beneficiario --> enviar_documento_para_assinatura
    aprovar_revisao_solicitacao_action -. mutacao de status .-> transicao_revisar["verba.transicionar('revisar')"]
```

| Action | Worker/helper/service acionado | Efeito principal |
|---|---|---|
| `aprovar_revisao_solicitacao_action` | `_emitir_pcd_e_enviar_para_assinatura_beneficiario`, `gerar_e_anexar_pcd_diaria`, `enviar_documento_para_assinatura` | revisa a solicitação, emite PCD e, no caso de diária, dispara assinatura eletrônica |

## Leitura prática

- Reembolsos, jetons e auxílios seguem um padrão quase espelhado: criar → solicitar autorização → autorizar → cancelar.
- O diferencial está em `reembolsos`, que também possui spoke documental explícita.
- A revisão de solicitações é o ponto onde verbas conversa com a infraestrutura transversal de assinatura eletrônica.