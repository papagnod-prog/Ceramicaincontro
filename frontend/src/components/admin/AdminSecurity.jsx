import { useEffect, useState } from "react";
import api, { formatApiErrorDetail } from "@/lib/api";
import { toast } from "sonner";

// Pannello "Sicurezza": attiva/disattiva il codice a due fattori (app Authenticator) dell'amministratore.
export default function AdminSecurity() {
  const [enabled, setEnabled] = useState(null);
  const [setup, setSetup] = useState(null); // { secret, uri }
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = async () => {
    try {
      const { data } = await api.get("/auth/2fa/status");
      setEnabled(data.enabled);
    } catch {
      setEnabled(false);
    }
  };
  useEffect(() => { load(); }, []);

  const call = async (path, body) => {
    setBusy(true);
    setError("");
    try {
      const { data } = await api.post(path, body || {});
      return data;
    } catch (err) {
      setError(formatApiErrorDetail(err.response?.data?.detail) || err.message);
      return null;
    } finally {
      setBusy(false);
    }
  };

  const start = async () => { const d = await call("/auth/2fa/setup"); if (d) { setSetup(d); setCode(""); } };
  const enable = async (e) => {
    e.preventDefault();
    const d = await call("/auth/2fa/enable", { code });
    if (d) { setSetup(null); setCode(""); toast.success("Verifica in due passaggi attivata"); load(); }
  };
  const disable = async (e) => {
    e.preventDefault();
    const d = await call("/auth/2fa/disable", { code });
    if (d) { setCode(""); toast.success("Verifica in due passaggi disattivata"); load(); }
  };

  const input = "w-full max-w-xs bg-white border border-[#E4E4E4] px-4 py-3 tracking-[0.3em] text-lg focus:outline-none focus:border-[#2E3192]";
  return (
    <div data-testid="admin-security" className="max-w-xl">
      <h2 className="font-serif-display text-2xl font-light mb-2">Verifica in due passaggi</h2>
      <p className="text-sm text-[#777777] mb-6">
        Oltre alla password, per entrare nel pannello serve un codice di 6 cifre generato dall&rsquo;app Authenticator
        sul tuo telefono (Google Authenticator, Microsoft Authenticator, 1Password…). Chi indovina la password non può entrare.
      </p>
      {error && <div className="bg-[#E9EAF7] text-[#23266F] text-sm px-4 py-3 mb-4">{error}</div>}

      {enabled === null && <p className="text-sm text-[#777777]">Caricamento…</p>}

      {enabled === true && (
        <form onSubmit={disable} className="space-y-3">
          <p className="text-sm"><span className="inline-block w-2 h-2 rounded-full bg-green-600 mr-2" />Attiva.</p>
          <label htmlFor="otp-disable" className="eyebrow block">Per disattivarla, inserisci il codice attuale</label>
          <input id="otp-disable" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} className={input} />
          <div><button disabled={busy || code.length !== 6} className="border border-[#101213] px-5 py-2.5 text-sm font-semibold hover:bg-[#101213] hover:text-white transition-colors disabled:opacity-50">Disattiva</button></div>
        </form>
      )}

      {enabled === false && !setup && (
        <button onClick={start} disabled={busy} data-testid="2fa-start" className="bg-[#101213] text-white px-6 py-3 text-sm font-semibold hover:bg-[#2E3192] transition-colors disabled:opacity-60">
          Attiva la verifica in due passaggi
        </button>
      )}

      {enabled === false && setup && (
        <form onSubmit={enable} className="space-y-4">
          <ol className="text-sm list-decimal pl-5 space-y-2">
            <li>Apri l&rsquo;app Authenticator sul telefono e scegli &laquo;Aggiungi account&raquo; → &laquo;Inserisci una chiave di configurazione&raquo;.</li>
            <li>Nome account: <strong>Ceramica Incontro</strong>. Chiave (tipo: basato sul tempo):
              <div data-testid="2fa-secret" className="mt-2 font-mono text-base break-all bg-[#F4F4F4] px-3 py-2 select-all">{setup.secret}</div>
            </li>
            <li>Scrivi qui sotto il codice di 6 cifre che l&rsquo;app mostra.</li>
          </ol>
          <input aria-label="Codice a 6 cifre" data-testid="2fa-code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} className={input} />
          <div className="flex gap-3">
            <button disabled={busy || code.length !== 6} data-testid="2fa-enable" className="bg-[#2E3192] text-white px-6 py-2.5 text-sm font-semibold hover:bg-[#23266F] transition-colors disabled:opacity-50">Conferma e attiva</button>
            <button type="button" onClick={() => { setSetup(null); setCode(""); }} className="px-4 py-2.5 text-sm text-[#777777] hover:text-[#101213]">Annulla</button>
          </div>
          <p className="text-xs text-[#777777]">Conserva la chiave in un posto sicuro (password manager): serve se cambi telefono.</p>
        </form>
      )}
    </div>
  );
}
