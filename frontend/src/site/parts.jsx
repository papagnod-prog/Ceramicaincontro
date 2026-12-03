import { ArrowRight, Download, Instagram } from "lucide-react";
import { Link, SiteLink } from "@/lib/nav";
import { INSTAGRAM } from "./assets";

export const Container = ({ className = "", children, ...rest }) => (
  <div className={`max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 ${className}`} {...rest}>{children}</div>
);

export const Eyebrow = ({ children }) => (
  <p className="eyebrow mb-4 !text-[#777777] !font-bold">{children}</p>
);

/** Cerchio con freccia + etichetta, come "Leggi tutto" della vecchia home. */
export const CircleLink = ({ to, children = "Leggi tutto" }) => (
  <SiteLink to={to} className="group inline-flex items-center gap-4 font-bold text-[15px]">
    <span className="w-11 h-11 rounded-full border-[1.5px] border-[#2E3192] text-[#2E3192] flex items-center justify-center group-hover:bg-[#2E3192] group-hover:text-white transition-colors">
      <ArrowRight className="w-4 h-4" />
    </span>
    {children}
  </SiteLink>
);

export const ButtonOutline = ({ children, ...rest }) => (
  <a
    {...rest}
    className="inline-flex items-center gap-2 border-[1.5px] border-[#2E3192] text-[#2E3192] px-7 py-4 text-sm font-bold hover:bg-[#2E3192] hover:text-white transition-colors"
  >
    {children}
  </a>
);

export const CatalogButton = ({ href }) => (
  <ButtonOutline href={href} target="_blank" rel="noopener noreferrer" data-testid="catalog-link">
    <Download className="w-4 h-4" aria-hidden="true" /> Scarica il catalogo completo
  </ButtonOutline>
);

export const StoreButton = ({ to, children }) => (
  <Link
    to={to}
    data-testid="store-link"
    className="inline-flex items-center gap-2 bg-[#2E3192] border-[1.5px] border-[#2E3192] text-white px-7 py-4 text-sm font-bold hover:bg-[#23266F] hover:border-[#23266F] transition-colors"
  >
    {children} <ArrowRight className="w-4 h-4" aria-hidden="true" />
  </Link>
);

export const FollowUs = () => (
  <section className="border-t border-[#E4E4E4]" data-testid="follow-us">
    <Container className="py-16 lg:py-20">
      <h2 className="font-serif-display text-3xl sm:text-4xl mb-9">Follow us</h2>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {INSTAGRAM.map((c) => (
          <a
            key={c.url}
            href={c.url}
            target="_blank"
            rel="noopener noreferrer"
            className="flex items-center gap-6 p-7 sm:p-8 bg-[#F7F7F7] border border-[#E4E4E4] hover:border-[#2E3192] transition-colors"
          >
            <Instagram className="w-10 h-10 shrink-0 text-[#2E3192]" aria-hidden="true" />
            <span>
              <span className="block font-bold text-xl">{c.handle}</span>
              <span className="block text-[#4A4D50] mt-1">{c.text}</span>
            </span>
          </a>
        ))}
      </div>
    </Container>
  </section>
);
