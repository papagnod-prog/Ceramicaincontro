import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";
import { formatApiErrorDetail } from "@/lib/api";
import { usePageTitle } from "@/hooks/usePageTitle";
import { ConsentCheckbox } from "@/components/shop/ConsentCheckbox";
import { Link } from "react-router-dom";

const SIDE_IMG = "/store/img/paper-glass.jpg";

export default function Register() {
  usePageTitle("Registrati");
  const { register } = useAuth();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [okPrivacy, setOkPrivacy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await register(name, email, password, okPrivacy);
      navigate("/account");
    } catch (err) {
      setError(formatApiErrorDetail(err.response?.data?.detail) || err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div data-testid="register-page" className="grid lg:grid-cols-2 min-h-[calc(100vh-5rem)]">
      <div className="flex items-center justify-center p-8 order-2 lg:order-1">
        <div className="w-full max-w-sm">
          <h1 className="font-serif-display text-4xl font-light mb-2">Crea un account</h1>
          <p className="text-sm text-[#777777] mb-8">Ordini più veloci e storico acquisti.</p>

          {error && (
            <div data-testid="register-error" className="bg-[#E9EAF7] text-[#23266F] text-sm px-4 py-3 mb-4">{error}</div>
          )}

          <form onSubmit={submit} className="space-y-4">
            <div>
              <label htmlFor="reg-name" className="eyebrow block mb-2">Nome</label>
              <input id="reg-name" data-testid="register-name" required value={name} onChange={(e) => setName(e.target.value)}
                className="w-full bg-white border border-[#E4E4E4] px-4 py-3 focus:outline-none focus:border-[#2E3192]" />
            </div>
            <div>
              <label htmlFor="reg-email" className="eyebrow block mb-2">Email</label>
              <input id="reg-email" data-testid="register-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)}
                className="w-full bg-white border border-[#E4E4E4] px-4 py-3 focus:outline-none focus:border-[#2E3192]" />
            </div>
            <div>
              <label htmlFor="reg-password" className="eyebrow block mb-2">Password</label>
              <input id="reg-password" data-testid="register-password" type="password" required minLength={10} maxLength={128} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)}
                className="w-full bg-white border border-[#E4E4E4] px-4 py-3 focus:outline-none focus:border-[#2E3192]" />
            </div>
            <ConsentCheckbox checked={okPrivacy} onChange={setOkPrivacy} testid="register-privacy">
              Ho letto l'<Link to="/privacy" className="underline text-[#23266F]">Informativa privacy</Link> e acconsento al trattamento dei dati per creare il mio account.
            </ConsentCheckbox>
            <button data-testid="register-submit" disabled={busy}
              className="w-full bg-[#101213] text-white py-3.5 text-sm font-semibold hover:bg-[#2E3192] transition-colors disabled:opacity-60">
              {busy ? "Creazione…" : "Registrati"}
            </button>
          </form>

          <p className="text-sm text-center text-[#777777] mt-8">
            Hai già un account?{" "}
            <Link to="/login" className="text-[#2E3192] font-medium ci-link-underline">Accedi</Link>
          </p>
        </div>
      </div>
      <div className="hidden lg:block relative order-1 lg:order-2">
        <img src={SIDE_IMG} alt="" className="absolute inset-0 w-full h-full object-cover" />
        <div className="absolute inset-0 bg-[#101213]/40" />
      </div>
    </div>
  );
}
