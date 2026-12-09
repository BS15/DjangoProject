// HUD: mesas (em texto, até o palco em Canvas), caixa de diálogo e linha do tempo lateral.
// Todo texto vindo dos artefatos entra por textContent (função el); nada de HTML montado a partir dos dados.

export const ICONES = {
  correio: "✉", digitar: "⌨", anexar: "📎", carimbar: "✔", dinheiro: "$", encaminhar: "➜", recusa: "✖",
  conversa: "💬",
};
const ICONES_SUBTIPO = {
  bug: "⚠", telefone: "☎", pensando: "…", resposta: "…", observacao: "!", pergunta: "?", travado: "🔒",
  parada: "■", aviso: "!", protocolo: "📦", sistema: "🖥", evento: "📣",
};
const SITUACOES = { CONFERE: "🏅 confere", DEFEITO_PASSOU: "⚠ defeito passou", DIVERGE: "≠ diverge",
  TRAVADO: "🔒 travado", NAO_COBERTO: "— não coberto" };
const LUGARES = {
  mundo: { nome: "Mundo Externo", cargo: "caixa postal, credores, telefone" },
  arquivo: { nome: "Arquivo", cargo: "pastas encerradas" },
};

export function el(tag, opcoes = {}, ...filhos) {
  const elemento = document.createElement(tag);
  if (opcoes.classe) elemento.className = opcoes.classe;
  if (opcoes.texto !== undefined && opcoes.texto !== null) elemento.textContent = String(opcoes.texto);
  if (opcoes.titulo) elemento.title = String(opcoes.titulo);
  for (const filho of filhos) if (filho) elemento.append(filho);
  return elemento;
}

export function iconeDe(batida) {
  return ICONES_SUBTIPO[batida.subtipo] || ICONES[batida.categoria] || "•";
}

