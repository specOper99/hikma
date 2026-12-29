/* Hikma dashboard · actions.js */
import { GB, liveModel, mname, modeConfirm, modesFor, pagesFor, theme } from "./lib.js";

/* ---------------- every action, for the command palette and pins ---------------- */
export function buildActions(S, ui) {
  const A = [];
  const add = (a) => A.push(a);
  for (const [id, label, icon, desc] of modesFor(S))
    add({ id: "mode:" + id, group: "Modes", icon, title: `${label} mode`, hint: desc, on: S.mode === id,
          run: () => id === "video" ? ui.videoMode() : ui.act("mode", "mode", { mode: id }, modeConfirm(S, id)) });
  for (const x of S.models || []) {
    const loaded = x.status !== "unloaded";
    const other = liveModel(S);
    add({ id: "model:" + x.id, group: "Chat models", icon: "bot", title: `${loaded ? "Unload" : "Load"} ${mname(x)}`,
          hint: [x.id, x.quant, GB(x.size || 0)].filter(Boolean).join(" · "), on: loaded, short: mname(x),
          run: () => ui.act("model:" + x.id, "model", { model: x.id, action: loaded ? "unload" : "load" },
            !loaded && other ? { title: `Load ${mname(x)}?`, text: `This unloads ${mname(other)}. Loading takes up to a minute.`, yes: "Load" } : null) });
  }
  for (const v of S.services) {
    const running = v.active === "active" || v.active === "activating";
    add({ id: "svc:" + v.name, group: "Services", icon: running ? "circle-stop" : "play", title: `${running ? "Stop" : "Start"} ${v.label}`, on: running,
      short: v.label,
          run: () => ui.act("svc:" + v.name, "service", { name: v.name, action: running ? "stop" : "start" },
            running && v.name !== "comfy-idle" ? { title: `Stop ${v.label}?`, text: "It stays off until you start it again.", yes: "Stop", danger: true }
              : null) });
    if (running && v.name !== "comfy-idle")
      add({ id: "restart:" + v.name, group: "Services", icon: "rotate-cw", title: `Restart ${v.label}`, run: () => ui.act("svc:" + v.name, "service",
        { name: v.name, action: "restart" }) });
    add({ id: "logs:" + v.name, group: "Logs", icon: "file-text", title: `${v.label} logs`, run: () => ui.openLogs(v.name) });
    if (v.url && running) add({ id: "open:" + v.name, group: "Open", icon: "external-link", title: `Open ${v.label}`,
      run: () => window.open(v.url, "_blank", "noopener") });
  }
  const cj = S.comfy_jobs;
  const runningJob = cj?.jobs?.find(j => j.state === "running");
  if (runningJob) add({ id: "comfy-stop", group: "Image & video", icon: "octagon-x", title: "Stop the running ComfyUI job", hint: runningJob.models[0] || "",
    run: () => ui.act("comfy-cancel", "comfy-cancel", { id: runningJob.id },
      { title: "Stop the running job?", text: "ComfyUI stops after the current step. The partial result is not saved.", yes: "Stop job", danger: true }) });
  if (cj?.jobs?.some(j => j.state === "queued")) add({ id: "comfy-clear", group: "Image & video", icon: "eraser", title: "Clear the ComfyUI queue",
    run: () => ui.act("comfy-clear", "comfy-clear", {}) });
  if (cj?.done?.[0]) add({ id: "comfy-rerun-last", group: "Image & video", icon: "repeat", title: "Run the last ComfyUI job again (new seed)",
    hint: cj.done[0].models[0] || "", run: () => ui.act("comfy-rerun", "comfy-rerun", { id: cj.done[0].id, new_seed: true }) });
  for (const x of S.models || []) if (S.settings && S.settings.default_model !== x.id)
    add({ id: "default:" + x.id, group: "Chat models", icon: "star", title: `Chat mode loads ${mname(x)}`, hint: x.id, data: true,
      run: () => ui.act("settings", "settings", { default_model: x.id }) });
  add({ id: "page:models", group: "Pages", icon: "package", title: "Models: install, download, remove", short: true, run: () => {
    location.hash = "#models";
  } });
  add({ id: "page:system", group: "Pages", icon: "server", title: "System: updates, restart, clean up", short: true, run: () => {
    location.hash = "#system";
  } });
  add({ id: "page:overview", group: "Pages", icon: "layout-dashboard", title: "Overview", short: true, run: () => {
    history.pushState(null, "", location.pathname); dispatchEvent(new HashChangeEvent("hashchange"));
  } });
  for (const [v, t, ic] of pagesFor(S).slice(1)) if (!["system", "models"].includes(v))
    add({ id: "page:" + v, group: "Pages", icon: ic, title: t, short: true, run: () => { location.hash = "#" + v; } });
  add({ id: "updates-check", group: "System", icon: "refresh-cw", title: "Check for system updates", run: () => ui.act("upd-check", "updates-check", {}) });
  add({ id: "comfy-free", group: "Image & video", icon: "zap", title: "Free ComfyUI memory", disabled: !S.comfy.up || S.comfy.running > 0,
        hint: S.comfy.running ? "wait for the job" : "", run: () => ui.act("comfyfree", "comfy-free", {}) });
  for (const p of ["performance", "balanced", "power-saver"])
    add({ id: "power:" + p, group: "Power", icon: "flame", title: `Power profile: ${p}`, on: S.machine.power_profile === p,
          run: () => ui.act("power", "power", { profile: p }) });
  for (const sh of S.shares.filter(s => !s.locked))
    add({ id: "share:" + sh.name, group: "Sharing", icon: "share-2", title: `${sh.on ? "Stop sharing" : "Share"} ${sh.label}`, on: sh.on, short: sh.label,
          run: () => ui.act("share:" + sh.name, "share", { name: sh.name, on: !sh.on }) });
  add({ id: "ssh", group: "Sharing", icon: "terminal", title: `Turn Tailscale SSH ${S.ssh ? "off" : "on"}`, on: S.ssh,
    run: () => ui.act("ssh", "ssh", { on: !S.ssh }) });
  if (S.notify) add({ id: "notify-test", group: "Phone alerts", icon: "bell", title: "Send a test alert to my phone",
    run: () => ui.act("notify-test", "notify-test", {}) });
  add({ id: "ui:settings", group: "Dashboard", icon: "sliders-horizontal", title: "Customize dashboard", run: () => ui.setSheet(true) });
  add({ id: "ui:scheme", group: "Dashboard", icon: "sun-moon", title: "Switch theme (light or dark)", run: () => ui.toggleScheme() });
  add({ id: "ui:view", group: "Dashboard", icon: "layout-grid", title: ui.view === "simple" ? "Show all pages" : "Show only the simple pages",
    run: () => ui.setPref({ view: ui.view === "simple" ? "full" : "simple" }) });
  add({ id: "guide", group: "Pages", icon: "file-text", title: "Read the guides", run: () => window.open("guide.html", "_blank", "noopener") });
  const now = document.documentElement.dataset;
  for (const [l, name] of Object.entries(theme.LOOKS))
    add({ id: "ui:look:" + l, group: "Dashboard", icon: "palette", title: `Look: ${name}`, on: now.look === l,
          run: () => ui.setPref({ look: l, night: null }) });
  add({ id: "ui:scheme-auto", group: "Dashboard", icon: "sun-moon", title: "Light or dark as the device", run: () => ui.setPref({ scheme: "auto" }) });
  add({ id: "ui:contrast", group: "Dashboard", icon: "sun-moon", title: now.contrast === "high" ? "Normal contrast" : "High contrast",
    on: now.contrast === "high",
        run: () => ui.setPref({ contrast: document.documentElement.dataset.contrast === "high" ? "normal" : "high" }) });
  const size = () => Math.round((parseFloat(document.documentElement.style.getPropertyValue("--size")) || 1) * 100), at = theme.SIZES.indexOf(size());
  add({ id: "ui:larger", group: "Dashboard", icon: "plus", title: "Larger text", disabled: at === theme.SIZES.length - 1,
    run: () => ui.setPref({ size: theme.SIZES[theme.SIZES.indexOf(size()) + 1] || 125 }) });
  add({ id: "ui:smaller", group: "Dashboard", icon: "minus", title: "Smaller text", disabled: at === 0,
    run: () => ui.setPref({ size: theme.SIZES[theme.SIZES.indexOf(size()) - 1] || 90 }) });
  return A;
}
