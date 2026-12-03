import { ArrowRight } from "lucide-react";
import { Link } from "@/lib/nav";

const HERO = `${process.env.PUBLIC_URL}/img/ceramica_incontro.png`;

/** Mini banner in cima al negozio (al posto della vecchia pagina iniziale). */
export const StoreBanner = () => {
  const toCatalog = (e) => {
    e.preventDefault();
    document.getElementById("catalogo")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  return (
    <section data-testid="store-banner" className="relative w-full overflow-hidden min-h-[340px] sm:min-h-[400px]">
      <img src={HERO} alt="" aria-hidden="true" className="absolute inset-0 w-full h-full object-cover" />
      <div className="absolute inset-0 bg-gradient-to-r from-black/75 via-black/45 to-black/10" />
      <div className="relative max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14 sm:py-16 flex flex-col justify-center min-h-[340px] sm:min-h-[400px]">
        <p className="eyebrow !text-[#C7C9F0] mb-4">since 1976</p>
        <p className="font-serif-display font-light text-white text-4xl sm:text-5xl lg:text-6xl leading-[1.05] max-w-2xl">
          L'innovazione<br />del battiscopa.
        </p>
        <p className="text-white/85 max-w-md mt-5 text-base font-light">
          Ceramiche e profili architettonici prodotti a Corato. Battiscopa, rivestimenti e pavimenti in gres.
        </p>
        <div className="flex flex-wrap gap-3 mt-7">
          <a href="#catalogo" onClick={toCatalog} data-testid="hero-shop-btn" className="group bg-[#2E3192] text-white px-7 py-3.5 text-sm font-semibold hover:bg-[#23266F] transition-colors inline-flex items-center gap-2">
            Esplora il negozio <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" />
          </a>
          <Link to="/prodotti?collection=SMUSSO" className="border border-white/60 text-white px-7 py-3.5 text-sm font-semibold hover:bg-white hover:text-[#101213] transition-colors">
            Scopri SMUSSO
          </Link>
          <Link to="/prodotti?collection=Battiscopa" data-testid="hero-8x33-btn" className="border border-white/60 text-white px-7 py-3.5 text-sm font-semibold hover:bg-white hover:text-[#101213] transition-colors">
            Scopri 8x33
          </Link>
        </div>
      </div>
    </section>
  );
};
