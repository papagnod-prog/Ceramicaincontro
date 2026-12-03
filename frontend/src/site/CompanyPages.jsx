import { useState } from "react";
import api from "@/lib/api";
import { usePageTitle } from "@/hooks/usePageTitle";
import { COMPANY } from "@/lib/company";
import { img } from "./assets";
import { Container, Eyebrow, FollowUs, StoreButton } from "./parts";

const Fact = ({ year, title, text }) => (
  <div className="border-t-2 border-[#101213] pt-5">
    <div className="font-light text-5xl sm:text-6xl leading-none">{year}</div>
    <div className="font-bold text-lg mt-4 mb-2">{title}</div>
    <p className="text-[#4A4D50] leading-relaxed">{text}</p>
  </div>
);

export function ChiSiamo() {
  usePageTitle("Chi siamo");
  return (
    <div data-testid="chi-siamo-page">
      <Container className="pt-16 lg:pt-24 pb-14 lg:pb-20">
        <Eyebrow>Chi siamo</Eyebrow>
        <h1 className="font-serif-display text-5xl sm:text-6xl lg:text-7xl leading-[1.05] mb-9">La nostra storia.</h1>
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-12 lg:gap-16 items-start">
          <div className="text-[17px] sm:text-[19px] leading-[1.75] text-[#4A4D50] space-y-5">
            <p>Ceramica Incontro, fin dalla sua fondazione nel 1976, si è specializzata nell'esclusiva produzione di battiscopa.</p>
            <p>
              Per offrire alla clientela un servizio di consegna tempestivo, dal 1995 disponiamo di un deposito in
              località Salvaterra, nel cuore del comprensorio ceramico di Sassuolo. Offriamo inoltre un servizio di
              consegna tramite corriere in tutta Italia, a costi estremamente contenuti.
            </p>
            <p>
              Dopo un completo rinnovamento degli impianti, dal 2016 disponiamo della più attuale tecnologia del
              settore. Questo ci ha permesso di essere uno dei pochi produttori di pavimenti e rivestimenti in gres
              porcellanato di piccolo formato.
            </p>
          </div>
          <img src={img("chi-siamo.jpg")} alt="Battiscopa Ceramica Incontro" className="w-full aspect-[4/5] object-cover" />
        </div>
      </Container>

      <Container className="pb-16 lg:pb-20">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-10">
          <Fact year="1976" title="La fondazione" text="Produzione esclusiva di battiscopa a Corato." />
          <Fact year="1995" title="Il deposito di Salvaterra" text="Consegne tempestive dal cuore del distretto ceramico di Sassuolo." />
          <Fact year="2016" title="Nuovi impianti" text="Rinnovo completo della produzione, con stampa digitale ad altissima definizione." />
        </div>
      </Container>

      <section className="bg-[#F7F7F7] border-t border-[#E4E4E4]">
        <Container className="py-16 lg:py-20">
          <h2 className="font-serif-display text-3xl sm:text-4xl mb-4">FITTILE</h2>
          <p className="text-[#4A4D50] text-lg leading-relaxed max-w-3xl">
            Dalla collaborazione con studi di design e architetti sono nate alcune serie di rivestimenti
            commercializzate con il marchio FITTILE.
          </p>
          <a href="https://www.instagram.com/fittile_/" target="_blank" rel="noopener noreferrer" className="inline-block mt-6 font-bold text-[#2E3192] hover:underline">
            Scopri FITTILE su Instagram →
          </a>
        </Container>
      </section>
      <FollowUs />
    </div>
  );
}

