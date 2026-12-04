import { useState } from "react";
import { Link } from "react-router-dom";
import api, { formatApiErrorDetail } from "@/lib/api";
import { usePageTitle } from "@/hooks/usePageTitle";

export default function ForgotPassword() {
  usePageTitle("Password dimenticata");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");
  const [error, setError] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const { data } = await api.post("/auth/forgot", { email });
      setDone(data.message);
    } catch (err) {
      setError(formatApiErrorDetail(err.response?.data?.detail) || err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div data-testid="forgot-page" className="flex items-center justify-center p-8 min-h-[calc(100vh-5rem)]">
      <div className="w-full max-w-sm">
        <h1 className="font-serif-display text-4xl font-light mb-2">Password dimenticata</h1>
        <p className="text-sm text-[#777777] mb-8">Inserisci la tua email: ti scriviamo un link per sceglierne una nuova.</p>
        {done ? (
          <div data-testid="forgot-done" className="bg-[#E9EAF7] text-[#23266F] text-sm px-4 py-3">{done}</div>
        ) : (
          <>
            {error && <div className="bg-[#E9EAF7] text-[#23266F] text-sm px-4 py-3 mb-4">{error}</div>}
            <form onSubmit={submit} className="space-y-4">
              <div>
                <label htmlFor="forgot-email" className="eyebrow block mb-2">Email</label>
                <input id="forgot-email" data-testid="forgot-email" type="email" required value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full bg-white border border-[#E4E4E4] px-4 py-3 focus:outline-none focus:border-[#2E3192]" />
              </div>
              <button data-testid="forgot-submit" disabled={busy}
                className="w-full bg-[#101213] text-white py-3.5 text-sm font-semibold hover:bg-[#2E3192] transition-colors disabled:opacity-60">
                {busy ? "Invio…" : "Invia il link"}
              </button>
            </form>
          </>
        )}
        <p className="text-sm text-center text-[#777777] mt-8">
          <Link to="/login" className="text-[#2E3192] font-medium ci-link-underline">Torna all&rsquo;accesso</Link>
        </p>
      </div>
    </div>
  );
}
