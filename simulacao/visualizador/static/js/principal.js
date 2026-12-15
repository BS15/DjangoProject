// Início do visualizador: lista de rodadas, upload, ligação entre reprodutor e HUD, atalhos de teclado.
import { MODOS, opcoesDeAcompanhamento } from "./acompanhar.js";
import { Leitura } from "./leitura_tela.js";
import { carregarPlanta, carregarRodada, enviarArquivos, listarRodadas } from "./dados.js";
import { Hud } from "./hud.js";
import { Palco } from "./palco.js";
import { INTERVALO_BASE_MS, Reprodutor } from "./reprodutor.js";

const $ = (id) => document.getElementById(id);
const reprodutor = new Reprodutor();
const hud = new Hud({ quem: $("dialogo-quem"), corpo: $("dialogo-corpo"), linha: $("linha"),
  dia: $("dia"), posicao: $("posicao"), ficha: $("ficha"), tituloLinha: $("titulo-linha") });
let planta = {};
let palco = null;
let opcoes = { caso: [], processo: [], pessoa: [] };
const leitura = new Leitura($("leitura-corpo"), (i) => {
  reprodutor.pausar();
  reprodutor.irParaBatida(i);
});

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

// Filtro pedido na URL: ?caso=C02, ?processo=processo:5 ou ?pessoa=elisa_souza.
function filtroDaUrl() {
  const parametros = new URLSearchParams(location.search);
  for (const modo of ["processo", "caso", "pessoa"]) {
    const valor = parametros.get(modo);
    if (valor && opcoes[modo].some((o) => o.valor === valor)) return { modo, valor };
  }
  return { modo: "", valor: "" };
}

function gravarNaUrl(filtro) {
  const url = new URL(location.href);
  for (const modo of ["processo", "caso", "pessoa"]) url.searchParams.delete(modo);
  if (filtro.modo && filtro.valor) url.searchParams.set(filtro.modo, filtro.valor);
  history.replaceState(null, "", url);
}

// Preenche os dois seletores (modo e entidade) conforme o filtro.
function mostrarSeletores(filtro) {
  $("modo").value = filtro.modo;
  const lista = opcoes[filtro.modo] || [];
  $("alvo").replaceChildren(opcao("", lista.length ? "(escolha)" : "(nenhum nesta rodada)"),
    ...lista.map((o) => opcao(o.valor, o.rotulo)));
  $("alvo").value = filtro.valor;
  $("alvo").hidden = !filtro.modo;
}

// Aplica o acompanhamento. Ao fixar uma entidade, o playback volta para a primeira batida dela;
// ao voltar para a esteira, continua de onde estava.
function acompanhar(filtro) {
  const novo = { modo: filtro.modo || "", valor: filtro.valor || "" };
  mostrarSeletores(novo);
  reprodutor.pausar();
  reprodutor.filtrar(novo, Boolean(novo.valor));
  if (palco) palco.filtrar(novo);
  gravarNaUrl(novo);
}

function abrir(linha) {
  opcoes = opcoesDeAcompanhamento(linha);
  const filtro = filtroDaUrl();
  mostrarSeletores(filtro);
  reprodutor.filtro = filtro;
  hud.filtro = filtro;
  hud.montar(linha, (i) => {
    reprodutor.pausar();
    reprodutor.irParaBatida(i);
  });
  if (palco) {
    palco.montar(linha);
    palco.filtrar(filtro);
  }
  const r = linha.rodada || {};
  avisar([
    r.chegadas_aproximadas ? "Rodada sem cena.json: chegadas aproximadas pelo YAML dos casos" : "",
    ...(r.avisos || []),
    r.com_ia ? `Com agentes Claude, US$ ${Number(r.usd || 0).toFixed(2)}` : "",
  ]);
  leitura.montar(linha);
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
  if (evento.detail === "filtro") {
    hud.filtrar(reprodutor.visiveis, reprodutor.filtro);
    leitura.filtrar(reprodutor.visiveis, reprodutor.filtro);
  }
  if (evento.detail !== "estado") {
    hud.mostrar(reprodutor.atual, reprodutor.pos, reprodutor.visiveis.length);
    leitura.mostrar(reprodutor.atual, hud.suave);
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
$("modo").replaceChildren(...MODOS.map((m) => opcao(m.valor, m.rotulo)));
$("modo").addEventListener("change", (e) => {
  const modo = e.target.value;
  const lista = opcoes[modo] || [];
  // Com uma só entidade no modo, ela já fica escolhida.
  acompanhar({ modo, valor: lista.length === 1 ? lista[0].valor : "" });
  if (modo && lista.length > 1) $("alvo").focus();
});
$("alvo").addEventListener("change", (e) => acompanhar({ modo: $("modo").value, valor: e.target.value }));
hud.aoAcompanhar = acompanhar;

// Vista: escritório animado (palco + observações) ou leitura (registro em texto). Também ?vista=leitura.
function mostrarVista(vista) {
  const lendo = vista === "leitura";
  $("vista").value = lendo ? "leitura" : "escritorio";
  $("palco").hidden = lendo;
  $("dialogo").hidden = lendo;
  $("leitura").hidden = !lendo;
  leitura.ativa = lendo;
  if (lendo) leitura.mostrar(reprodutor.atual, false);
  const url = new URL(location.href);
  if (lendo) url.searchParams.set("vista", "leitura");
  else url.searchParams.delete("vista");
  history.replaceState(null, "", url);
}
$("vista").addEventListener("change", (e) => mostrarVista(e.target.value));
mostrarVista(new URLSearchParams(location.search).get("vista"));
$("baixar").addEventListener("click", () => leitura.baixar());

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
