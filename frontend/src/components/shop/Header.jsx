import { useLocation, useSearchParams } from "react-router-dom";
import { ShoppingBag, User, Menu, X, Search, Beaker } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, SiteLink, useNavigate, IN_STORE } from "@/lib/nav";
import { useCart } from "@/context/CartContext";
import { useSamples } from "@/context/SamplesContext";
import { useAuth } from "@/context/AuthContext";

// Menu unico per sito aziendale e negozio. `area` dice dove vive la pagina.
export const NAV_ITEMS = [
  { label: "Home", area: "site", to: "/" },
  { label: "Shop", area: "store", to: "/prodotti", match: (p) => p === "/prodotti" || p.startsWith("/prodotto/") },
  { label: "Smusso", area: "site", to: "/smusso" },
  { label: "Battiscopa", area: "site", to: "/battiscopa" },
  { label: "Moon Spots", area: "site", to: "/moon-spots" },
  { label: "Chi siamo", area: "site", to: "/chi-siamo" },
  { label: "Contatti", area: "site", to: "/contatti" },
];

const isActive = (item, pathname) => {
  const here = IN_STORE ? "store" : "site";
  if (item.area !== here) return false;
  const p = pathname.replace(/\/+$/, "") || "/";
  return item.match ? item.match(p) : p === item.to;
};

const NavAnchor = ({ item, className, onClick, active }) => {
  const Cmp = item.area === "store" ? Link : SiteLink;
  return (
    <Cmp
      to={item.to}
      onClick={onClick}
      aria-current={active ? "page" : undefined}
      data-testid={`nav-${item.label.toLowerCase().replace(/\s+/g, "-")}`}
      className={className}
    >
      {item.label}
    </Cmp>
  );
};

