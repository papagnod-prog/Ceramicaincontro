import { img } from "./assets";
import { usePageTitle } from "@/hooks/usePageTitle";
import ProductPage, { PrevNext } from "./ProductPage";
import { CATALOG_PDF } from "./assets";
import { CatalogButton, Container, FollowUs, StoreButton } from "./parts";

const g = (name, alt) => ({ src: img(name), alt });

export function Smusso() {
  return (
    <ProductPage
      testId="smusso-page"
      title="SMUSSO 30°"
      heading="SMUSSO 30°"
      lead="Una nuova e innovativa forma di battiscopa."
      body="Con la linea SMUSSO abbiamo introdotto una nuova e innovativa forma di battiscopa, alto solo 7 cm, con un moderno taglio di 30°. Oggi, rispondendo alle più moderne proposte di piastrelle presenti sul mercato, siamo in grado di realizzare nuove tipologie di prodotto, sia per dimensione che per decorazione, grazie a un nuovissimo impianto, frutto degli aggiornamenti alla linea di produzione che si avvale di tecnologie per stampa digitale ad altissima definizione."
      hero={{ src: img("smusso.gif"), alt: "SMUSSO, battiscopa con taglio a 30°" }}
      leadImage={{ src: img("smusso-10.jpg"), alt: "SMUSSO, battiscopa con taglio a 30° in posa" }}
      gallery={[
        g("smusso-1.jpg", "SMUSSO, finitura 1"), g("smusso-2.jpg", "SMUSSO, finitura 2"), g("smusso-4.jpg", "SMUSSO, finitura 3"),
        g("smusso-6.jpg", "SMUSSO, finitura 4"), g("smusso-8.jpg", "SMUSSO, finitura 5"), g("smusso-10.jpg", "SMUSSO, finitura 6"),
      ]}
      store={{ to: "/prodotti?collection=SMUSSO", label: "Vai allo store SMUSSO" }}
      prev={{ to: "/battiscopa", label: "Battiscopa 8x33" }}
      next={{ to: "/moon-spots", label: "Moon Spots" }}
    />
  );
}

export function Battiscopa() {
  return (
    <ProductPage
      testId="battiscopa-page"
      title="Battiscopa 8x33"
      heading="BATTISCOPA 8x33"
      lead="Realizziamo nuove tipologie di prodotto, sia per dimensione (33 e 60 cm) che per decorazione."
      body="Oggi, rispondendo alle più moderne proposte di piastrelle presenti sul mercato, siamo in grado di realizzare nuove tipologie di prodotto, sia per dimensione che per decorazione, grazie a un nuovissimo impianto, frutto degli aggiornamenti alla linea di produzione che si avvale di tecnologie per stampa digitale ad altissima definizione."
      hero={{ src: img("scheda-8x33.jpg"), alt: "Scheda tecnica battiscopa 8x33" }}
      heroIsSheet
      leadImage={["33P600", "33P602", "33P601", "33P557", "33P545", "33P528"].map((c) => ({ src: img(`${c}.jpg`), alt: `Battiscopa 8x33, articolo ${c}` }))}
      carousel={{
        label: "Articoli battiscopa 8x33",
        slides: [
          { src: img("33P309.jpg"), alt: "Battiscopa 8x33, articolo 33P309", caption: "33P309.jpg" },
          { src: img("33P508.jpg"), alt: "Battiscopa 8x33, articolo 33P508", caption: "33P508.jpg" },
          { src: img("33P522.jpg"), alt: "Battiscopa 8x33, articolo 33P522", caption: "33P522.jpg" },
          { src: img("33P524.jpg"), alt: "Battiscopa 8x33, articolo 33P524", caption: "33P524.jpg" },
          { src: img("33P528.jpg"), alt: "Battiscopa 8x33, articolo 33P528", caption: "33P528.jpg" },
          { src: img("33P545.jpg"), alt: "Battiscopa 8x33, articolo 33P545", caption: "33P545.jpg" },
          { src: img("33P557.jpg"), alt: "Battiscopa 8x33, articolo 33P557", caption: "33P557.jpg" },
          { src: img("33P560.jpg"), alt: "Battiscopa 8x33, articolo 33P560", caption: "33P560.jpg" },
          { src: img("33P562.jpg"), alt: "Battiscopa 8x33, articolo 33P562", caption: "33P562.jpg" },
          { src: img("33P594.jpg"), alt: "Battiscopa 8x33, articolo 33P594", caption: "33P594.jpg" },
          { src: img("33P600.jpg"), alt: "Battiscopa 8x33, articolo 33P600", caption: "33P600.jpg" },
          { src: img("33P601.jpg"), alt: "Battiscopa 8x33, articolo 33P601", caption: "33P601.jpg" },
          { src: img("33P602.jpg"), alt: "Battiscopa 8x33, articolo 33P602", caption: "33P602.jpg" },
        ],
      }}
      store={{ to: "/prodotti?collection=Battiscopa", label: "Vai allo store Battiscopa 8x33" }}
      prev={{ to: "/smusso", label: "Smusso" }}
      next={{ to: "/moon-spots", label: "Moon Spots" }}
    />
  );
}

