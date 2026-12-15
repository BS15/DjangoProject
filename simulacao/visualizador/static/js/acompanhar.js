// Modo de acompanhamento: escolhe uma entidade (caso, processo ou pessoa) e reduz a linha do tempo às batidas dela,
// na ordem em que aconteceram. Módulo puro (sem DOM), testado no Node.
export const MODOS = [
  { valor: "", rotulo: "tudo (esteira)" },
  { valor: "caso", rotulo: "caso" },
  { valor: "processo", rotulo: "processo" },
  { valor: "pessoa", rotulo: "funcionário" },
];

const NOMES_DE_ITEM = { processo: "Processo", diaria: "Diária", suprimento: "Suprimento", reembolso: "Reembolso",
  retencao: "Retenção", recolhimento: "Recolhimento", verba: "Verba", valor_a_receber: "Valor a receber",
  prestacao: "Prestação de contas", prestacao_suprimento: "Prestação do suprimento", reinf: "Reinf",
  conferir: "Conferência", expediente: "Expediente", pedido: "Pedido" };

// "processo:5" → "Processo 5"; formatos desconhecidos voltam como vieram.
export function rotuloDoRef(ref) {
  const [tipo, numero] = String(ref || "").split(":");
  if (!numero) return String(ref || "");
  const nome = NOMES_DE_ITEM[tipo] || (tipo.charAt(0).toUpperCase() + tipo.slice(1).replaceAll("_", " "));
  return `${nome} ${numero}`;
}

// Caso de cada item (ref), pela primeira batida que liga os dois; itens sem caso (Reinf, recolhimento do mês)
// ficam com caso vazio.
export function casoDosRefs(batidas) {
  const casos = new Map();
  for (const b of batidas || []) {
    if (b.ref && (!casos.has(b.ref) || (!casos.get(b.ref) && b.caso))) casos.set(b.ref, b.caso || "");
  }
  return casos;
}

function ordemDoRef(ref) {
  const [tipo, numero] = String(ref).split(":");
  return [tipo, Number(numero) || 0];
}

// Opções de cada modo, só com entidades que aparecem na linha do tempo.
export function opcoesDeAcompanhamento(linha) {
  const batidas = linha.batidas || [];
  // Casos do resumo e também os que só aparecem nas batidas (lotes de retenção do mês, por exemplo).
  const dadosDosCasos = linha.casos || {};
  const idsDosCasos = [...Object.keys(dadosDosCasos)];
  for (const b of batidas) if (b.caso && !idsDosCasos.includes(b.caso)) idsDosCasos.push(b.caso);
  const casos = idsDosCasos.map((id) => ({ valor: id, rotulo: `${id} ${(dadosDosCasos[id] || {}).titulo || ""}`.trim() }));
  const doRef = casoDosRefs(batidas);
  const processos = [...doRef.keys()]
    .sort((a, b) => {
      const [ta, na] = ordemDoRef(a);
      const [tb, nb] = ordemDoRef(b);
      return (doRef.get(a) || "~").localeCompare(doRef.get(b) || "~") || ta.localeCompare(tb) || na - nb;
    })
    .map((ref) => ({ valor: ref, rotulo: `${doRef.get(ref) || "sem caso"} · ${rotuloDoRef(ref)}` }));
  const ativos = new Set();
  for (const b of batidas) for (const chave of envolvidos(b)) ativos.add(chave);
  const pessoas = (linha.elenco || []).filter((p) => ativos.has(p.chave))
    .map((p) => ({ valor: p.chave, rotulo: p.nome || p.chave }));
  return { caso: casos, processo: processos, pessoa: pessoas };
}

// Pessoas que participam da batida: quem age, quem recebe e para quem a pasta segue.
export function envolvidos(batida) {
  const chaves = [batida.ator, batida.para, batida.entrega && batida.entrega.para];
  return chaves.filter((c) => c && c !== "mundo" && c !== "arquivo");
}

// Critério de cada modo. O fim da rodada fica sempre visível, para o placar.
// Processo: as batidas do item mais as do mesmo caso que não têm item (chegada dos documentos, achados do caso).
export function criterio(filtro, batidas) {
  const modo = (filtro && filtro.modo) || "";
  const valor = (filtro && filtro.valor) || "";
  if (!modo || !valor) return () => true;
  if (modo === "caso") return (b) => b.tipo === "parada" || b.caso === valor;
  if (modo === "processo") {
    const caso = casoDosRefs(batidas).get(valor) || "";
    return (b) => b.tipo === "parada" || b.ref === valor || (!b.ref && !!caso && b.caso === caso);
  }
  if (modo === "pessoa") return (b) => b.tipo === "parada" || envolvidos(b).includes(valor);
  return () => true;
}

