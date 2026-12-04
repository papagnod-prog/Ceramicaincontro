import { useEffect, useState } from "react";
import api, { formatApiErrorDetail } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { toast } from "sonner";

const LEVELS = [
  ["admin", "Amministratore", "Tutto il negozio (prodotti, ordini, preventivi, campioni, spedizioni, chat). Non gestisce utenti."],
  ["manager", "Gestore", "Ordini, campioni, preventivi e chat. Non modifica prodotti, spedizioni, IVA e pagamenti."],
];
const fmt = (d) => (d ? new Date(d).toLocaleString("it-IT", { dateStyle: "short", timeStyle: "short" }) : "mai");

// Super amministratore: crea, cambia livello, rimuove gli utenti del pannello.
export default function AdminUsers() {
  const { user: me } = useAuth();
  const [rows, setRows] = useState(null);
  const [form, setForm] = useState({ name: "", email: "", level: "manager" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = async () => {
    try { setRows((await api.get("/admin/users")).data); }
    catch (err) { setError(formatApiErrorDetail(err.response?.data?.detail) || err.message); setRows([]); }
  };
  useEffect(() => { load(); }, []);

  const run = async (fn, ok) => {
    setBusy(true); setError("");
    try { await fn(); if (ok) toast.success(ok); await load(); return true; }
    catch (err) { setError(formatApiErrorDetail(err.response?.data?.detail) || err.message); return false; }
    finally { setBusy(false); }
  };

  const add = async (e) => {
    e.preventDefault();
    const done = await run(() => api.post("/admin/users", form), "Invito inviato per email");
    if (done) setForm({ name: "", email: "", level: form.level });
  };
  const remove = (u) => {
    if (!window.confirm(`Togliere l'accesso a ${u.email}? Smette subito di poter entrare nel pannello.`)) return;
    run(() => api.delete(`/admin/users/${u.id}`), "Accesso rimosso");
  };

  const input = "w-full bg-white border border-[#E4E4E4] px-3 py-2.5 text-sm focus:outline-none focus:border-[#2E3192]";
  return (
    <div data-testid="admin-users" className="max-w-4xl">
      <h2 className="font-serif-display text-2xl font-light mb-2">Utenti del pannello</h2>
      <p className="text-sm text-[#777777] mb-6">
        Aggiungi chi lavora con te: riceve un&rsquo;email con il link per scegliere la propria password.
        Solo tu, come super amministratore, vedi questa scheda.
      </p>
      {error && <div role="alert" className="bg-[#E9EAF7] text-[#23266F] text-sm px-4 py-3 mb-4">{error}</div>}

      <form onSubmit={add} className="grid sm:grid-cols-[1fr_1fr_auto_auto] gap-3 items-end mb-3" data-testid="user-add-form">
        <div><label htmlFor="u-name" className="eyebrow block mb-1">Nome</label>
          <input id="u-name" required maxLength={120} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className={input} /></div>
        <div><label htmlFor="u-email" className="eyebrow block mb-1">Email</label>
          <input id="u-email" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className={input} /></div>
        <div><label htmlFor="u-level" className="eyebrow block mb-1">Livello</label>
          <select id="u-level" value={form.level} onChange={(e) => setForm({ ...form, level: e.target.value })} className={input}>
            {LEVELS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select></div>
        <button disabled={busy} data-testid="user-add" className="bg-[#2E3192] text-white px-5 py-2.5 text-sm font-semibold hover:bg-[#23266F] transition-colors disabled:opacity-60">Invita</button>
      </form>
      <ul className="text-xs text-[#777777] mb-8 space-y-1">
        {LEVELS.map(([k, l, d]) => <li key={k}><strong className="text-[#101213]">{l}:</strong> {d}</li>)}
      </ul>

      {rows === null ? <p className="text-sm text-[#777777]">Caricamento…</p> : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="text-left border-b border-[#E4E4E4] eyebrow">
              <th className="py-2 pr-4">Utente</th><th className="pr-4">Livello</th><th className="pr-4">Stato</th><th className="pr-4">Ultimo accesso</th><th /></tr></thead>
            <tbody>
              {rows.map((u) => (
                <tr key={u.id} className="border-b border-[#F4F4F4] align-top" data-testid="user-row">
                  <td className="py-3 pr-4"><div className="font-medium">{u.name || "—"}</div><div className="text-[#777777]">{u.email}</div></td>
                  <td className="pr-4">
                    {u.level === "super" ? "Super amministratore" + (u.id === me?.id ? " (tu)" : "") : (
                      <select aria-label={`Livello di ${u.email}`} value={u.level} disabled={busy}
                        onChange={(e) => run(() => api.patch(`/admin/users/${u.id}`, { level: e.target.value }), "Livello aggiornato")}
                        className="bg-white border border-[#E4E4E4] px-2 py-1.5 text-sm">
                        {LEVELS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                      </select>)}
                  </td>
                  <td className="pr-4 text-xs">
                    {u.has_password ? "Password impostata" : "In attesa della password"}<br />
                    {u.totp_enabled ? "2FA attivo" : "2FA non attivo"}
                  </td>
                  <td className="pr-4 text-xs">{fmt(u.last_login_at)}</td>
                  <td className="text-right whitespace-nowrap">
                    {u.id !== me?.id && (<>
                      {!u.has_password && u.level !== "super" && <button disabled={busy} onClick={() => run(() => api.post(`/admin/users/${u.id}/invite`), "Invito rinviato")} className="text-[#2E3192] text-xs mr-3 hover:underline">Rinvia invito</button>}
                      <button disabled={busy} onClick={() => remove(u)} className="text-[#B91C1C] text-xs hover:underline">Rimuovi</button>
                    </>)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