export function MoonSpots() {
  usePageTitle("Moon Spots");
  return (
    <div data-testid="moon-spots-page">
      <section className="bg-[#777777] text-white">
        <Container className="py-12 lg:py-16">
          <h1 className="font-serif-display text-4xl sm:text-6xl lg:text-7xl leading-[1.05]">MOON SPOTS</h1>
        </Container>
      </section>

      <Container className="pt-14 lg:pt-20">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-10 lg:gap-16 items-center">
          <div>
            <h2 className="font-serif-display text-3xl sm:text-4xl mb-6">MOON SPOTS</h2>
            <p className="text-xl sm:text-2xl leading-[1.5] font-light">
              In un momento in cui si pone la questione della convivenza tra terra e uomini, è partendo dalle
              prime origini che nasce un'estetica radicale, addirittura primitiva. Questo progetto, come
              suggerito dal nome, si ispira al fascino delle macchie lunari che si mostra in cromie sempre
              diverse e sorprendenti. Declinato nel formato 7x28 in sei colori e due superfici.
            </p>
          </div>
          <img src={img("moon-black.jpg")} alt="Moon Spots, finitura Black" className="w-full h-auto block" />
        </div>
      </Container>

      <Container className="pt-12 lg:pt-16">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-10 lg:gap-16 items-center">
          <img src={img("moon-beige.jpg")} alt="Moon Spots, finitura Beige" className="w-full h-auto block lg:order-1" />
          <div className="lg:order-2">
            <p className="text-[17px] sm:text-[19px] leading-[1.7] text-[#4A4D50] mb-8">
              Le sei finiture Moon Spots: Beige, Black, Grey, Pierre Brown, Rusty e White. Per un progetto con
              Moon Spots richiedici un preventivo: ti rispondiamo con un'offerta dedicata.
            </p>
            <div className="flex flex-wrap gap-4">
              <CatalogButton href={CATALOG_PDF} />
              <StoreButton to="/preventivo-progetto">Richiedi un preventivo</StoreButton>
            </div>
          </div>
        </div>
      </Container>

      <Container className="pt-12 lg:pt-16 pb-16 lg:pb-20">
        <div className="grid grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-6">
          {[["white", "White"], ["rusty", "Rusty"], ["pierre-brown", "Pierre Brown"], ["grey", "Grey"], ["black", "Black"], ["beige", "Beige"]].map(([f, n]) => (
            <figure key={f} className="bg-white border border-[#E4E4E4]">
              <img src={img(`moon-${f}.jpg`)} alt={`Moon Spots ${n}`} loading="lazy" className="w-full h-auto block" />
              <figcaption className="px-4 py-3 text-sm font-bold">{n}</figcaption>
            </figure>
          ))}
        </div>
      </Container>

      <PrevNext prev={{ to: "/smusso", label: "Smusso" }} next={{ to: "/battiscopa", label: "Battiscopa 8x33" }} />
      <FollowUs />
    </div>
  );
}
