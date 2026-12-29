/* Hikma dashboard · theme.js
   Puts the theme on the page before anything is drawn, so that no other theme flashes first. It is loaded in the head
   as a plain script for that reason (a module would run too late); the rest of the interface reads globalThis.hikmaTheme.
   What each setting may be is also written in prefs.py, which keeps the theme with a person's login. */
(() => {
  const DEFAULTS = { scheme: "auto", look: "instrument", night: null, accent: null, contrast: "auto", size: 100,
    density: "comfortable", corners: "look", motion: "auto", kinds: true, view: "full", keys: true };
  const LOOKS = { instrument: "Instrument", paper: "Paper", terminal: "Terminal" };
  const ACCENTS = ["#f5a524", "#b4f461", "#38d0e8", "#ff6b5b", "#b197fc", "#5b9cff"];
  const SIZES = [90, 100, 110, 125];
  const BEHIND = ["--bg", "--panel", "--panel2", "--inset"];  // what text may stand on

  /* ---- colour: contrast as WCAG 2.2 counts it, and lightness as the eye sees it (OKLab) ---- */
  const toLinear = (c) => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  const toShown = (c) => c <= 0.0031308 ? c * 12.92 : 1.055 * c ** (1 / 2.4) - 0.055;
  const parse = (hex) => {
    const h = hex.trim().slice(1), f = h.length === 3 ? [...h].map(x => x + x) : h.match(/../g);
    return f.slice(0, 3).map(x => toLinear(parseInt(x, 16) / 255));
  };
  const write = (rgb) => "#" + rgb.map(c => Math.round(toShown(Math.min(1, Math.max(0, c))) * 255).toString(16).padStart(2, "0")).join("");
  const light = ([r, g, b]) => 0.2126 * r + 0.7152 * g + 0.0722 * b;
  const ratio = (a, b) => { const [x, y] = [light(parse(a)), light(parse(b))].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const lab = ([r, g, b]) => {
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b), m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b),
      s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
    return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m
      - 0.808675766 * s];
  };
  const unlab = ([L, a, b]) => {
    const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3, m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3, s = (L - 0.0894841775 * a - 1.291485548 * b)
      ** 3;
    return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
      -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
  };
  /* The nearest colour of the same hue that has `want` to 1 on every colour of `behind`: lighter in the dark, darker in
     the light, and not touched when it passes already. Measured on the colour as it will be shown, after rounding. */
  function fit(colour, behind, want, dark) {
    const passes = (c) => behind.every(b => ratio(c, b) >= want);
    const [L, a, b] = lab(parse(colour)), end = dark ? 1 : 0;
    for (let i = 0; i <= 100; i++) {
      const t = i / 100, keep = 1 - t * t;  // near white or black a strong colour cannot be shown: let it pale on the way
      const c = i ? write(unlab([L + (end - L) * t, a * keep, b * keep])) : write(parse(colour));
      if (passes(c)) return c;
    }
    return dark ? "#ffffff" : "#000000";
  }

  /* ---- what the settings come to on this screen, now ---- */
  const asks = (query) => typeof matchMedia === "function" && matchMedia(query).matches;
  function resolve(p) {
    const t = { ...DEFAULTS, ...p };
    const dark = t.scheme === "dark" || (t.scheme === "auto" && asks("(prefers-color-scheme: dark)"));
    return { ...t, dark, shown: (dark && LOOKS[t.night] ? t.night : LOOKS[t.look] ? t.look : DEFAULTS.look),
      high: t.contrast === "high" || (t.contrast === "auto" && asks("(prefers-contrast: more)")) };
  }
  let last = { picked: null, shown: null, adjusted: false };
  function apply(p) {
    const r = document.documentElement, t = resolve(p), set = (name, on, value = "") => { if (on) r.dataset[name] = value; else delete r.dataset[name]; };
    r.dataset.look = t.shown; r.dataset.scheme = t.dark ? "dark" : "light"; r.dataset.density = t.density;
    set("contrast", t.high, "high"); set("motion", t.motion === "reduced", "reduced"); set("kinds", t.kinds === false, "off");
    set("corners", t.corners !== "look", t.corners);
    if (SIZES.includes(t.size) && t.size !== 100) r.style.setProperty("--size", String(t.size / 100)); else r.style.removeProperty("--size");
    r.style.removeProperty("--accent");
    const css = getComputedStyle(r), token = (n) => css.getPropertyValue(n).trim(), behind = BEHIND.map(token);
    if (!behind.every(Boolean)) return last;  // the styles have not arrived: the page calls again when it starts
    const wish = t.accent || token("--accent"), shown = fit(wish, behind, t.high ? 7 : 4.5, t.dark);
    if (shown !== token("--accent")) r.style.setProperty("--accent", shown);
    last = { picked: t.accent, shown, adjusted: !!t.accent && shown.toLowerCase() !== t.accent.toLowerCase() };
    const bar = document.querySelector('meta[name="theme-color"]'), icon = document.querySelector('link[rel="icon"]');
    if (bar) bar.content = token("--bg");
    if (icon) {  // the star in the tab wears the accent too
      const star = `<rect x='14.4' y='14.4' width='35.2' height='35.2' fill='${shown}'/>`, back = token("--panel");
      icon.href = "data:image/svg+xml,"
        + encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><rect width='64' height='64' rx='14' fill='${back}'/>${star}<g transform='rotate(45 32 32)'>${star}</g><circle cx='32' cy='32' r='9.6' fill='${back}'/><circle cx='32' cy='32' r='4' fill='${shown}'/></svg>`);
    }
    return last;
  }

  /* ---- where the settings come from: this browser, and the person's own theme that the server wrote into the page ---- */
  const only = (p) => Object.fromEntries(Object.keys(DEFAULTS).filter(k => p && p[k] !== undefined).map(k => [k, p[k]]));
  function kept() {
    try { return JSON.parse(localStorage.getItem("hikma.prefs") || localStorage.getItem("aictl.prefs") || "{}") || {}; } catch (e) { return {}; }
  }
  function fromPage() {
    try { return JSON.parse(document.documentElement.dataset.prefs || "null"); } catch (e) { return null; }
  }
  /* the theme to start with: the person's own on every device, unless this device was given one of its own */
  function first() {
    const here = kept(), mine = fromPage();
    return { ...DEFAULTS, ...only(here), ...(here.ownTheme ? {} : only(mine && mine.theme)) };
  }
  globalThis.hikmaTheme = { DEFAULTS, LOOKS, ACCENTS, SIZES, apply, resolve, fit, ratio, only, kept, fromPage, first, accent: () => last };
  if (typeof document !== "undefined") apply(first());
})();
