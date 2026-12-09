# Visualizador de rodadas

Playback, no navegador, de uma rodada da simulação já concluída: escritório 2D com as pessoas de
`acervo/mundo/pessoas.yaml` nas mesas e uma animação por ação. Plano, contrato dos artefatos e roteiro em
[`PLANO.md`](PLANO.md).

## Situação

Entregas 1 e 2 de 5: normalizador da linha do tempo e `cena.json` gravado em cada rodada (elenco, casos,
chegadas e eventos do mundo). Sem interface gráfica ainda. Rodadas sem `cena.json` (anteriores) abrem com as
chegadas tiradas do YAML dos casos (`chegadas_aproximadas`).

```bash
python manage.py simular C01 C02                                    # gera uma rodada, sem IA
python -m simulacao.visualizador --json simulacao/saidas/<data-hora>            # linha do tempo em JSON
python -m simulacao.visualizador --json simulacao/saidas/<data-hora> --resumo   # só contagens
```

Não importa Django: lê os arquivos da rodada e o YAML do acervo.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `artefatos.py` | Leitura tolerante de `trace.jsonl`, `resumo.json`, `agentes.jsonl` e `cena.json` (linha inválida vira aviso) |
| `categorias.py` | Ação → uma das 8 categorias de animação; tabela explícita e reserva por prefixo |
| `normalizar.py` | Junta os artefatos numa lista de batidas ordenada, com chegadas, conversas, achados, entregas entre mesas e o fim da rodada |
| `planta.json` | Zonas, mesas, objetos, mesa de cada pessoa e zona por grupo do GeCap |

## Acrescentar uma pessoa ou mesa

Pessoa nova no `pessoas.yaml` não exige mudança: recebe a primeira mesa livre da zona do seu grupo
(`zona_por_grupo`), ou um hot desk se não tiver grupo, ou uma mesa avulsa. Para fixar a mesa, inclua a pessoa
em `planta.json` → `pessoas`. Mesa nova: `planta.json` → `mesas`, com zona e posição em blocos.

## Testes

```bash
pytest tests/simulacao/test_visualizador_normalizar.py
```
