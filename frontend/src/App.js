import "@/App.css";
import { useEffect } from "react";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { Toaster } from "sonner";
import { AuthProvider } from "@/context/AuthContext";
import { CartProvider } from "@/context/CartContext";
import { SamplesProvider } from "@/context/SamplesContext";
import { Header } from "@/components/shop/Header";
import { Footer } from "@/components/shop/Footer";
import { CartDrawer } from "@/components/shop/CartDrawer";
import { IN_STORE, STORE_BASE } from "@/lib/nav";
import { SITE_PREFIX } from "@/lib/seo.mjs";
import SiteHome from "@/site/SiteHome";
import { Smusso, Battiscopa, MoonSpots } from "@/site/ProductPages";
import { ChiSiamo, Contatti } from "@/site/CompanyPages";
import NotFound from "@/pages/NotFound";
import Catalog from "@/pages/Catalog";
import ProductDetail from "@/pages/ProductDetail";
import Login from "@/pages/Login";
import Register from "@/pages/Register";
import ForgotPassword from "@/pages/ForgotPassword";
import ResetPassword from "@/pages/ResetPassword";
import AuthCallback from "@/pages/AuthCallback";
import Checkout from "@/pages/Checkout";
import { PaymentSuccess, PaymentCancel } from "@/pages/PaymentStatus";
import PaymentConfirmation from "@/pages/PaymentConfirmation";
import Account from "@/pages/Account";
import AdminQuoteDetail from "@/pages/AdminQuoteDetail";
import Admin from "@/pages/Admin";
import Samples from "@/pages/Samples";
import QuoteRequest from "@/pages/QuoteRequest";
import TrackOrder from "@/pages/TrackOrder";
import AdminOrderDetail from "@/pages/AdminOrderDetail";
import { Privacy, Cookie, Terms, Withdrawal, LegalNotes, Accessibility, AiAssistant } from "@/pages/Legal";
import { Assistant } from "@/components/shop/Assistant";
import { SkipLink } from "@/components/shop/SkipLink";
import Faq from "@/pages/Faq";
import Withdraw from "@/pages/Withdraw";

function Shell() {
  const location = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [location.pathname]);

  // Process Emergent Google OAuth callback before anything else
  if (IN_STORE && location.hash?.includes("session_id=")) {
    return <AuthCallback />;
  }

  return (
    <div className="min-h-screen flex flex-col bg-white">
      <SkipLink />
      <Header />
      <CartDrawer />
      <main id="main-content" tabIndex={-1} className="flex-1 focus:outline-none">
        {!IN_STORE ? (
          <Routes>
            <Route path="/" element={<SiteHome />} />
            <Route path="/smusso" element={<Smusso />} />
            <Route path="/battiscopa" element={<Battiscopa />} />
            <Route path="/moon-spots" element={<MoonSpots />} />
            <Route path="/chi-siamo" element={<ChiSiamo />} />
            <Route path="/contatti" element={<Contatti />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        ) : (
        <Routes>
          {/* Il negozio si apre direttamente sul catalogo */}
          <Route path="/" element={<Navigate to="/prodotti" replace />} />
          <Route path="/prodotti" element={<Catalog />} />
          <Route path="/prodotto/:id" element={<ProductDetail />} />
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/forgot-password" element={<ForgotPassword />} />
          <Route path="/reset-password" element={<ResetPassword />} />
          <Route path="/checkout" element={<Checkout />} />
          <Route path="/payment/success" element={<PaymentSuccess />} />
          <Route path="/payment/cancel" element={<PaymentCancel />} />
          <Route path="/payment/confirmation" element={<PaymentConfirmation />} />
          <Route path="/account" element={<Account />} />
          <Route path="/admin" element={<Admin />} />
          <Route path="/admin/ordini/:orderId" element={<AdminOrderDetail />} />
          <Route path="/admin/preventivi/:quoteId" element={<AdminQuoteDetail />} />
          <Route path="/campioni" element={<Samples />} />
          <Route path="/preventivo-progetto" element={<QuoteRequest />} />
          <Route path="/ordine/:orderNumber" element={<TrackOrder />} />
          <Route path="/privacy" element={<Privacy />} />
          <Route path="/cookie" element={<Cookie />} />
          <Route path="/condizioni-di-vendita" element={<Terms />} />
          <Route path="/recesso" element={<Withdrawal />} />
          <Route path="/note-legali" element={<LegalNotes />} />
          <Route path="/accessibilita" element={<Accessibility />} />
          <Route path="/assistente-ia" element={<AiAssistant />} />
          <Route path="/faq" element={<Faq />} />
          <Route path="/recedi" element={<Withdraw />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
        )}
      </main>
      <Footer />
      <Assistant />
    </div>
  );
}

function App() {
  return (
    <BrowserRouter basename={IN_STORE ? STORE_BASE : SITE_PREFIX || undefined}>
      <AuthProvider>
        <CartProvider>
          <SamplesProvider>
            <Shell />
            <Toaster position="top-center" richColors />
          </SamplesProvider>
        </CartProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
