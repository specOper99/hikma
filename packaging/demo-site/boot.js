/* Hikma demo in the browser: start the service worker that answers for a server, then open the dashboard. */
(async () => {
  const say = (t) => { document.getElementById("say").textContent = t; };
  if (!("serviceWorker" in navigator)) {
    return say("This browser cannot run the demo here (no service workers, as in some private windows). Install Hikma and run “hikma demo” instead.");
  }
  try {
    await navigator.serviceWorker.register("sw.js");
    await navigator.serviceWorker.ready;
    const go = () => location.replace("app.html" + location.hash);
    if (navigator.serviceWorker.controller) go();
    else navigator.serviceWorker.addEventListener("controllerchange", go);
  } catch (e) {
    say("The demo could not start: " + e.message);
  }
})();
