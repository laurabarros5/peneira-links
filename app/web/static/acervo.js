"use strict";

// Acervo: só consulta. Lê a planilha a cada carregamento (ela é a fonte da verdade).
// Todo texto vindo da planilha entra via textContent (nunca innerHTML).

// As categorias (nomes, cores e colunas) vêm de config/taxonomia.yaml, via /api/config.
// O card se adapta às colunas de cada uma: datas, resumo em inglês, campos personalizados…
let CONFIG = {};
const temCampo = (cat, campo) => CONFIG[cat].colunas.some(c => c.campo === campo);
const CAMPOS_PADRAO = new Set(["url_post", "link_principal", "fonte_original", "links_relacionados", "titulo_resumo",
  "descricao_pt", "descricao_en", "data_publicacao", "nome_evento", "data_evento", "deadline", "tags"]);

let DADOS = null;
let catAtual = lerPreferencia();
let busca = "";
let tagsFiltro = new Set();

// ------------------------------------------------------------ utilidades

function h(tag, attrs = {}, ...filhos) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const f of filhos.flat()) {
    if (f === null || f === undefined || f === false || f === "") continue;
    el.append(f instanceof Node ? f : document.createTextNode(String(f)));
  }
  return el;
}

async function api(caminho) {
  let r;
  try { r = await fetch(caminho); }
  catch { throw new Error("O acervo está desligado. Abra o abrir_triagem.bat e recarregue a página."); }
  const dados = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(dados.detail || `Erro ${r.status}`);
  return dados;
}

function toast(msg, erro = false) {
  const t = h("div", { class: "toast" + (erro ? " erro" : "") }, msg);
  document.getElementById("toasts").append(t);
  setTimeout(() => t.remove(), erro ? 7000 : 3500);
}

function lerPreferencia() {
  try { return localStorage.getItem("acervo-aba"); } catch { return null; }
}
function salvarPreferencia(cat) {
  try { localStorage.setItem("acervo-aba", cat); } catch { /* navegação privada */ }
}

const semAcento = (s) => (s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const tagsDe = (linha) => (linha.campos.tags || "").split(",").map(t => t.trim()).filter(Boolean);
const primeiraFrase = (t, max = 110) => {
  const f = (t || "").split(/(?<=[.!?])\s/)[0];
  return f.length > max ? f.slice(0, max - 1) + "…" : f;
};
function host(url) {
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url; }
}
function linkSeguro(url) {
  // só http(s): um texto da planilha nunca vira "javascript:" clicável
  return /^https?:\/\//i.test(url || "") ? url : null;
}

// ------------------------------------------------------------ títulos e datas

function titulo(c) {
  return c.titulo_resumo || c.nome_evento || host(c.link_principal || "") ||
         primeiraFrase(c.descricao_pt) || host(c.url_post || "") || "(sem título)";
}

function parseData(s) {
  const m = /(\d{4})-(\d{2})-(\d{2})/.exec(s || "");
  return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null;
}

function prazo(deadline) {
  const d = parseData(deadline);
  if (!d) return deadline ? { texto: `⏳ ${deadline}`, classe: "" } : null;
  const hoje = new Date(); hoje.setHours(0, 0, 0, 0);
  const dias = Math.round((d - hoje) / 86400000);
  if (dias < 0) return { texto: `⏳ encerrado (${deadline})`, classe: "passado" };
  if (dias === 0) return { texto: "⏳ prazo é hoje!", classe: "urgente" };
  if (dias <= 14) return { texto: `⏳ faltam ${dias} dia(s)`, classe: "urgente" };
  return { texto: `⏳ inscrições até ${deadline}`, classe: "" };
}

// ------------------------------------------------------------ abas

function desenharAbas() {
  const nav = document.getElementById("cats");
  nav.replaceChildren(...Object.keys(CONFIG).map(cat => {
    const n = DADOS ? DADOS.categorias[cat].linhas.length : "…";
    return h("button", {
      type: "button", role: "tab", class: `dest dest-${cat}`, "aria-pressed": String(cat === catAtual),
      "aria-selected": String(cat === catAtual),
      onclick: () => { catAtual = cat; salvarPreferencia(cat); tagsFiltro.clear(); desenhar(); },
    }, CONFIG[cat].nome, h("span", { class: "n" }, n));
  }));
}

function desenharFiltroTags(linhas) {
  const todas = new Map();
  for (const l of linhas) for (const t of tagsDe(l)) todas.set(t, (todas.get(t) || 0) + 1);
  const box = document.getElementById("filtro-tags");
  box.replaceChildren(...[...todas.entries()].sort((a, b) => b[1] - a[1]).map(([t, n]) =>
    h("button", {
      type: "button", class: "chip", "aria-pressed": String(tagsFiltro.has(t)),
      onclick: () => { tagsFiltro.has(t) ? tagsFiltro.delete(t) : tagsFiltro.add(t); desenhar(); },
    }, `${t} · ${n}`)
  ));
}

// ------------------------------------------------------------ cards