export const Header = () => {
  const { count, setOpen } = useCart();
  const { count: sampleCount } = useSamples();
  const { user } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [params] = useSearchParams();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [q, setQ] = useState("");
  const mobileSearchRef = useRef(null);
  const urlSearch = IN_STORE && pathname === "/prodotti" ? params.get("search") || "" : "";

  // Allinea il campo alla ricerca attiva nel catalogo (es. dopo "Cancella").
  useEffect(() => { setQ(urlSearch); }, [urlSearch]);
  useEffect(() => { if (searchOpen) mobileSearchRef.current?.focus(); }, [searchOpen]);
  useEffect(() => { setMobileOpen(false); }, [pathname]);

  const submitSearch = (e) => {
    e.preventDefault();
    const term = q.trim();
    navigate(term ? `/prodotti?search=${encodeURIComponent(term)}` : "/prodotti");
    setMobileOpen(false);
    setSearchOpen(false);
    e.currentTarget.querySelector("input")?.blur();
  };

  return (
    <header
      data-testid="header-nav-bar"
      className="sticky top-0 z-50 backdrop-blur-md bg-white/90 border-b border-[#E4E4E4]"
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex items-center justify-between h-20 gap-4">
          <SiteLink to="/" data-testid="brand-logo" className="flex items-center shrink-0">
            <img
              src={`${process.env.PUBLIC_URL}/img/site/logo-blu.png`}
              alt="Ceramica Incontro"
              className="h-12 sm:h-14 w-auto object-contain"
            />
          </SiteLink>

          <nav aria-label="Principale" className="hidden lg:flex items-center gap-6 xl:gap-8 whitespace-nowrap">
            {NAV_ITEMS.map((item) => {
              const active = isActive(item, pathname);
              return (
                <NavAnchor
                  key={item.label}
                  item={item}
                  active={active}
                  className={`text-[15px] py-1.5 border-b-2 transition-colors ${
                    active
                      ? "font-bold text-[#2E3192] border-[#2E3192]"
                      : "font-normal text-[#101213] border-transparent hover:text-[#2E3192]"
                  }`}
                />
              );
            })}
          </nav>

          <div className="flex items-center gap-0.5 sm:gap-2">
            <button
              type="button"
              data-testid="mobile-search-toggle"
              onClick={() => { setSearchOpen((v) => !v); setMobileOpen(false); }}
              className="md:hidden p-2.5 rounded-full hover:bg-[#F4F4F4] transition-colors"
              aria-label={searchOpen ? "Chiudi ricerca" : "Cerca prodotti"}
              aria-expanded={searchOpen}
              aria-controls="mobile-search-panel"
            >
              {searchOpen ? <X className="w-5 h-5 text-[#101213]" /> : <Search className="w-5 h-5 text-[#101213]" />}
            </button>
            <button
              data-testid="samples-trigger"
              onClick={() => navigate("/campioni")}
              className="relative p-2.5 rounded-full hover:bg-[#F4F4F4] transition-colors"
              aria-label="Campioni"
            >
              <Beaker className="w-5 h-5 text-[#101213]" />
              {sampleCount > 0 && (
                <span
                  data-testid="samples-count-badge"
                  className="absolute -top-0.5 -right-0.5 bg-[#2E3192] text-white text-[0.65rem] font-semibold w-5 h-5 rounded-full flex items-center justify-center"
                >
                  {sampleCount}
                </span>
              )}
            </button>
            <form onSubmit={submitSearch} className="hidden xl:flex items-center relative">
              <Search aria-hidden="true" className="w-4 h-4 absolute left-3 text-[#777777]" />
              <input
                data-testid="search-input"
                type="search"
                enterKeyHint="search"
                value={q}
                onChange={(e) => setQ(e.target.value)}
                aria-label="Cerca per nome o codice prodotto" placeholder="Nome o codice..."
                className="pl-9 pr-3 py-2 w-36 bg-white border border-[#E4E4E4] rounded-full text-sm focus:outline-none focus:w-48 transition-all"
              />
            </form>
            <button
              data-testid="user-account-trigger"
              onClick={() => navigate(user ? "/account" : "/login")}
              className="p-2.5 rounded-full hover:bg-[#F4F4F4] transition-colors"
              aria-label="Account"
            >
              <User className="w-5 h-5 text-[#101213]" />
            </button>
            <button
              data-testid="cart-drawer-trigger"
              onClick={() => setOpen(true)}
              className="relative p-2.5 rounded-full hover:bg-[#F4F4F4] transition-colors"
              aria-label="Carrello"
            >
              <ShoppingBag className="w-5 h-5 text-[#101213]" />
              {count > 0 && (
                <span
                  data-testid="cart-count-badge"
                  className="absolute -top-0.5 -right-0.5 bg-[#2E3192] text-white text-[0.65rem] font-semibold w-5 h-5 rounded-full flex items-center justify-center"
                >
                  {count}
                </span>
              )}
            </button>
            <button
              className="lg:hidden p-2.5"
              onClick={() => { setMobileOpen((v) => !v); setSearchOpen(false); }}
              aria-label="Menu"
              aria-expanded={mobileOpen}
              data-testid="mobile-menu-toggle"
            >
              {mobileOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
            </button>
          </div>
        </div>
      </div>

      {searchOpen && (
        <div id="mobile-search-panel" data-testid="mobile-search-panel" className="md:hidden border-t border-[#E4E4E4] bg-white px-4 py-3">
          <form onSubmit={submitSearch} className="flex items-center relative">
            <label htmlFor="mobile-search-input" className="sr-only">Cerca per nome o codice prodotto</label>
            <Search aria-hidden="true" className="w-4 h-4 absolute left-3 text-[#777777]" />
            <input
              id="mobile-search-input"
              aria-label="Cerca per nome o codice prodotto"
              ref={mobileSearchRef}
              data-testid="mobile-search-input"
              type="search"
              enterKeyHint="search"
              autoComplete="off"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Nome o codice, es. 33P522"
              className="pl-9 pr-24 py-2.5 w-full bg-white border border-[#E4E4E4] rounded-full text-base focus:outline-none focus:border-[#2E3192]"
            />
            <button
              type="submit"
              data-testid="mobile-search-submit"
              className="absolute right-1 bg-[#2E3192] hover:bg-[#23266F] text-white text-sm font-semibold rounded-full px-4 py-1.5 transition-colors"
            >
              Cerca
            </button>
          </form>
        </div>
      )}

      {mobileOpen && (
        <div className="lg:hidden border-t border-[#E4E4E4] bg-white px-4 py-5 space-y-1">
          <form onSubmit={submitSearch} className="flex items-center relative mb-3">
            <Search aria-hidden="true" className="w-4 h-4 absolute left-3 text-[#777777]" />
            <input
              type="search"
              enterKeyHint="search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              aria-label="Cerca per nome o codice prodotto" placeholder="Nome o codice..."
              className="pl-9 pr-3 py-2.5 w-full bg-white border border-[#E4E4E4] rounded-full text-sm focus:outline-none"
            />
          </form>
          {NAV_ITEMS.map((item) => {
            const active = isActive(item, pathname);
            return (
              <NavAnchor
                key={item.label}
                item={item}
                active={active}
                onClick={() => setMobileOpen(false)}
                className={`block py-2 ${active ? "font-bold text-[#2E3192]" : "text-[#101213]"}`}
              />
            );
          })}
          <div className="border-t border-[#E4E4E4] my-2" />
          <Link to="/campioni" onClick={() => setMobileOpen(false)} className="block py-2 text-[#101213]">Campioni</Link>
          <Link to="/preventivo-progetto" onClick={() => setMobileOpen(false)} className="block py-2 text-[#2E3192] font-medium">Preventivi Progetto</Link>
          <Link to="/faq" onClick={() => setMobileOpen(false)} data-testid="mobile-nav-faq-link" className="block py-2 text-[#101213]">Domande frequenti</Link>
        </div>
      )}
    </header>
  );
};
