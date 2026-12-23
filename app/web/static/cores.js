"use strict";

// Cor de cada categoria na interface. Para mudar, edite `cor` em config/taxonomia.yaml.
// Categorias sem `cor` usam esta paleta, na ordem em que aparecem.
const PALETA = ["#e038f7", "#7939f7", "#39f758", "#98f739", "#ff9f1c", "#1cc8ff"];

/** Texto claro ou escuro, o que tiver mais contraste com o fundo (WCAG). */
function corDoTexto(hex) {
  const [r, g, b] = [1, 3, 5].map(i => {
    const v = parseInt(hex.slice(i, i + 2), 16) / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  const lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  return 1.05 / (lum + 0.05) >= (lum + 0.05) / 0.06 ? "#ffffff" : "#1b1424";
}

function aplicarCores(config) {
  const estilo = document.createElement("style");
  estilo.textContent = Object.entries(config).map(([cat, c], i) => {
    const cor = c.cor || PALETA[i % PALETA.length];
    return `[data-cat="${cat}"], .dest-${cat} { --cat: ${cor}; --cat-texto: ${corDoTexto(cor)}; }`;
  }).join("\n");
  document.head.append(estilo);
}
