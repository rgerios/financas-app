/* Animações de entrada (Web Animations API, sem dependências).
   Rodam só ao navegar ou trocar o recorte dos dados, não a cada pequena atualização. */
const Motion = {
  ease: "cubic-bezier(.2,.7,.2,1)",
  reduced: () => matchMedia("(prefers-reduced-motion: reduce)").matches,

  play(el, frames, duration, delay = 0) {
    // "backwards": segura o quadro inicial durante o atraso e não deixa estilo preso no fim
    el.animate(frames, { duration, delay, easing: Motion.ease, fill: "backwards" });
  },

  enter(view) {
    if (Motion.reduced()) return;
    const each = (selector, fn) => view.querySelectorAll(selector).forEach(fn);
    const step = (i, gap, max) => Math.min(i * gap, max);

    // blocos em cascata
    each(":scope > :not(.grid):not(.inst-grid), :scope > .grid > *, :scope > .inst-grid > *", (el, i) =>
      Motion.play(el, [{ opacity: 0, transform: "translateY(16px) scale(.985)" }, { opacity: 1, transform: "none" }], 520, step(i, 55, 550)));

    // barras horizontais crescem da esquerda
    each(".hrow .track i, .mbar .track i, .prog i", (el, i) => {
      el.style.transformOrigin = "left";
      Motion.play(el, [{ transform: "scaleX(0)" }, { transform: "scaleX(1)" }], 800, 200 + step(i, 30, 450));
    });

    // barras verticais sobem
    each(".chart rect.bar, .wd i", (el, i) => {
      el.style.transformOrigin = "bottom";
      el.style.transformBox = "fill-box";
      Motion.play(el, [{ transform: "scaleY(0)" }, { transform: "scaleY(1)" }], 700, 180 + step(i, 18, 600));
    });

    // linha do saldo é desenhada; os pontos aparecem em seguida
    each(".chart polyline", (el) => {
      const length = el.getTotalLength();
      Motion.play(el, [{ strokeDasharray: length, strokeDashoffset: length }, { strokeDasharray: length, strokeDashoffset: 0 }], 1300, 250);
    });
    each(".chart circle", (el, i) => Motion.play(el, [{ opacity: 0 }, { opacity: 1 }], 300, 400 + step(i, 20, 1100)));

    each(".donut svg", (el) => Motion.play(el, [{ opacity: 0, transform: "rotate(-90deg) scale(.8)" }, { opacity: 1, transform: "none" }], 900, 200));
    each(".insight, .cat-row", (el, i) => Motion.play(el, [{ opacity: 0, transform: "translateX(-10px)" }, { opacity: 1, transform: "none" }], 420, 220 + step(i, 45, 500)));
    each("tbody tr", (el, i) => { if (i < 20) Motion.play(el, [{ opacity: 0 }, { opacity: 1 }], 300, 150 + i * 25); });
  },
};