export function estadoLegivel(codigo) {
  if (!codigo) return "—";
  const texto = String(codigo).replaceAll("_", " ");
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

function texto(valor) {
  if (valor === null || valor === undefined) return "";
  return typeof valor === "string" ? valor : JSON.stringify(valor);
}

export class Hud {
  constructor({ palco, quem, corpo, linha, dia, posicao }) {
    Object.assign(this, { palco, quem, corpo, lista: linha, dia, posicao });
    this.mesas = new Map();
    this.itens = new Map();
    this.linhaDoTempo = null;
    this.suave = true;
  }

  nomeDe(chave) {
    if (!chave) return "";
    if (LUGARES[chave]) return LUGARES[chave].nome;
    const pessoa = (this.linhaDoTempo?.elenco || []).find((p) => p.chave === chave);
    return pessoa ? pessoa.nome : chave;
  }

  montar(linhaDoTempo, planta, aoClicar) {
    this.linhaDoTempo = linhaDoTempo;
    this._montarPalco(linhaDoTempo, planta);
    this._montarLinha(linhaDoTempo.batidas || [], aoClicar);
  }

  _montarPalco(linhaDoTempo, planta) {
    this.palco.replaceChildren();
    this.mesas.clear();
    const zonas = Object.entries(planta.zonas || {});
    zonas.push(["avulsa", { nome: "Mesas avulsas" }]);
    for (const [chave, zona] of zonas) {
      const caixa = el("div", { classe: "zona" }, el("h3", { texto: zona.nome }));
      const pessoas = (linhaDoTempo.elenco || []).filter((p) => p.zona === chave);
      const lugares = chave === "mundo_externo" ? ["mundo"] : chave === "contas_a_pagar" ? ["arquivo"] : [];
      if (!pessoas.length && !lugares.length) continue;
      for (const pessoa of pessoas) caixa.append(this._mesa(pessoa.chave, pessoa.nome, pessoa.cargo));
      for (const lugar of lugares) caixa.append(this._mesa(lugar, LUGARES[lugar].nome, LUGARES[lugar].cargo));
      this.palco.append(caixa);
    }
  }

  _mesa(chave, nome, cargo) {
    const icone = el("span", { classe: "icone" });
    const mesa = el("div", { classe: "mesa" }, icone, el("div", { classe: "nome", texto: nome }),
      el("div", { classe: "cargo", texto: cargo }));
    this.mesas.set(chave, { mesa, icone });
    return mesa;
  }

  _montarLinha(batidas, aoClicar) {
    this.lista.replaceChildren();
    this.itens.clear();
    let diaAnterior = "";
    for (const batida of batidas) {
      if (batida.dia !== diaAnterior) {
        diaAnterior = batida.dia;
        this.lista.append(el("li", { classe: "dia", texto: formatarDia(batida.dia) }));
      }
      const quem = batida.ator === "mundo" ? this.nomeDe(batida.para) : this.nomeDe(batida.ator);
      const item = el("li", {
        classe: batida.ok === false ? "falha" : "",
        texto: `${iconeDe(batida)} ${batida.caso ? batida.caso + " " : ""}${quem ? quem + ": " : ""}${batida.titulo}`,
      });
      item.dataset.i = String(batida.i);
      item.addEventListener("click", () => aoClicar(batida.i));
      this.itens.set(batida.i, item);
      this.lista.append(item);
    }
  }

  filtrar(visiveis) {
    const mostrar = new Set(visiveis.map((b) => b.i));
    const diasVisiveis = new Set(visiveis.map((b) => formatarDia(b.dia)));
    for (const item of this.lista.children) {
      item.hidden = item.classList.contains("dia") ? !diasVisiveis.has(item.textContent)
        : !mostrar.has(Number(item.dataset.i));
    }
  }

  mostrar(batida, posicao, total) {
    for (const { mesa, icone } of this.mesas.values()) {
      mesa.classList.remove("ativa", "recebe");
      icone.textContent = "";
    }
    for (const item of this.lista.querySelectorAll(".atual")) item.classList.remove("atual");
    if (!batida) {
      this.dia.textContent = "—";
      this.posicao.textContent = "";
      return;
    }
    this.dia.textContent = formatarDia(batida.dia);
    this.posicao.textContent = `${posicao + 1}/${total}`;

    const ator = this.mesas.get(batida.ator);
    if (ator) {
      ator.mesa.classList.add("ativa");
      ator.icone.textContent = iconeDe(batida);
    }
    const destino = batida.entrega ? batida.entrega.para : batida.para;
    const recebe = this.mesas.get(destino);
    if (recebe && destino !== batida.ator) recebe.mesa.classList.add("recebe");

    const item = this.itens.get(batida.i);
    if (item) {
      item.classList.add("atual");
      item.scrollIntoView({ block: "nearest", behavior: this.suave ? "smooth" : "auto" });
    }
    this._dialogo(batida);
  }

  _dialogo(batida) {
    const pessoa = (this.linhaDoTempo.elenco || []).find((p) => p.chave === batida.ator);
    this.quem.textContent = batida.ator === "mundo" ? "Mundo Externo"
      : pessoa ? `${pessoa.nome} · ${pessoa.cargo}` : batida.ator || "Mesa de tramitação";
    if (batida.ia) this.quem.textContent += " · IA";

    const linhas = [el("div", { classe: "titulo", texto: `${iconeDe(batida)} ${batida.titulo}` })];
    const d = batida.detalhe || {};
    if (batida.caso || batida.ref) {
      const caso = (this.linhaDoTempo.casos || {})[batida.caso];
      linhas.push(el("div", { classe: "rotulo",
        texto: [batida.caso, caso && caso.titulo, batida.ref].filter(Boolean).join(" · ") }));
    }
    const adicionar = (rotulo, valor, classe = "") => {
      if (valor === "" || valor === null || valor === undefined) return;
      linhas.push(el("div", { classe }, el("span", { classe: "rotulo", texto: rotulo + ": " }),
        document.createTextNode(texto(valor))));
    };

    if (batida.tipo === "acao") {
      if (batida.estado_antes || batida.estado_depois) {
        adicionar("Estado", `${estadoLegivel(batida.estado_antes)} → ${estadoLegivel(batida.estado_depois)}`);
      }
      linhas.push(el("div", { classe: batida.ok ? "ok" : "falha", texto: batida.ok ? "✔ OK" : "✖ RECUSADA / FALHOU" }));
      for (const [nivel, mensagem] of d.mensagens || []) {
        linhas.push(el("div", { classe: "msg-" + nivel, texto: `[${nivel}] ${mensagem}` }));
      }
      if (!(d.mensagens || []).length) adicionar("Tela", d.resposta);
      adicionar("Observação", d.observacao);
      adicionar("Sem tela", d.sem_tela, "falha");
      for (const [chave, valor] of Object.entries(d.dados || {})) adicionar(chave, valor);
      if (batida.entrega) adicionar("Pasta vai para", this.nomeDe(batida.entrega.para));
      if (d.erro_servidor) {
        linhas.push(el("details", {}, el("summary", { classe: "falha", texto: "⚠ Erro do servidor (traceback)" }),
          el("pre", { texto: d.erro_servidor })));
      }
    } else if (batida.tipo === "chegada" || batida.tipo === "evento") {
      adicionar("Canal", d.canal);
      adicionar("De", this.nomeDe(d.de));
      adicionar("Evento", d.evento);
      adicionar("Mensagem", d.mensagem);
      adicionar("Entregue a", this.nomeDe(batida.para));
    } else if (batida.tipo === "conversa") {
      adicionar("Modelo", d.modelo);
      adicionar("Ferramentas", (d.ferramentas || []).join(", "));
      adicionar("Custo (US$)", d.usd);
      if (d.pedido) linhas.push(el("details", {}, el("summary", { texto: "Fila enviada ao agente" }),
        el("div", { texto: d.pedido })));
    } else if (batida.tipo === "conversa_fim") {
      adicionar("Resposta do agente", d.resposta);
    } else if (batida.tipo === "achado") {
      adicionar(estadoLegivel(d.tipo), d.descricao);
    } else if (batida.tipo === "travado") {
      adicionar("Estado", d.rotulo || estadoLegivel(d.estado));
      for (const saida of d.saidas || []) {
        const bloqueios = (saida.bloqueios || []).join("; ") || "nenhum";
        adicionar(`Saída ${saida.transicao}`, `papel ${saida.papel}; quem pode: ${(saida.quem_pode || []).join(", ") || "ninguém"}; bloqueios: ${bloqueios}`);
      }
      for (const falha of d.ultimas_falhas || []) adicionar("Falha recente", falha, "falha");
    } else if (batida.tipo === "parada") {
      adicionar("Motivo", d.motivo_parada);
      linhas.push(this._placar());
    }
    this.corpo.replaceChildren(...linhas);
  }

  _placar() {
    const tabela = el("table", {}, el("tr", {}, el("th", { texto: "Caso" }), el("th", { texto: "Situação" }),
      el("th", { texto: "Estado final" })));
    for (const [id, caso] of Object.entries(this.linhaDoTempo.casos || {})) {
      tabela.append(el("tr", {}, el("td", { texto: `${id} ${caso.titulo || ""}` }),
        el("td", { texto: SITUACOES[caso.situacao] || caso.situacao || "—" }),
        el("td", { texto: caso.estado_final || "—" })));
    }
    return tabela;
  }
}

export function formatarDia(dia) {
  if (!dia) return "";
  const data = new Date(dia + "T12:00:00");
  if (Number.isNaN(data.getTime())) return dia;
  return data.toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit", year: "numeric" });
}
