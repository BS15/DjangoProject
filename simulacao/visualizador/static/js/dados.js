// Acesso à API do servidor local. Os dados que voltam são tratados como texto puro pelo HUD.
export const VERSAO = 1;
export const ARQUIVOS = ["trace.jsonl", "resumo.json", "agentes.jsonl", "cena.json"];

async function lerJson(resposta) {
  let corpo = null;
  try {
    corpo = await resposta.json();
  } catch {
    throw new Error(`resposta inválida do servidor (HTTP ${resposta.status})`);
  }
  if (!resposta.ok) throw new Error(corpo && corpo.erro ? corpo.erro : `HTTP ${resposta.status}`);
  return corpo;
}

function conferirVersao(linha) {
  if (!linha || linha.versao !== VERSAO) {
    throw new Error(`linha do tempo na versão ${linha && linha.versao}; esperada ${VERSAO}`);
  }
  return linha;
}

export async function listarRodadas() {
  return (await lerJson(await fetch("/api/rodadas"))).rodadas;
}

export async function carregarRodada(id) {
  return conferirVersao(await lerJson(await fetch("/api/rodadas/" + encodeURIComponent(id))));
}

export async function carregarPlanta() {
  return lerJson(await fetch("/planta.json"));
}

// Upload manual: lê os arquivos no navegador e manda o texto para normalizar (nada é gravado no servidor).
export async function enviarArquivos(lista) {
  const arquivos = {};
  for (const arquivo of lista) {
    if (ARQUIVOS.includes(arquivo.name)) arquivos[arquivo.name] = await arquivo.text();
  }
  if (!Object.keys(arquivos).length) {
    throw new Error("nenhum arquivo reconhecido; use " + ARQUIVOS.join(", "));
  }
  const resposta = await fetch("/api/normalizar", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ nome: "upload", arquivos }),
  });
  return conferirVersao(await lerJson(resposta));
}
