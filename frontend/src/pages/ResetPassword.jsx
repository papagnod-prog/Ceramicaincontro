import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import api, { formatApiErrorDetail, clearToken } from "@/lib/api";
import { usePageTitle } from "@/hooks/usePageTitle";

export default function ResetPassword() {
  usePageTitle("Nuova password");
  const [params] = useSearchParams();
  const token = params.get("token") || "";
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    if (password !== again) { setError("Le due password non coincidono."); return; }
    setBusy(true);
    try {
      await api.post("/auth/reset", { token, password });
      clearToken();
      setDone(true);
    } catch (err) {
      const d = err.response?.data?.detail;
      setError(Array.isArray(d) ? "La password deve avere almeno 10 caratteri." : (formatApiErrorDetail(d) || err.message));
    } finally {
      setBusy(false);
    }
  };

  const input = "w-full bg-white border border-[#E4E4E4] px-4 py-3 focus:outline-none focus:border-[#2E3192]";
  return (
    <div data-testid="reset-page" className="flex items-center justify-center p-8 min-h-[calc(100vh-5rem)]">
      <div className="w-full max-w-sm">
        <h1 className="font-serif-display text-4xl font-light mb-2">Nuova password</h1>
        {done ? (
          <>
            <div data-testid="reset-done" className="bg-[#E9EAF7] text-[#23266F] text-sm px-4 py-3 my-6">
              Password cambiata. Ora puoi accedere con la nuova password.
            </div>
            <Link to="/login" className="block w-full text-center bg-[#101213] text-white py-3.5 text-sm font-semibold hover:bg-[#2E3192] transition-colors">Accedi</Link>
          </>
        ) : !token ? (
          <p className="text-sm text-[#777777] my-6">Il link non è completo. <Link to="/forgot-password" className="text-[#2E3192] ci-link-underline">Richiedine uno nuovo</Link>.</p>
        ) : (
          <>
            <p className="text-sm text-[#777777] mb-8">Scegli una password di almeno 10 caratteri.</p>
            {error && <div data-testid="reset-error" className="bg-[#E9EAF7] text-[#23266F] text-sm px-4 py-3 mb-4">{error}</div>}
            <form onSubmit={submit} className="space-y-4">
              <div>
                <label htmlFor="reset-password" className="eyebrow block mb-2">Nuova password</label>
                <input id="reset-password" data-testid="reset-password" type="password" required minLength={10} maxLength={128}
                  autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} className={input} />
              </div>
              <div>
                <label htmlFor="reset-again" className="eyebrow block mb-2">Ripeti la password</label>
                <input id="reset-again" data-testid="reset-again" type="password" required minLength={10} maxLength={128}
                  autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} className={input} />
              </div>
              <button data-testid="reset-submit" disabled={busy}
                className="w-full bg-[#101213] text-white py-3.5 text-sm font-semibold hover:bg-[#2E3192] transition-colors disabled:opacity-60">
                {busy ? "Salvataggio…" : "Salva la password"}
              </button>
            </form>
            <p className="text-xs text-[#777777] mt-4">Il link ha una scadenza e si usa una sola volta.</p>
          </>
        )}
      </div>
    </div>
  );
}