export function filtrarBatidas(batidas, filtro) {
  const passa = criterio(filtro, batidas);
  return (batidas || []).filter(passa);
}

// Para o palco: quais pastas aparecem (no modo processo, só a do item; no modo caso, as do caso).
export function mostraPasta(filtro, pasta) {
  if (!filtro || !filtro.valor) return true;
  if (filtro.modo === "caso") return !pasta.caso || pasta.caso === filtro.valor;
  if (filtro.modo === "processo") return pasta.ref === filtro.valor;
  return true;
}

function nomeDe(linha, chave) {
  if (chave === "arquivo") return "Arquivo";
  if (chave === "mundo") return "Mundo Externo";
  const pessoa = (linha.elenco || []).find((p) => p.chave === chave);
  return pessoa ? pessoa.nome : chave;
}

function legivel(codigo) {
  const texto = String(codigo || "").replaceAll("_", " ");
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

// Caminho do item: estados por que passou e pessoas por quem a pasta passou, sem repetições seguidas.
export function trajeto(batidas, ref) {
  const estados = [];
  const maos = [];
  const juntar = (lista, valor) => { if (valor && lista[lista.length - 1] !== valor) lista.push(valor); };
  for (const b of batidas) {
    if (b.ref !== ref || b.tipo !== "acao") continue;
    juntar(estados, b.estado_antes);
    juntar(estados, b.estado_depois);
    juntar(maos, b.ator);
    if (b.entrega) juntar(maos, b.entrega.para);
  }
  return { estados, maos };
}

// Ficha da entidade acompanhada: título, pares [rótulo, valor] em texto puro e, no modo processo, o trajeto
// (estados e pessoas), exibido recolhido.
export function ficha(linha, filtro, visiveis) {
  if (!filtro || !filtro.modo || !filtro.valor) return null;
  const batidas = linha.batidas || [];
  const proprias = visiveis.filter((b) => b.tipo !== "parada");
  const acoes = proprias.filter((b) => b.tipo === "acao");
  const falhas = proprias.filter((b) => b.ok === false).length;
  const dias = proprias.map((b) => b.dia).filter(Boolean);
  const periodo = dias.length ? `${dias[0]} a ${dias[dias.length - 1]}` : "—";
  const linhas = [];
  const trajetoCompleto = [];
  let titulo = "";

  if (filtro.modo === "processo") {
    const caso = casoDosRefs(batidas).get(filtro.valor) || "";
    const dadosCaso = (linha.casos || {})[caso] || {};
    const { estados, maos } = trajeto(batidas, filtro.valor);
    titulo = caso ? `${rotuloDoRef(filtro.valor)} · ${caso}` : rotuloDoRef(filtro.valor);
    linhas.push(["Caso", `${caso} ${dadosCaso.titulo || ""}`.trim() || "—"]);
    linhas.push(["Estado final", legivel(estados[estados.length - 1]) || "—"]);
    trajetoCompleto.push(["Estados", estados.map(legivel).join(" → ") || "—"]);
    trajetoCompleto.push(["Passou por", maos.map((c) => nomeDe(linha, c)).join(" → ") || "—"]);
  } else if (filtro.modo === "caso") {
    const dadosCaso = (linha.casos || {})[filtro.valor] || {};
    const refs = [...new Set(proprias.map((b) => b.ref).filter(Boolean))];
    titulo = `${filtro.valor} ${dadosCaso.titulo || ""}`.trim();
    linhas.push(["Itens", refs.map(rotuloDoRef).join(", ") || "—"]);
    if (dadosCaso.situacao) linhas.push(["Situação", legivel(dadosCaso.situacao)]);
    if (dadosCaso.estado_final) linhas.push(["Estado final", dadosCaso.estado_final]);
  } else if (filtro.modo === "pessoa") {
    const pessoa = (linha.elenco || []).find((p) => p.chave === filtro.valor) || {};
    const casos = [...new Set(proprias.map((b) => b.caso).filter(Boolean))].sort();
    titulo = pessoa.nome || filtro.valor;
    if (pessoa.cargo) linhas.push(["Cargo", pessoa.cargo]);
    linhas.push(["Casos", casos.join(", ") || "—"]);
    linhas.push(["Recebeu (pastas e documentos)", String(proprias.filter((b) => b.ator !== filtro.valor).length)]);
  }
  linhas.push(["Período", periodo]);
  linhas.push(["Ações", `${acoes.length}` + (falhas ? ` (${falhas} com falha)` : "")]);
  return { titulo, linhas, trajeto: trajetoCompleto };
}
