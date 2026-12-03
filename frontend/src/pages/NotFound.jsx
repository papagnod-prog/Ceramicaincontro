import { SiteLink, Link } from "@/lib/nav";
import { usePageTitle } from "@/hooks/usePageTitle";

export default function NotFound() {
  usePageTitle("Pagina non trovata", { noindex: true });
  return (
    <div className="max-w-2xl mx-auto px-4 py-28 text-center" data-testid="not-found">
      <h1 className="font-serif-display text-4xl mb-3">Pagina non trovata</h1>
      <p className="text-[#4A4D50] mb-8">L'indirizzo che hai cercato non esiste o è stato spostato.</p>
      <div className="flex justify-center gap-4 flex-wrap">
        <SiteLink to="/" className="bg-[#2E3192] text-white px-6 py-3 text-sm font-bold hover:bg-[#23266F]">Vai alla home</SiteLink>
        <Link to="/prodotti" className="border border-[#2E3192] text-[#2E3192] px-6 py-3 text-sm font-bold hover:bg-[#2E3192] hover:text-white">Vai al negozio</Link>
      </div>
    </div>
  );
}
