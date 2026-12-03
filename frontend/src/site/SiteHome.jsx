import { SiteLink, Link } from "@/lib/nav";
import { usePageTitle } from "@/hooks/usePageTitle";
import { img } from "./assets";
import { CircleLink, Container, FollowUs } from "./parts";

function Block({ flip, title, text, src, alt, to }) {
  return (
    <section>
      <Container className="py-10 lg:py-14">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-16 items-center">
          <div className={`lg:col-span-7 ${flip ? "lg:order-2" : ""}`}>
            <h2 className="font-serif-display text-4xl sm:text-5xl lg:text-[56px] leading-[1.05] mb-5">{title}</h2>
            <p className="text-lg sm:text-[22px] leading-[1.55] text-[#4A4D50] font-light mb-8 max-w-2xl">{text}</p>
            <CircleLink to={to} />
          </div>
          <div className={`lg:col-span-5 ${flip ? "lg:order-1" : ""}`}>
            <SiteLink to={to}>
              <img src={src} alt={alt} loading="lazy" className="w-full aspect-[5/4] object-cover rounded-md shadow-[0_18px_50px_rgba(0,0,0,0.22)]" />
            </SiteLink>
          </div>
        </div>
      </Container>
    </section>
  );
}

export default function SiteHome() {
  usePageTitle("L'innovazione del battiscopa");
  return (
    <div data-testid="site-home">
      <section className="relative overflow-hidden bg-white">
        <Container className="relative min-h-[520px] lg:min-h-[700px] py-16 flex flex-col justify-center">
          <img
            src={img("smusso.gif")}
            alt="SMUSSO, battiscopa con taglio a 30°"
            className="hidden lg:block absolute right-0 top-1/2 -translate-y-1/2 w-[52%] max-w-[800px] h-auto"
          />
          <p className="font-bold text-lg tracking-[0.3em] mb-6 relative">SMUSSO</p>
          <h1 className="font-serif-display text-5xl sm:text-7xl lg:text-[96px] leading-none tracking-tight relative">
            L'innovazione<br />del Battiscopa.
          </h1>
          <img src={img("smusso.gif")} alt="" aria-hidden="true" className="lg:hidden mt-10 w-full h-auto" />
        </Container>
      </section>

      <Container className="pb-14 lg:pb-20">
        <p className="text-xl sm:text-2xl lg:text-[30px] leading-[1.5] font-light max-w-5xl">
          Oggi, rispondendo alle più moderne proposte di piastrelle presenti sul mercato, siamo in grado di
          creare nuove tipologie di prodotto, sia per dimensione (33 e 60 cm) che per decorazione, grazie a
          un nuovissimo impianto, frutto degli aggiornamenti alla linea di produzione che si avvale di
          tecnologie per stampa digitale ad altissima definizione.
        </p>
      </Container>

      <Block
        title="SMUSSO"
        text="Con la linea SMUSSO abbiamo introdotto una nuova e innovativa forma di battiscopa, alto solo 7 cm, con un moderno taglio di 30°."
        src={img("smusso-1.jpg")} alt="SMUSSO" to="/smusso"
      />
      <Block
        flip
        title="BATTISCOPA 8x33"
        text="Siamo in grado di realizzare nuove tipologie di prodotto, sia per dimensione (33 e 60 cm) che per decorazione."
        src={img("battiscopa-4.jpg")} alt="Battiscopa 8x33" to="/battiscopa"
      />
      <Block
        title="MOON SPOTS"
        text="Un progetto ispirato al fascino delle macchie lunari, che si mostra in cromie sempre diverse e sorprendenti: formato 7x28 in sei colori e due superfici."
        src={img("moon-black.jpg")} alt="Moon Spots" to="/moon-spots"
      />

      <section className="mt-10 lg:mt-14">
        <Link to="/prodotti" data-testid="delivery-banner" className="block">
          <img
            src={img("spedizioni.jpg")}
            alt="Servizio di spedizione espresso in tutta Italia: ordina nel negozio online"
            className="w-full h-auto block"
          />
        </Link>
      </section>

      <FollowUs />
    </div>
  );
}
