import { useCart } from "@/context/CartContext";
import { eur } from "@/lib/api";
import { X, Minus, Plus, Trash2, ShoppingBag } from "lucide-react";
import { useNavigate } from "@/lib/nav";

export const CartDrawer = () => {
  const { items, open, setOpen, updateQty, removeItem, subtotal, weight, count } = useCart();
  const navigate = useNavigate();

  const goCheckout = () => {
    setOpen(false);
    navigate("/checkout");
  };

  return (
    <>
      <div
        className={`fixed inset-0 bg-black/40 z-[60] transition-opacity duration-300 ${
          open ? "opacity-100" : "opacity-0 pointer-events-none"
        }`}
        onClick={() => setOpen(false)}
      />
      <aside
        data-testid="shopping-cart-drawer"
        className={`fixed top-0 right-0 h-full w-full sm:w-[440px] bg-[#FFFFFF] z-[70] shadow-2xl flex flex-col transition-transform duration-400 ease-out ${
          open ? "translate-x-0" : "translate-x-full"
        }`}
      >
        <div className="flex items-center justify-between px-6 py-5 border-b border-[#E4E4E4]">
          <h2 className="font-serif-display text-2xl">Carrello ({count})</h2>
          <button aria-label="Chiudi carrello" onClick={() => setOpen(false)} data-testid="cart-close-btn" className="p-2 hover:bg-[#F4F4F4] rounded-full">
            <X className="w-5 h-5" />
          </button>
        </div>

        {items.length === 0 ? (
          <div className="flex-1 flex flex-col items-center justify-center text-center px-8 gap-4">
            <ShoppingBag className="w-12 h-12 text-[#C9CACB]" strokeWidth={1} />
            <p className="text-[#777777]">Il tuo carrello è vuoto.</p>
            <button
              onClick={() => {
                setOpen(false);
                navigate("/prodotti");
              }}
              className="mt-2 bg-[#101213] text-white px-6 py-3 text-sm font-medium hover:bg-[#2E3192] transition-colors"
            >
              Esplora le collezioni
            </button>
          </div>
        ) : (
          <>
            <div className="flex-1 overflow-y-auto px-6 py-4 space-y-5 no-scrollbar">
              {items.map((i) => (
                <div key={i.product_id} data-testid="cart-item-row" className="flex gap-4">
                  <div className="w-20 h-24 bg-[#F4F4F4] overflow-hidden shrink-0">
                    {i.image && <img src={i.image} alt={i.name} className="w-full h-full object-cover" />}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex justify-between gap-2">
                      <div className="min-w-0">
                        <p className="eyebrow text-[0.6rem] text-[#2E3192]">{i.collection}</p>
                        <p className="font-medium text-sm truncate">{i.name}</p>
                        <p className="text-xs text-[#777777]">{i.format}</p>
                      </div>
                      <button onClick={() => removeItem(i.product_id)} className="text-[#9A9C9F] hover:text-[#2E3192] shrink-0" aria-label="Rimuovi">
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                    <div className="flex items-center justify-between mt-2">
                      <div className="flex items-center border border-[#E4E4E4] bg-white">
                        <button onClick={() => updateQty(i.product_id, i.quantity - 1)} className="px-2 py-1.5 hover:bg-[#F4F4F4]" data-testid="cart-qty-decrease">
                          <Minus className="w-3.5 h-3.5" />
                        </button>
                        <span className="px-3 text-sm min-w-[2rem] text-center">{i.quantity}</span>
                        <button onClick={() => updateQty(i.product_id, i.quantity + 1)} className="px-2 py-1.5 hover:bg-[#F4F4F4]" data-testid="cart-qty-increase">
                          <Plus className="w-3.5 h-3.5" />
                        </button>
                      </div>
                      <span className="font-semibold text-sm">{eur(i.price * i.quantity)}</span>
                    </div>
                  </div>
                </div>
              ))}
            </div>

            <div className="border-t border-[#E4E4E4] px-6 py-5 space-y-3 bg-[#FFFFFF]">
              <div className="flex justify-between text-sm">
                <span className="text-[#777777]">Subtotale</span>
                <span className="font-semibold">{eur(subtotal)}</span>
              </div>
              <div className="flex justify-between text-xs text-[#777777]">
                <span>Peso stimato</span>
                <span>{weight.toFixed(1)} kg</span>
              </div>
              <p className="text-xs text-[#777777]">Spedizione calcolata al checkout.</p>
              <button
                data-testid="cart-checkout-button"
                onClick={goCheckout}
                className="w-full bg-[#2E3192] text-white py-4 text-sm font-semibold tracking-wide hover:bg-[#23266F] transition-colors"
              >
                Procedi al checkout
              </button>
            </div>
          </>
        )}
      </aside>
    </>
  );
};
