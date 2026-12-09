# Visualizador de rodadas

Playback, no navegador, de uma rodada da simulação já concluída: escritório 2D com as pessoas de
`acervo/mundo/pessoas.yaml` nas mesas e uma animação por ação. Plano, contrato dos artefatos e roteiro em
[`PLANO.md`](PLANO.md).

## Situação

Entregas 1 a 3 de 5: normalizador, `cena.json` em cada rodada, servidor local e player em texto (mesas por
zona, caixa de diálogo, linha do tempo lateral, controles). O escritório em pixel-art (Canvas) vem nas
entregas 4 e 5. Rodadas sem `cena.json` (anteriores) abrem com as chegadas tiradas do YAML dos casos.

## Como abrir (Codespaces ou local)

```bash
python manage.py simular C01 C02                 # gera uma rodada, sem IA
python -m simulacao.visualizador                 # http://localhost:8765/
python -m simulacao.visualizador --pasta ~/rodadas_guardadas --porta 8766   # outras pastas de rodadas
```

No Codespaces, a porta aparece em "Portas" com "Abrir no navegador" (fica privada). Também é possível
arrastar `trace.jsonl`, `resumo.json`, `agentes.jsonl` e `cena.json` para a página, ou usar "Abrir
arquivos…": o texto vai ao servidor só para normalizar, nada é gravado.

Controles: espaço (tocar/pausar), ← → (passo), ↓ (próximo dia), Home/End, velocidade, filtro por caso
(também `?caso=C02` na URL), clique na linha do tempo para pular.

Linha do tempo em JSON, sem servidor:

```bash
python -m simulacao.visualizador --json simulacao/saidas/<data-hora> [--resumo]
```

Não importa Django: lê os arquivos da rodada e o YAML do acervo.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `artefatos.py` | Leitura tolerante de `trace.jsonl`, `resumo.json`, `agentes.jsonl` e `cena.json` (linha inválida vira aviso) |
| `categorias.py` | Ação → uma das 8 categorias de animação; tabela explícita e reserva por prefixo |
| `normalizar.py` | Junta os artefatos numa lista de batidas ordenada, com chegadas, conversas, achados, entregas entre mesas e o fim da rodada |
| `servidor.py` | Servidor stdlib: página, `/api/rodadas`, `/api/rodadas/<id>`, `POST /api/normalizar`; CSP e caminhos restritos |
| `static/` | `index.html`, `estilo.css` e `js/` (`dados.js`, `reprodutor.js`, `hud.js`, `principal.js`); texto sempre por `textContent` |
| `planta.json` | Zonas, mesas, objetos, mesa de cada pessoa e zona por grupo do GeCap |

## Acrescentar uma pessoa ou mesa

Pessoa nova no `pessoas.yaml` não exige mudança: recebe a primeira mesa livre da zona do seu grupo
(`zona_por_grupo`), ou um hot desk se não tiver grupo, ou uma mesa avulsa. Para fixar a mesa, inclua a pessoa
em `planta.json` → `pessoas`. Mesa nova: `planta.json` → `mesas`, com zona e posição em blocos.

## Testes

```bash
pytest tests/simulacao/test_visualizador_normalizar.py tests/simulacao/test_visualizador_servidor.py
```
