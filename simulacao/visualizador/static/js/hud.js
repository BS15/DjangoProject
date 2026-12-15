// HUD: caixa de diálogo, relógio e linha do tempo lateral (o escritório fica em palco.js).
// Todo texto vindo dos artefatos entra por textContent (função el); nada de HTML montado a partir dos dados.
import { MODOS, ficha, rotuloDoRef } from "./acompanhar.js";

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

// Três linhas da batida (fazendo, resultado, encaminhamento), para o balão do palco e o topo do diálogo.
// Ações, chegadas e eventos trazem "narrativa" do normalizador; as demais batidas são montadas aqui.
export function linhasDaBatida(batida) {
  const verde = "#2e7d32";
  const vermelho = "#c62828";
  const azul = "#1f5f99";
  const escuro = "#1a1423";
  const n = batida.narrativa;
  if (n) {
    return [
      { texto: n.fazendo, cor: escuro, negrito: true, max: 2 },
      { texto: n.resultado, cor: batida.ok === false ? vermelho : verde, max: 3 },
      { texto: n.encaminhamento, cor: azul, max: 2 },
    ];
  }
  const d = batida.detalhe || {};
  if (batida.tipo === "conversa") {
    return [{ texto: batida.titulo, cor: escuro, negrito: true, max: 2 },
      { texto: `${(d.ferramentas || []).length} ferramenta(s) usada(s)`, cor: azul, max: 1 }];
  }
  if (batida.tipo === "conversa_fim") {
    return [{ texto: batida.titulo, cor: escuro, negrito: true, max: 1 }, { texto: d.resposta, cor: azul, max: 3 }];
  }
  if (batida.tipo === "achado") {
    return [{ texto: estadoLegivel(d.tipo), cor: escuro, negrito: true, max: 1 },
      { texto: d.descricao, cor: batida.subtipo === "telefone" ? azul : vermelho, max: 3 }];
  }
  if (batida.tipo === "travado") {
    const saida = (d.saidas || []).find((s) => (s.quem_pode || []).length) || (d.saidas || [])[0];
    const bloqueio = saida && (saida.bloqueios || [])[0];
    return [{ texto: `${batida.ref} (${batida.caso || "—"}) parado`, cor: escuro, negrito: true, max: 1 },
      { texto: d.rotulo || estadoLegivel(d.estado), cor: vermelho, max: 2 },
      { texto: saida ? `Próximo passo: ${saida.transicao} por ${(saida.quem_pode || []).join(", ") || "ninguém"}` +
        (bloqueio ? `; bloqueio: ${bloqueio}` : "") : "Sem saída disponível", cor: azul, max: 2 }];
  }
  if (batida.tipo === "parada") {
    return [{ texto: "Fim da rodada", cor: escuro, negrito: true, max: 1 }, { texto: d.motivo_parada, cor: azul, max: 2 }];
  }
  return [{ texto: batida.titulo, cor: escuro, negrito: true, max: 2 }];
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
  constructor({ quem, corpo, linha, dia, posicao, ficha: elementoFicha = null, tituloLinha = null }) {
    Object.assign(this, { quem, corpo, lista: linha, dia, posicao, elementoFicha, tituloLinha });
    this.itens = new Map();
    this.linhaDoTempo = null;
    this.suave = true;
    this.aoClicar = () => {};
    this.aoAcompanhar = null;
    this.filtro = { modo: "", valor: "" };
  }

  nomeDe(chave) {
    if (!chave) return "";
    if (LUGARES[chave]) return LUGARES[chave].nome;
    const pessoa = (this.linhaDoTempo?.elenco || []).find((p) => p.chave === chave);
    return pessoa ? pessoa.nome : chave;
  }

  montar(linhaDoTempo, aoClicar) {
    this.linhaDoTempo = linhaDoTempo;
    this.aoClicar = aoClicar;
    this.filtrar(linhaDoTempo.batidas || [], this.filtro);
  }

  // Monta a lista lateral só com as batidas visíveis. O rótulo omite o que o modo já fixa (o caso, o processo
  // ou a pessoa acompanhada) e, com uma entidade escolhida, mostra a mudança de estado de cada ação.
  _montarLinha(batidas) {
    this.lista.replaceChildren();
    this.itens.clear();
    const modo = this.filtro.valor ? this.filtro.modo : "";
    let diaAnterior = "";
    const ultimoEstado = new Map();
    for (const batida of batidas) {
      if (batida.dia !== diaAnterior) {
        diaAnterior = batida.dia;
        this.lista.append(el("li", { classe: "dia", texto: formatarDia(batida.dia) }));
      }
      const chaveQuem = batida.ator === "mundo" ? batida.para : batida.ator;
      const quem = this.nomeDe(chaveQuem);
      const fazendo = batida.narrativa ? batida.narrativa.fazendo.replace(/ \(([^)]*)\)$/, "") : batida.titulo;
      const prefixo = batida.caso && modo !== "caso" && modo !== "processo" ? batida.caso + " " : "";
      const pessoa = modo === "pessoa" && chaveQuem === this.filtro.valor ? "" : quem;
      let rotulo = `${iconeDe(batida)} ${prefixo}${pessoa ? pessoa + ": " : ""}${fazendo}`;
      // Só quando o estado do item muda em relação ao último visto na lista.
      if (modo && batida.tipo === "acao" && batida.estado_depois) {
        const anterior = ultimoEstado.get(batida.ref) || batida.estado_antes;
        if (batida.estado_depois !== anterior) rotulo += ` ⇒ ${estadoLegivel(batida.estado_depois)}`;
        ultimoEstado.set(batida.ref, batida.estado_depois);
      }
      if (modo === "pessoa" && batida.entrega && batida.entrega.para === this.filtro.valor && batida.ator !== this.filtro.valor) {
        rotulo += " (pasta chega)";
      }
      const item = el("li", { classe: batida.ok === false ? "falha" : "", texto: rotulo });
      item.dataset.i = String(batida.i);
      item.addEventListener("click", () => this.aoClicar(batida.i));
      this.itens.set(batida.i, item);
      this.lista.append(item);
    }
  }

  filtrar(visiveis, filtro = this.filtro) {
    this.filtro = { modo: (filtro && filtro.modo) || "", valor: (filtro && filtro.valor) || "" };
    this._montarLinha(visiveis);
    this._ficha(visiveis);
  }

  _ficha(visiveis) {
    const dados = this.linhaDoTempo ? ficha(this.linhaDoTempo, this.filtro, visiveis) : null;
    if (this.tituloLinha) {
      const modo = MODOS.find((m) => m.valor === this.filtro.modo);
      this.tituloLinha.textContent = dados ? `Tramitação · ${modo ? modo.rotulo : ""}` : "Linha do tempo";
    }
    if (!this.elementoFicha) return;
    this.elementoFicha.hidden = !dados;
    if (!dados) {
      this.elementoFicha.replaceChildren();
      return;
    }
    const par = ([rotulo, valor]) => el("div", {}, el("span", { classe: "rotulo", texto: rotulo + ": " }),
      document.createTextNode(String(valor)));
    const trajeto = dados.trajeto.length
      ? el("details", {}, el("summary", { texto: "Trajeto completo" }), ...dados.trajeto.map(par)) : null;
    this.elementoFicha.replaceChildren(el("div", { classe: "ficha-titulo", texto: dados.titulo }),
      ...dados.linhas.map(par), ...(trajeto ? [trajeto] : []));
  }

  mostrar(batida, posicao, total) {
    for (const item of this.lista.querySelectorAll(".atual")) item.classList.remove("atual");
    if (!batida) {
      this.dia.textContent = "—";
      this.posicao.textContent = "";
      return;
    }
    this.dia.textContent = formatarDia(batida.dia);
    this.posicao.textContent = `${posicao + 1}/${total}`;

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

    const linhas = [];
    if (batida.narrativa) {
      const n = batida.narrativa;
      linhas.push(el("div", { classe: "narrativa" },
        el("div", { classe: "titulo", texto: `${iconeDe(batida)} ${n.fazendo}` }),
        el("div", { classe: batida.ok === false ? "falha" : "ok", texto: n.resultado }),
        el("div", { classe: "encaminhamento", texto: `➜ ${n.encaminhamento}` })));
    } else {
      linhas.push(el("div", { classe: "titulo", texto: `${iconeDe(batida)} ${batida.titulo}` }));
    }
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
      adicionar("Ação", batida.acao);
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
    const atalhos = this._atalhos(batida);
    if (atalhos) linhas.push(atalhos);
    this.corpo.replaceChildren(...linhas);
    if (this.corpo.parentElement) this.corpo.parentElement.scrollTop = 0;
  }

  // Botões "Acompanhar": fixam o caso, o processo ou a pessoa desta batida e recomeçam do início dela.
  _atalhos(batida) {
    if (!this.aoAcompanhar) return null;
    const opcoes = [];
    if (batida.ref) opcoes.push(["processo", batida.ref, rotuloDoRef(batida.ref)]);
    if (batida.caso) opcoes.push(["caso", batida.caso, batida.caso]);
    for (const chave of [batida.ator, batida.para, batida.entrega && batida.entrega.para]) {
      const pessoa = (this.linhaDoTempo.elenco || []).find((p) => p.chave === chave);
      if (pessoa && !opcoes.some(([, valor]) => valor === chave)) opcoes.push(["pessoa", chave, pessoa.nome]);
    }
    const novas = opcoes.filter(([modo, valor]) => modo !== this.filtro.modo || valor !== this.filtro.valor);
    if (!novas.length) return null;
    const botoes = novas.map(([modo, valor, rotulo]) => {
      const botao = el("button", { classe: "atalho", texto: rotulo, titulo: `Acompanhar ${rotulo} do início` });
      botao.type = "button";
      botao.addEventListener("click", () => this.aoAcompanhar({ modo, valor }));
      return botao;
    });
    return el("div", { classe: "atalhos" }, el("span", { classe: "rotulo", texto: "Acompanhar: " }), ...botoes);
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