function ContactForm() {
  const [f, setF] = useState({ name: "", email: "", message: "", accept: false, website: "" });
  const [state, setState] = useState("idle"); // idle | sending | ok | error
  const [err, setErr] = useState("");
  const set = (k) => (e) => setF((v) => ({ ...v, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));
  const submit = async (e) => {
    e.preventDefault();
    setState("sending"); setErr("");
    try {
      await api.post("/contact", { name: f.name, email: f.email, message: f.message, accept_privacy: f.accept, website: f.website });
      setState("ok");
    } catch (x) {
      const d = x.response?.data?.detail;
      setErr(typeof d === "string" ? d : "Impossibile inviare il messaggio. Riprova più tardi o scrivici a " + COMPANY.email + ".");
      setState("error");
    }
  };
  if (state === "ok") {
    return (
      <div role="status" data-testid="contact-form-ok" className="border border-[#E4E4E4] p-8">
        <div className="font-bold text-2xl mb-2">Messaggio inviato</div>
        <p>Grazie per averci contattato. Ti risponderemo al più presto.</p>
      </div>
    );
  }
  const field = "w-full bg-white text-black px-4 py-3 border border-[#C9C9C9] focus:outline-none focus:ring-2 focus:ring-[#2E3192]";
  return (
    <form onSubmit={submit} data-testid="contact-form" className="space-y-4">
      <label className="block">Nome*
        <input required minLength={2} maxLength={120} value={f.name} onChange={set("name")} className={field + " mt-1"} autoComplete="name" />
      </label>
      <label className="block">Email*
        <input required type="email" value={f.email} onChange={set("email")} className={field + " mt-1"} autoComplete="email" />
      </label>
      <label className="block">Messaggio
        <textarea rows={6} maxLength={3000} value={f.message} onChange={set("message")} className={field + " mt-1"} />
      </label>
      <input type="text" tabIndex={-1} autoComplete="off" aria-hidden="true" value={f.website} onChange={set("website")}
        style={{ position: "absolute", left: "-9999px", height: 0, width: 0, opacity: 0 }} />
      <label className="flex gap-3 items-start text-sm">
        <input required type="checkbox" checked={f.accept} onChange={set("accept")} className="mt-1 w-4 h-4" />
        <span>Acconsento che i miei dati inviati siano raccolti e memorizzati (<a className="underline" href="/store/privacy">informativa privacy</a>).</span>
      </label>
      <p className="text-sm opacity-90">*Tutti i campi contrassegnati con l'asterisco sono obbligatori.</p>
      {state === "error" && <p role="alert" className="border border-[#B00020] text-[#B00020] px-4 py-3 text-sm">{err}</p>}
      <button type="submit" disabled={state === "sending"}
        className="bg-[#2E3192] text-white font-bold px-8 py-3 hover:bg-black transition-colors disabled:opacity-60">
        {state === "sending" ? "Invio…" : "Invia"}
      </button>
    </form>
  );
}

export function Contatti() {
  usePageTitle("Contatti");
  const tel = (n) => `tel:${n.replace(/\s/g, "")}`;
  return (
    <div data-testid="contatti-page">
      <Container className="pt-14 lg:pt-20 pb-10">
        <h1 className="font-serif-display text-4xl sm:text-6xl lg:text-7xl leading-[1.05] mb-4">Contatti</h1>
        <p className="text-xl sm:text-2xl font-light max-w-2xl text-[#4A4D50]">
          Per un progetto futuro o per informazioni, contattaci. Il nostro personale è a vostra disposizione.
        </p>
      </Container>

      <section className="text-[#101213]">
        <Container className="py-14 lg:py-20">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-12 lg:gap-20 items-start">
            <div className="space-y-10">
              <img src={img("contatti.jpg")} alt="La sede di Ceramica Incontro a Corato" className="w-full h-auto block" />
              <div className="grid sm:grid-cols-2 gap-8 text-lg leading-relaxed">
                <div>
                  <div className="font-bold text-2xl mb-2">Sede</div>
                  <strong>Ceramica Incontro Srl</strong><br />
                  S.P. 231 Km 34,200<br />70033 Corato (BA) – Italia<br />
                  Tel. <a className="underline hover:text-[#2E3192]" href={tel(COMPANY.phone)}>{COMPANY.phone}</a><br />
                  <a className="underline" href={`mailto:${COMPANY.email}`}>{COMPANY.email}</a><br />
                  P.IVA {COMPANY.vat}
                </div>
                <div>
                  <div className="font-bold text-2xl mb-2">Deposito</div>
                  <strong>Deposito di Salvaterra</strong><br />
                  Via Caduti sul Lavoro 2<br />42010 Salvaterra (RE) – Italia<br />
                  Tel. <a className="underline" href={tel("+39 0522 849444")}>+39 0522 849444</a>
                </div>
              </div>
              <div className="flex flex-wrap gap-4">
                <StoreButton to="/preventivo-progetto">Richiedi un preventivo</StoreButton>
                <a className="underline self-center" href="mailto:ordini@ceramicaincontro.it">Ordini: ordini@ceramicaincontro.it</a>
              </div>
            </div>
            <div>
              <h2 className="font-serif-display text-3xl sm:text-4xl mb-6">Contattaci</h2>
              <ContactForm />
            </div>
          </div>
        </Container>
      </section>
      <FollowUs />
    </div>
  );
}
