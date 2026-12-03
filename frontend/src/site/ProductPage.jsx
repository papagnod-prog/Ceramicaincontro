import { ArrowLeft, ArrowRight } from "lucide-react";
import { SiteLink } from "@/lib/nav";
import { usePageTitle } from "@/hooks/usePageTitle";
import { CATALOG_PDF } from "./assets";
import { CatalogButton, Container, FollowUs, StoreButton } from "./parts";
import VerticalCarousel from "./VerticalCarousel";

export const PrevNext = ({ prev, next }) => (
  <section className="border-t border-[#E4E4E4]">
    <Container className="py-9 flex flex-wrap items-center justify-between gap-6">
      <SiteLink to={prev.to} className="inline-flex items-center gap-3 text-xl sm:text-2xl font-bold hover:text-[#2E3192] transition-colors">
        <ArrowLeft className="w-5 h-5" aria-hidden="true" /> {prev.label}
      </SiteLink>
      <SiteLink to={next.to} className="inline-flex items-center gap-3 text-xl sm:text-2xl font-bold hover:text-[#2E3192] transition-colors">
        {next.label} <ArrowRight className="w-5 h-5" aria-hidden="true" />
      </SiteLink>
    </Container>
  </section>
);

/**
 * Scheda prodotto aziendale: titolo, testo, link al catalogo PDF e al negozio
 * (prodotto o categoria), galleria e passaggio agli altri prodotti.
 */
export default function ProductPage({ title, heading, lead, body, hero, heroIsSheet, leadImage, gallery, carousel, store, prev, next, testId }) {
  usePageTitle(title);
  return (
    <div data-testid={testId}>
      <section className="bg-[#777777] text-white">
        <Container className="py-12 lg:py-16">
          <h1 className="font-serif-display text-4xl sm:text-6xl lg:text-7xl leading-[1.05]">{heading}</h1>
        </Container>
      </section>

      <Container className="pt-14 lg:pt-20 pb-10">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-14 items-start">
          <div className="lg:col-span-7">
            <p className="text-2xl sm:text-3xl lg:text-[34px] leading-[1.35] font-light">{lead}</p>
            {leadImage && (
              <div className="mt-10 space-y-4">
                {[].concat(leadImage).map((im) => <img key={im.src} src={im.src} alt={im.alt} className="w-full h-auto block" />)}
              </div>
            )}
          </div>
          <div className="lg:col-span-5">
            <img
              src={hero.src}
              alt={hero.alt}
              className={`w-full h-auto block ${heroIsSheet ? "border border-[#E4E4E4]" : ""}`}
            />
          </div>
        </div>
      </Container>

      <Container className="pb-12">
        <p className="text-[17px] sm:text-[19px] leading-[1.7] text-[#4A4D50] max-w-3xl mb-9">{body}</p>
        <div className="flex flex-wrap gap-4">
          <CatalogButton href={CATALOG_PDF} />
          <StoreButton to={store.to}>{store.label}</StoreButton>
        </div>
      </Container>

      {carousel && (
        <Container className="pb-12">
          <VerticalCarousel slides={carousel.slides} label={carousel.label} />
        </Container>
      )}
      {gallery && (
        <Container className="pb-16 lg:pb-20">
          <div className="grid grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-6">
            {gallery.map((g) => (
              <figure key={g.src} className="bg-white border border-[#E4E4E4]">
                <img src={g.src} alt={g.alt} loading="lazy" className="w-full h-auto block" />
              </figure>
            ))}
          </div>
        </Container>
      )}

      <PrevNext prev={prev} next={next} />
      <FollowUs />
    </div>
  );
}
