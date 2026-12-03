import { Instagram } from "lucide-react";
import { COMPANY } from "@/lib/company";
import { Link, SiteLink } from "@/lib/nav";

const IG = [
  ["@ceramica_incontro", "https://www.instagram.com/ceramica_incontro/"],
  ["@fittile_", "https://www.instagram.com/fittile_/"],
];

export const Footer = () => (
  <footer className="bg-[#141618] text-[#C9CACB] mt-24">
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16">
      <div className="grid grid-cols-1 md:grid-cols-5 gap-10">
        <div className="md:col-span-2">
          <img
            src={`${process.env.PUBLIC_URL}/img/site/logo-bianco.png`}
            alt="Ceramica Incontro"
            className="w-48 h-auto mb-4"
          />
          <p className="text-sm max-w-sm leading-relaxed">
            Dal 1976 specializzati nell'esclusiva produzione di battiscopa e rivestimenti
            in ceramica. L'innovazione del battiscopa, made in Corato.
          </p>
          <ul className="mt-5 space-y-2 text-sm">
            {IG.map(([label, url]) => (
              <li key={url}>
                <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-2 hover:text-white transition-colors">
                  <Instagram className="w-4 h-4" aria-hidden="true" /> {label}
                </a>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <h4 className="eyebrow mb-4 !text-[#8E9093]">Prodotti</h4>
          <ul className="space-y-2 text-sm">
            <li><SiteLink to="/smusso" className="hover:text-white transition-colors">Smusso</SiteLink></li>
            <li><SiteLink to="/battiscopa" className="hover:text-white transition-colors">Battiscopa 8x33</SiteLink></li>
            <li><SiteLink to="/moon-spots" className="hover:text-white transition-colors">Moon Spots</SiteLink></li>
            <li><Link to="/prodotti" className="hover:text-white transition-colors">Negozio</Link></li>
            <li><Link to="/campioni" className="hover:text-white transition-colors">Campioni</Link></li>
            <li><Link to="/preventivo-progetto" className="hover:text-white transition-colors">Preventivi Progetto</Link></li>
          </ul>
        </div>
        <div>
          <h4 className="eyebrow mb-4 !text-[#8E9093]">Azienda e servizi</h4>
          <ul className="space-y-2 text-sm">
            <li><SiteLink to="/chi-siamo" className="hover:text-white transition-colors">Chi siamo</SiteLink></li>
            <li><SiteLink to="/contatti" className="hover:text-white transition-colors">Contatti</SiteLink></li>
            <li><Link to="/faq" className="hover:text-white transition-colors">Domande frequenti</Link></li>
            <li><Link to="/account" className="hover:text-white transition-colors">Il mio account</Link></li>
            <li><Link to="/login#trova-ordine" data-testid="footer-find-order-link" className="hover:text-white transition-colors">Trova il tuo ordine</Link></li>
          </ul>
        </div>
        <div>
          <h4 className="eyebrow mb-4 !text-[#8E9093]">Contatti</h4>
          <ul className="space-y-2 text-sm">
            <li>S.P. 231, Km 34,200</li>
            <li>70033 Corato (BA), Italia</li>
            <li><a href={`tel:${COMPANY.phone.replace(/\s/g, "")}`} className="hover:text-white">Tel. {COMPANY.phone}</a></li>
            <li><a href={`mailto:${COMPANY.email}`} className="hover:text-white">{COMPANY.email}</a></li>
            <li>PEC: {COMPANY.pec}</li>
          </ul>
        </div>
      </div>
      <div className="border-t border-[#33363A] mt-12 pt-6 text-xs text-[#9A9C9F] space-y-3">
        <p>
          © {new Date().getFullYear()} {COMPANY.name} — Sede legale: {COMPANY.address} — P.IVA {COMPANY.vat} — REA {COMPANY.rea} — Capitale sociale € {COMPANY.capital}
        </p>
        <p>Prezzi IVA esclusa ove indicato · Pagamento con carta (Stripe) o bonifico bancario</p>
        <nav aria-label="Informazioni legali" className="flex flex-wrap gap-x-5 gap-y-2 text-sm text-[#E4E4E4]">
          <Link to="/privacy" className="hover:text-white underline">Privacy</Link>
          <Link to="/cookie" className="hover:text-white underline">Cookie</Link>
          <Link to="/condizioni-di-vendita" className="hover:text-white underline">Condizioni di vendita</Link>
          <Link to="/recesso" className="hover:text-white underline">Diritto di recesso</Link>
          <Link to="/recedi" data-testid="footer-withdraw-link" className="hover:text-white underline font-medium">Recedere dal contratto qui</Link>
          <Link to="/note-legali" className="hover:text-white underline">Note legali</Link>
          <Link to="/accessibilita" className="hover:text-white underline">Accessibilità</Link>
          <Link to="/assistente-ia" className="hover:text-white underline">Assistente IA</Link>
        </nav>
      </div>
    </div>
  </footer>
);
