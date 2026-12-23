"use strict";

// Todo texto vindo dos posts entra via textContent (nunca innerHTML).

const STATUS = [
  ["para_avaliacao", "Para avaliação"],
  ["novo", "Na fila"],
  ["erro", "Com erro"],
  ["aprovado", "Aprovados"],
  ["descartado", "Descartados"],
];
// As categorias (nomes, cores, colunas e tags) vêm de config/taxonomia.yaml, via /api/config.
const CAMPOS_LONGOS = new Set(["descricao_pt", "descricao_en", "titulo_resumo", "links_relacionados"]);

let CONFIG = {};
let statusAtual = "para_avaliacao";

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
    if (f === null || f === undefined || f === false) continue;
    el.append(f instanceof Node ? f : document.createTextNode(String(f)));
  }
  return el;
}

async function api(metodo, caminho, corpo) {
  const opts = { method: metodo, headers: {} };
  if (corpo !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(corpo);
  }
  let r;
  try {
    r = await fetch(caminho, opts);
  } catch {
    throw new Error("A triagem está desligada. Abra o abrir_triagem.bat e recarregue esta página " +
                    "(suas edições ainda estão na tela; clique de novo depois).");
  }
  const dados = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(dados.detail || `Erro ${r.status}`);
  return dados;
}

function toast(msg, erro = false) {
  const t = h("div", { class: "toast" + (erro ? " erro" : "") }, msg);
  document.getElementById("toasts").append(t);
  setTimeout(() => t.remove(), erro ? 7000 : 3500);
}

