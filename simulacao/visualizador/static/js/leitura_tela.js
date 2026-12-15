// Tela da vista de leitura: monta o registro (leitura.js) com textContent, destaca o ato atual do playback e
// baixa o registro em .txt. Clique num ato leva o playback até ele.
import { el } from "./hud.js";
import { registro, registroEmTexto } from "./leitura.js";

export class Leitura {
  constructor(corpo, aoClicar) {
    this.corpo = corpo;
    this.aoClicar = aoClicar;
    this.linhaDoTempo = { batidas: [], elenco: [], casos: {}, rodada: {} };
    this.registro = null;
    this.filtro = { modo: "", valor: "" };
    this.itens = new Map();
    this.ativa = false;
  }

  montar(linhaDoTempo) {
    this.linhaDoTempo = linhaDoTempo;
  }

  filtrar(visiveis, filtro) {
    this.filtro = filtro || { modo: "", valor: "" };
    this.registro = registro(this.linhaDoTempo, visiveis, this.filtro);
    const reg = this.registro;
    const identificacao = el("div", { classe: "identificacao" },
      ...reg.identificacao.map(([rotulo, valor]) => el("div", {}, el("span", { classe: "rotulo", texto: rotulo + ": " }),
        document.createTextNode(String(valor)))),
      el("div", {}, el("span", { classe: "rotulo", texto: "Atos registrados: " }), document.createTextNode(String(reg.total))));
    const blocos = [el("h1", { texto: reg.titulo }), identificacao];
    this.itens.clear();
    for (const dia of reg.dias) {
      blocos.push(el("h2", { texto: dia.data }));
      const lista = el("ol");
      for (const e of dia.entradas) {
        const item = el("li", { classe: e.falha ? "falha" : "" },
          el("div", {}, el("span", { texto: `${e.numero}. ` }), el("span", { classe: "autor", texto: e.autor }),
            e.referencia ? el("span", { classe: "referencia", texto: ` · ${e.referencia}` }) : null),
          ...e.frases.map((frase) => el("div", { classe: "frase", texto: frase })));
        item.addEventListener("click", () => this.aoClicar(e.i));
        this.itens.set(e.i, item);
        lista.append(item);
      }
      blocos.push(lista);
    }
    if (!reg.total) blocos.push(el("p", { texto: "Nenhum ato registrado para esta seleção." }));
    this.corpo.replaceChildren(...blocos);
  }

  // Destaca o ato da batida atual; numa conversa interna (omitida), o último ato antes dela.
  mostrar(batida, suave = true) {
    for (const item of this.corpo.querySelectorAll("li.atual")) item.classList.remove("atual");
    if (!batida) return;
    let item = this.itens.get(batida.i);
    if (!item) {
      const anteriores = [...this.itens.keys()].filter((i) => i <= batida.i);
      item = anteriores.length ? this.itens.get(anteriores[anteriores.length - 1]) : null;
    }
    if (!item) return;
    item.classList.add("atual");
    if (this.ativa) item.scrollIntoView({ block: "nearest", behavior: suave ? "smooth" : "auto" });
  }

  baixar() {
    if (!this.registro) return;
    const texto = registroEmTexto(this.registro);
    const nome = ["tramitacao", (this.linhaDoTempo.rodada || {}).nome, this.filtro.valor]
      .filter(Boolean).join("_").replace(/[^\w.-]+/g, "_");
    const url = URL.createObjectURL(new Blob([texto], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `${nome}.txt`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