function card(cat, l) {
  const c = l.campos;
  const principal = linkSeguro(c.link_principal || c.url_post);
  const fonte = linkSeguro(c.fonte_original);
  const relacionados = (c.links_relacionados || "").split(/\s+/).map(linkSeguro).filter(Boolean);
  const p = prazo(c.deadline);
  // campos personalizados da taxonomia + colunas que só existem na planilha
  const extras = [
    ...CONFIG[cat].colunas.filter(k => !CAMPOS_PADRAO.has(k.campo) && c[k.campo]).map(k => [k.coluna, c[k.campo]]),
    ...Object.entries(l.extras),
  ];

  return h("article", { class: "mini", "data-cat": cat },
    l.miniatura && h("img", { class: "mini-img", src: l.miniatura, alt: "", loading: "lazy",
                              onerror: (e) => e.target.remove() }),
    h("div", { class: "mini-corpo" },
      h("h3", { class: "mini-titulo" }, principal
        ? h("a", { href: principal, target: "_blank", rel: "noopener noreferrer" }, titulo(c))
        : titulo(c)),
      (c.data_evento || p) && h("div", { class: "mini-datas" },
        c.data_evento && h("span", {}, `📅 ${c.data_evento}`),
        p && h("span", { class: `prazo ${p.classe}` }, p.texto)),
      c.data_publicacao && h("div", { class: "mini-meta" }, `publicado ${c.data_publicacao}`),
      c.descricao_pt && h("p", { class: "mini-desc" }, c.descricao_pt),
      c.descricao_en && h("details", {}, h("summary", {}, "English"), h("p", { class: "mini-desc" }, c.descricao_en)),
      tagsDe(l).length > 0 && h("div", { class: "mini-tags" }, tagsDe(l).map(t => h("span", { class: "tag" }, t))),
      extras.length > 0 && h("dl", { class: "mini-extras" },
        extras.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
      h("div", { class: "mini-links" },
        principal && h("a", { href: principal, target: "_blank", rel: "noopener noreferrer" },
          c.link_principal ? "abrir site ↗" : "abrir post ↗"),
        fonte && fonte !== principal && h("a", { href: fonte, target: "_blank", rel: "noopener noreferrer" }, "fonte ↗"),
        relacionados.length > 0 && h("details", { class: "rel" },
          h("summary", {}, `${relacionados.length} link(s) relacionado(s)`),
          h("ul", {}, relacionados.map(u => h("li", {}, h("a", { href: u, target: "_blank", rel: "noopener noreferrer" }, host(u)))))),
        h("a", { class: "planilha", href: l.planilha_url, target: "_blank", rel: "noopener noreferrer",
                 title: "Abrir esta linha na planilha para editar" }, `linha ${l.linha} na planilha ↗`),
      ),
    ),
  );
}

// ------------------------------------------------------------ desenhar

function ordenar(cat, linhas) {
  const copia = [...linhas].reverse(); // mais recentes (fim da planilha) primeiro
  if (!temCampo(cat, "deadline")) return copia;
  // com prazo: prazos futuros primeiro (mais próximo no topo), depois sem prazo, depois encerrados
  const hoje = new Date(); hoje.setHours(0, 0, 0, 0);
  const chave = (l) => {
    const d = parseData(l.campos.deadline);
    if (!d) return [1, 0];
    return d >= hoje ? [0, d.getTime()] : [2, -d.getTime()];
  };
  return copia.sort((a, b) => { const x = chave(a), y = chave(b); return x[0] - y[0] || x[1] - y[1]; });
}

function desenhar() {
  desenharAbas();
  const grade = document.getElementById("grade");
  grade.dataset.cat = catAtual;
  if (!DADOS) return;
  const todas = DADOS.categorias[catAtual].linhas;
  desenharFiltroTags(todas);

  const termo = semAcento(busca.trim());
  const visiveis = ordenar(catAtual, todas).filter(l => {
    if (tagsFiltro.size && ![...tagsFiltro].every(t => tagsDe(l).includes(t))) return false;
    if (!termo) return true;
    const texto = semAcento([...Object.values(l.campos), ...Object.values(l.extras)].join(" "));
    return texto.includes(termo);
  });

  if (!todas.length) {
    grade.replaceChildren(h("p", { class: "vazio" }, `A aba “${DADOS.categorias[catAtual].aba}” ainda está vazia na planilha.`));
  } else if (!visiveis.length) {
    grade.replaceChildren(h("p", { class: "vazio" }, "Nada encontrado com esses filtros."));
  } else {
    grade.replaceChildren(...visiveis.map(l => card(catAtual, l)));
  }
}

async function carregar() {
  const btn = document.getElementById("btn-recarregar");
  const lido = document.getElementById("lido");
  btn.disabled = true;
  lido.textContent = "lendo a planilha…";
  try {
    DADOS = await api("/api/acervo");
    lido.textContent = `planilha lida às ${new Date(DADOS.lido_em).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`;
  } catch (e) {
    lido.textContent = "";
    toast(e.message, true);
  } finally {
    btn.disabled = false;
  }
  desenhar();
}

document.getElementById("btn-recarregar").addEventListener("click", carregar);
document.getElementById("busca").addEventListener("input", (e) => { busca = e.target.value; desenhar(); });

(async () => {
  try {
    CONFIG = await api("/api/config");
    aplicarCores(CONFIG);
    if (!CONFIG[catAtual]) catAtual = Object.keys(CONFIG)[0];
    desenharAbas();
    await carregar();
  } catch (e) { toast(e.message, true); }
})();