function dataCurta(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

function debounce(fn, ms) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

// ------------------------------------------------------------ abas de status

async function carregarAbas() {
  const cont = await api("GET", "/api/contagem");
  const nav = document.getElementById("abas");
  nav.replaceChildren(...STATUS.map(([s, nome]) =>
    h("button", {
      class: "aba", role: "tab", "aria-selected": String(s === statusAtual),
      onclick: () => { statusAtual = s; carregar(); },
    }, nome, h("span", { class: "n" }, cont[s] || 0))
  ));
}

// ------------------------------------------------------------ lista

async function carregar() {
  await carregarAbas();
  const lista = document.getElementById("lista");
  const itens = await api("GET", `/api/itens?status=${statusAtual}`);
  if (!itens.length) {
    const msg = statusAtual === "para_avaliacao"
      ? "Nada para avaliar. Use “Buscar novos links” depois de compartilhar algo com o bot."
      : "Nenhum item aqui.";
    lista.replaceChildren(h("p", { class: "vazio" }, msg));
    return;
  }
  lista.replaceChildren(...itens.map(it =>
    statusAtual === "para_avaliacao" ? cardAvaliacao(it) : cardSimples(it)));
}

function cabecalho(it) {
  const ex = it.extraido || {};
  const src = it.miniatura || ex.imagem_url;
  const img = src
    ? h("img", { class: "thumb", src, alt: "", loading: "lazy", referrerpolicy: "no-referrer",
                 onerror: (e) => { e.target.remove(); } })
    : null;
  const meta = h("div", { class: "meta" },
    h("div", { class: "meta-linha" },
      h("span", { class: "id" }, `#${it.id}`),
      ex.plataforma && h("span", { class: "badge" }, ex.plataforma),
      ex.autor && h("span", {}, ex.autor),
      ex.data_publicacao && h("span", {}, `publicado ${ex.data_publicacao}`),
      h("span", {}, `recebido ${dataCurta(it.recebido_em)}`),
    ),
    h("a", { class: "url", href: it.url, target: "_blank", rel: "noopener noreferrer" }, "abrir post ↗"),
    it.motivo && h("div", { class: "motivo" }, it.motivo),
  );
  return h("div", { class: "cab" + (img ? "" : " sem-img") }, img, meta);
}

// Título do card: o campo que melhor resume o item, conforme a aba de destino.
function textoTitulo(categoria, campos, it) {
  const ex = it.extraido || {};
  const primeiraFrase = (t) => (t || "").split(/(?<=[.!?])\s/)[0].slice(0, 140);
  const tem = (campo) => CONFIG[categoria]?.colunas.some(c => c.campo === campo) && campos[campo];
  return tem("titulo_resumo") || tem("nome_evento") ||
         ex.titulo ||
         primeiraFrase(campos.descricao_pt) ||
         ex.autor || it.url;
}

function blocoAvisos(it) {
  if (!it.avisos?.length) return null;
  return h("ul", { class: "avisos" }, it.avisos.map(a => h("li", {}, a)));
}

function blocoBruto(it) {
  const ex = it.extraido || {};
  const texto = [ex.titulo, ex.texto].filter(Boolean).join("\n\n");
  return [
    texto && h("details", {}, h("summary", {}, "Conteúdo extraído do post"), h("pre", { class: "bruto" }, texto)),
    it.pesquisa && h("details", {}, h("summary", {}, "Pesquisa web"), h("pre", { class: "bruto" }, it.pesquisa)),
  ];
}

// ------------------------------------------------------------ card de avaliação

function cardAvaliacao(it) {
  const estado = { categoria: it.categoria, campos: { ...it.campos }, nota: it.nota };
  const card = h("article", { class: "card", "data-cat": it.categoria });
  const titulo = h("h2", { class: "titulo" });
  const camposBox = h("div", { class: "campos" });
  const destino = h("div", { class: "destino", role: "group", "aria-label": "Aba de destino" });
  const salvo = h("span", { class: "salvo" });

  const atualizarTitulo = () => {
    titulo.textContent = textoTitulo(estado.categoria, estado.campos, it);
    card.dataset.cat = estado.categoria;
  };

  const salvar = debounce(async () => {
    try {
      await api("PUT", `/api/itens/${it.id}`, estado);
      salvo.textContent = "rascunho salvo";
    } catch (e) { salvo.textContent = ""; toast(`#${it.id}: ${e.message}`, true); }
  }, 700);
  const mudou = () => { atualizarTitulo(); salvo.textContent = "salvando…"; salvar(); };

  function tagsAtuais() {
    return (estado.campos.tags || "").split(",").map(t => t.trim()).filter(Boolean);
  }

  function desenharDestino() {
    destino.replaceChildren(...Object.keys(CONFIG).map(cat =>
      h("button", {
        type: "button", class: `dest dest-${cat}`, "aria-pressed": String(cat === estado.categoria),
        onclick: () => {
          if (cat === estado.categoria) return;
          estado.categoria = cat;
          const permitidas = CONFIG[cat].tags;
          estado.campos.tags = tagsAtuais().filter(t => permitidas.includes(t)).join(", ");
          desenharDestino(); desenharCampos(); mudou();
        },
      }, CONFIG[cat].nome)
    ));
  }

  function campoTags(cfg) {
    const chips = h("div", { class: "chips" });
    const desenhar = () => {
      const marcadas = tagsAtuais();
      chips.replaceChildren(...cfg.tags.map(t =>
        h("button", {
          type: "button", class: "chip", "aria-pressed": String(marcadas.includes(t)),
          onclick: () => {
            let atual = tagsAtuais();
            if (atual.includes(t)) atual = atual.filter(x => x !== t);
            else atual = cfg.max_tags === 1 ? [t] : [...atual, t];
            estado.campos.tags = cfg.tags.filter(x => atual.includes(x)).join(", ");
            desenhar(); mudou();
          },
        }, t)
      ));
    };
    desenhar();
    return chips;
  }

  function desenharCampos() {
    const cfg = CONFIG[estado.categoria];
    camposBox.replaceChildren(...cfg.colunas.map(({ coluna, campo }) => {
      let controle;
      if (campo === "tags") {
        controle = campoTags(cfg);
      } else {
        const longo = CAMPOS_LONGOS.has(campo);
        controle = h(longo ? "textarea" : "input", {
          type: longo ? null : "text", rows: longo ? (campo.startsWith("descricao") ? 4 : 2) : null,
          oninput: (e) => { estado.campos[campo] = e.target.value; mudou(); },
        });
        controle.value = estado.campos[campo] || "";
      }
      return h("label", { class: "campo" }, h("span", {}, coluna), controle);
    }));
  }

  const nota = h("input", { type: "text", placeholder: "sem nota",
    oninput: (e) => { estado.nota = e.target.value; mudou(); } });
  nota.value = estado.nota || "";

  async function acao(nome, fn) {
    card.querySelectorAll(".acoes button").forEach(b => (b.disabled = true));
    try { await fn(); }
    catch (e) { toast(`#${it.id}: ${e.message}`, true); card.querySelectorAll(".acoes button").forEach(b => (b.disabled = false)); }
  }

  const btnAprovar = h("button", { class: "btn primario", onclick: () => acao("aprovar", async () => {
    const r = await api("POST", `/api/itens/${it.id}/aprovar`, estado);
    toast(r.ja_existia ? `#${it.id} já estava na aba “${r.aba}” — marcado como aprovado.`
                       : `#${it.id} enviado para “${r.aba}”${r.linha ? ` (linha ${r.linha})` : ""}.`);
    sair();
  }) }, "✓ Aprovar e enviar");

  const btnDescartar = h("button", { class: "btn perigo", onclick: () => acao("descartar", async () => {
    await api("POST", `/api/itens/${it.id}/descartar`, { confirmar: true });
    toast(`#${it.id} descartado.`); sair();
  }) }, "Descartar");

  const btnReprocessar = h("button", { class: "btn", title: "Lê e classifica de novo, usando a nota atual",
    onclick: () => acao("reprocessar", async () => {
      await api("POST", `/api/itens/${it.id}/reprocessar`, { nota: estado.nota });
      toast(`#${it.id} voltou para a fila. Clique em “Buscar novos links” para processar.`); sair();
    }) }, "↻ Reclassificar");

  function sair() {
    card.classList.add("saindo");
    setTimeout(() => { card.remove(); carregarAbas(); }, 220);
  }

  desenharDestino();
  desenharCampos();
  atualizarTitulo();
  card.append(...[
    titulo,
    cabecalho(it),
    h("div", { class: "campo" }, h("span", {}, "Aba de destino"), destino),
    blocoAvisos(it),
    h("label", { class: "campo" }, h("span", {}, "Sua nota"), nota),
    camposBox,
    ...blocoBruto(it),
    h("div", { class: "acoes" }, btnAprovar, btnDescartar, btnReprocessar, salvo),
  ].filter(Boolean));  // append() escreveria "null" na tela
  return card;
}

// ------------------------------------------------------------ card dos outros status

function cardSimples(it) {
  const acoes = [];
  if (it.status === "descartado") {
    acoes.push(h("button", { class: "btn", onclick: async (e) => {
      e.target.disabled = true;
      try { await api("POST", `/api/itens/${it.id}/restaurar`, { confirmar: true }); toast(`#${it.id} restaurado.`); carregar(); }
      catch (err) { toast(err.message, true); e.target.disabled = false; }
    } }, "Restaurar"));
  }
  if (it.status === "erro") {
    acoes.push(h("button", { class: "btn", onclick: async (e) => {
      e.target.disabled = true;
      try { await api("POST", `/api/itens/${it.id}/reprocessar`, { nota: it.nota }); toast(`#${it.id} voltou para a fila.`); carregar(); }
      catch (err) { toast(err.message, true); e.target.disabled = false; }
    } }, "↻ Tentar de novo"));
  }
  const aba = it.categoria && CONFIG[it.categoria] ? CONFIG[it.categoria].aba : null;
  return h("article", { class: "card", "data-cat": it.categoria },
    h("h2", { class: "titulo" }, textoTitulo(it.categoria, it.campos || {}, it)),
    cabecalho(it),
    it.erro && h("div", { class: "erro-box" }, it.erro),
    h("div", { class: "meta-linha" },
      aba && h("span", { class: `dest dest-${it.categoria}`, "aria-pressed": "true" }, aba),
      it.nota && h("span", {}, `📝 ${it.nota}`),
      it.exportado_em && h("span", {}, `enviado ${dataCurta(it.exportado_em)}`),
    ),
    acoes.length ? h("div", { class: "acoes" }, acoes) : null,
  );
}

// ------------------------------------------------------------ buscar novos links

async function acompanharAtualizacao() {
  const btn = document.getElementById("btn-atualizar");
  const etapa = document.getElementById("etapa");
  btn.disabled = true;
  while (true) {
    const s = await api("GET", "/api/atualizar");
    if (!s.rodando) {
      etapa.textContent = "";
      btn.disabled = false;
      if (s.erro) toast(`Falha ao atualizar: ${s.erro}`, true);
      else if (s.resultado) {
        const r = s.resultado;
        toast(`${r.capturados} mensagem(ns) do Telegram · ${r.classificados} classificado(s)` +
              (r.erros ? ` · ${r.erros} erro(s)` : ""), r.erros > 0);
        if (r.cota_esgotada) {
          toast(`O limite diário do Gemini acabou. ${r.na_fila} link(s) seguem em “Na fila” ` +
                "e serão classificados quando você buscar de novo (amanhã, se for o limite do dia).", true);
        }
      }
      carregar();
      return;
    }
    etapa.textContent = s.etapa;
    await new Promise(res => setTimeout(res, 2500));
  }
}

async function iniciarAtualizacao() {
  try { await api("POST", "/api/atualizar", { confirmar: true }); acompanharAtualizacao(); }
  catch (e) { toast(e.message, true); }
}
document.getElementById("btn-atualizar").addEventListener("click", iniciarAtualizacao);

// ------------------------------------------------------------ adicionar links à mão

const btnAdicionar = document.getElementById("btn-adicionar");
const painel = document.getElementById("painel-adicionar");
btnAdicionar.addEventListener("click", () => {
  painel.hidden = !painel.hidden;
  btnAdicionar.setAttribute("aria-expanded", String(!painel.hidden));
  if (!painel.hidden) document.getElementById("add-texto").focus();
});

document.getElementById("add-enviar").addEventListener("click", async (e) => {
  const texto = document.getElementById("add-texto");
  const nota = document.getElementById("add-nota");
  const resumo = document.getElementById("add-resumo");
  if (!texto.value.trim()) { texto.focus(); return; }
  e.target.disabled = true;
  resumo.textContent = "adicionando…";
  try {
    const r = await api("POST", "/api/adicionar", { texto: texto.value, nota: nota.value });
    const partes = [`${r.adicionados.length} adicionado(s)`];
    if (r.repetidos.length) partes.push(`${r.repetidos.length} já estava(m) na fila (#${r.repetidos.map(x => x.id).join(", #")})`);
    if (r.linhas_sem_link) partes.push(`${r.linhas_sem_link} linha(s) sem link ignorada(s)`);
    resumo.textContent = partes.join(" · ");
    toast(partes.join(" · "));
    if (r.adicionados.length) {
      texto.value = "";
      if (document.getElementById("add-classificar").checked) iniciarAtualizacao();
      else carregarAbas();
    }
  } catch (err) {
    resumo.textContent = "";
    toast(err.message, true);
  } finally {
    e.target.disabled = false;
  }
});

// ------------------------------------------------------------ início

(async () => {
  try {
    CONFIG = await api("GET", "/api/config");
    aplicarCores(CONFIG);
    await carregar();
    const s = await api("GET", "/api/atualizar");
    if (s.rodando) acompanharAtualizacao();
  } catch (e) {
    document.getElementById("lista").replaceChildren(h("p", { class: "vazio" }, `Erro ao carregar: ${e.message}`));
  }
})();
