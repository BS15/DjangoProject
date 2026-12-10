// HUD: caixa de diálogo, relógio e linha do tempo lateral (o escritório fica em palco.js).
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
  constructor({ quem, corpo, linha, dia, posicao }) {
    Object.assign(this, { quem, corpo, lista: linha, dia, posicao });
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

  montar(linhaDoTempo, aoClicar) {
    this.linhaDoTempo = linhaDoTempo;
    this._montarLinha(linhaDoTempo.batidas || [], aoClicar);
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
        texto: `${iconeDe(batida)} ${batida.caso ? batida.caso + " " : ""}${quem ? quem + ": " : ""}` +
          `${batida.narrativa ? batida.narrativa.fazendo.replace(/ \(([^)]*)\)$/, "") : batida.titulo}`,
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
    this.corpo.replaceChildren(...linhas);
    if (this.corpo.parentElement) this.corpo.parentElement.scrollTop = 0;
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
