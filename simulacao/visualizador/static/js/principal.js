// Início do visualizador: lista de rodadas, upload, ligação entre reprodutor e HUD, atalhos de teclado.
import { carregarPlanta, carregarRodada, enviarArquivos, listarRodadas } from "./dados.js";
import { Hud } from "./hud.js";
import { Palco } from "./palco.js";
import { INTERVALO_BASE_MS, Reprodutor } from "./reprodutor.js";

const $ = (id) => document.getElementById(id);
const reprodutor = new Reprodutor();
const hud = new Hud({ quem: $("dialogo-quem"), corpo: $("dialogo-corpo"), linha: $("linha"),
  dia: $("dia"), posicao: $("posicao") });
let planta = {};
let palco = null;

function avisar(mensagens) {
  const aviso = $("aviso");
  aviso.textContent = mensagens.filter(Boolean).join(" · ");
  aviso.hidden = !aviso.textContent;
}

function opcao(valor, rotulo) {
  const elemento = document.createElement("option");
  elemento.value = valor;
  elemento.textContent = rotulo;
  return elemento;
}

function abrir(linha) {
  const casos = Object.entries(linha.casos || {});
  $("caso").replaceChildren(opcao("", "todos"), ...casos.map(([id, c]) => opcao(id, `${id} ${c.titulo || ""}`)));
  const pedido = new URLSearchParams(location.search).get("caso") || "";
  $("caso").value = linha.casos && linha.casos[pedido] ? pedido : "";
  hud.montar(linha, (i) => {
    reprodutor.pausar();
    reprodutor.irParaBatida(i);
  });
  if (palco) {
    palco.montar(linha);
    palco.filtrarCaso($("caso").value);
  }
  const r = linha.rodada || {};
  avisar([
    r.chegadas_aproximadas ? "Rodada sem cena.json: chegadas aproximadas pelo YAML dos casos" : "",
    ...(r.avisos || []),
    r.com_ia ? `Com agentes Claude, US$ ${Number(r.usd || 0).toFixed(2)}` : "",
  ]);
  reprodutor.caso = $("caso").value;
  reprodutor.carregar(linha);
}

async function escolherRodada(id) {
  if (!id) return;
  try {
    abrir(await carregarRodada(id));
    const url = new URL(location.href);
    url.searchParams.set("rodada", id);
    history.replaceState(null, "", url);
  } catch (erro) {
    avisar([`Não foi possível abrir a rodada: ${erro.message}`]);
  }
}

async function enviar(arquivos) {
  try {
    abrir(await enviarArquivos(arquivos));
    $("rodada").value = "";
  } catch (erro) {
    avisar([`Não foi possível abrir os arquivos: ${erro.message}`]);
  }
}

reprodutor.addEventListener("mudou", (evento) => {
  if (evento.detail === "filtro") hud.filtrar(reprodutor.visiveis);
  if (evento.detail !== "estado") {
    hud.mostrar(reprodutor.atual, reprodutor.pos, reprodutor.visiveis.length);
    if (palco) palco.mostrar(reprodutor.atual);
  }
  $("tocar").textContent = reprodutor.tocando ? "⏸" : "▶";
});

$("rodada").addEventListener("change", (e) => escolherRodada(e.target.value));
$("upload").addEventListener("change", (e) => enviar(e.target.files));
$("tocar").addEventListener("click", () => reprodutor.alternar());
$("voltar").addEventListener("click", () => { reprodutor.pausar(); reprodutor.passo(-1); });
$("avancar").addEventListener("click", () => { reprodutor.pausar(); reprodutor.passo(1); });
$("inicio").addEventListener("click", () => { reprodutor.pausar(); reprodutor.inicio(); });
$("proximo-dia").addEventListener("click", () => reprodutor.proximoDia());
$("velocidade").addEventListener("change", (e) => {
  reprodutor.definirVelocidade(e.target.value);
  if (palco) palco.definirDuracao(INTERVALO_BASE_MS * 0.9 / reprodutor.velocidade);
});
$("caso").addEventListener("change", (e) => {
  reprodutor.filtrar(e.target.value);
  if (palco) palco.filtrarCaso(e.target.value);
  const url = new URL(location.href);
  if (e.target.value) url.searchParams.set("caso", e.target.value);
  else url.searchParams.delete("caso");
  history.replaceState(null, "", url);
});

const movimentoReduzido = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
$("reduzir").checked = movimentoReduzido;
hud.suave = !movimentoReduzido;
$("reduzir").addEventListener("change", (e) => {
  hud.suave = !e.target.checked;
  if (palco) palco.reduzido = e.target.checked;
});

// Clique numa mesa: vai para a próxima ação daquela pessoa.
function proximaDe(chave) {
  const indice = reprodutor.visiveis.findIndex((b, k) => k > reprodutor.pos && b.ator === chave);
  if (indice >= 0) {
    reprodutor.pausar();
    reprodutor.irPara(indice);
  }
}

document.addEventListener("keydown", (e) => {
  if (["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement?.tagName)) return;
  const acoes = {
    " ": () => reprodutor.alternar(),
    ArrowLeft: () => { reprodutor.pausar(); reprodutor.passo(-1); },
    ArrowRight: () => { reprodutor.pausar(); reprodutor.passo(1); },
    ArrowDown: () => reprodutor.proximoDia(),
    Home: () => { reprodutor.pausar(); reprodutor.inicio(); },
    End: () => { reprodutor.pausar(); reprodutor.fim(); },
  };
  if (acoes[e.key]) {
    e.preventDefault();
    acoes[e.key]();
  }
});

// Arrastar e soltar os arquivos de uma rodada.
let arrastando = 0;
document.addEventListener("dragenter", (e) => { e.preventDefault(); arrastando += 1; $("soltar").hidden = false; });
document.addEventListener("dragleave", () => { arrastando -= 1; if (arrastando <= 0) $("soltar").hidden = true; });
document.addEventListener("dragover", (e) => e.preventDefault());
document.addEventListener("drop", (e) => {
  e.preventDefault();
  arrastando = 0;
  $("soltar").hidden = true;
  if (e.dataTransfer?.files?.length) enviar(e.dataTransfer.files);
});

async function iniciar() {
  try {
    planta = await carregarPlanta();
    try {
      palco = await Palco.criar($("palco"), planta);
      palco.reduzido = movimentoReduzido;
      palco.definirDuracao(INTERVALO_BASE_MS * 0.9 / reprodutor.velocidade);
      palco.aoClicar = proximaDe;
    } catch (erro) {
      avisar([`Escritório indisponível (${erro.message}); seguindo só com o texto.`]);
    }
    const rodadas = await listarRodadas();
    const seletor = $("rodada");
    seletor.replaceChildren(opcao("", rodadas.length ? "(escolha)" : "(nenhuma em simulacao/saidas)"),
      ...rodadas.map((r) => opcao(r.id, `${r.nome} · ${(r.casos || []).length} caso(s)` +
        (r.usd ? ` · US$ ${Number(r.usd).toFixed(2)}` : "") + (r.arquivos.includes("trace.jsonl") ? "" : " · sem trace"))));
    const pedida = new URLSearchParams(location.search).get("rodada");
    const escolhida = rodadas.find((r) => r.id === pedida) || rodadas[0];
    if (escolhida) {
      seletor.value = escolhida.id;
      await escolherRodada(escolhida.id);
    }
  } catch (erro) {
    avisar([`Servidor indisponível: ${erro.message}`]);
  }
}

iniciar();
