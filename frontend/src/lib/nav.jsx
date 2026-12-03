// Il sito è un'unica app React con due "aree":
//   - pagine aziendali alla radice del dominio (/, /smusso, /chi-siamo, …)
//   - negozio sotto /store (/store/prodotti, /store/checkout, …)
// Ogni area ha il suo router; per passare da un'area all'altra si fa un
// normale caricamento di pagina (<a href>), così gli indirizzi restano puliti.
//
// - `Link` / `useNavigate`  → percorsi DEL NEGOZIO (es. "/prodotti"), validi ovunque.
// - `SiteLink` / `useSiteNavigate` → percorsi DEL SITO AZIENDALE (es. "/chi-siamo").
import { SITE_PREFIX } from "@/lib/seo.mjs";
import { Link as RouterLink, useNavigate as useRouterNavigate } from "react-router-dom";

export const STORE_BASE = "/store";
export const IN_STORE = typeof window !== "undefined" && /^\/store(\/|$)/.test(window.location.pathname);

export const siteHref = (to) => SITE_PREFIX + to;
export const storeHref = (to) => STORE_BASE + (to === "/" ? "" : to);

export function Link({ to, children, ...rest }) {
  if (IN_STORE) return <RouterLink to={to} {...rest}>{children}</RouterLink>;
  return <a href={storeHref(to)} {...rest}>{children}</a>;
}

export function SiteLink({ to, children, ...rest }) {
  if (!IN_STORE) return <RouterLink to={to} {...rest}>{children}</RouterLink>;
  return <a href={siteHref(to)} {...rest}>{children}</a>;
}

export function useNavigate() {
  const navigate = useRouterNavigate();
  return (to, opts) => {
    if (IN_STORE || typeof to === "number") return navigate(to, opts);
    window.location.assign(storeHref(to));
  };
}

export function useSiteNavigate() {
  const navigate = useRouterNavigate();
  return (to, opts) => {
    if (!IN_STORE || typeof to === "number") return navigate(to, opts);
    window.location.assign(siteHref(to));
  };
}
