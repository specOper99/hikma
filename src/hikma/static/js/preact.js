/* Preact + htm are loaded as a classic script (vendor/preact-htm.js) and re-exported here. */
const P = window.htmPreact;
export const { render, useState, useEffect, useLayoutEffect, useRef, useMemo, useCallback, useErrorBoundary } = P;

/* translate="no" must reach the page as written: i18n.js leaves such text alone. Preact would set the element's
   `translate` property instead, where any text counts as true, "no" included, and the page would say translate="yes". */
const seen = new WeakSet();
function keep(v) {
  if (Array.isArray(v)) v.forEach(keep);
  else if (v && typeof v === "object" && v.props && !seen.has(v)) {
    seen.add(v);
    if (v.props.translate === "no") v.props.translate = false;
    else if (v.props.translate == null) delete v.props.translate;  // set to null, the property would mean "no" as well
    keep(v.props.children);
  }
  return v;
}
export const html = (...args) => keep(P.html(...args));
