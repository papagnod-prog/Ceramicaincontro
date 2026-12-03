import { useEffect, useRef, useState } from "react";

/**
 * Carrellata a scorrimento verticale (come sul vecchio sito): una foto alla volta,
 * pallini a destra, cambio automatico ogni 3 secondi (si ferma al passaggio del mouse
 * e se l'utente ha chiesto di ridurre le animazioni).
 */
export default function VerticalCarousel({ slides, label, interval = 3000 }) {
  const [i, setI] = useState(0);
  const paused = useRef(false);
  const n = slides.length;

  useEffect(() => {
    if (n < 2 || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return undefined;
    const t = setInterval(() => { if (!paused.current) setI((v) => (v + 1) % n); }, interval);
    return () => clearInterval(t);
  }, [n, interval]);

  return (
    <div
      role="region"
      aria-roledescription="carosello"
      aria-label={label}
      data-testid="vertical-carousel"
      className="relative w-full overflow-hidden bg-[#F4F4F4] aspect-[1024/250]"
      onMouseEnter={() => { paused.current = true; }}
      onMouseLeave={() => { paused.current = false; }}
    >
      <div className="absolute inset-0 transition-transform duration-500 ease-out" style={{ transform: `translateY(-${i * 100}%)` }}>
        {slides.map((s, k) => (
          <div key={s.src} className="relative w-full h-full" aria-hidden={k !== i}>
            <img src={s.src} alt={s.alt} loading={k === 0 ? "eager" : "lazy"} className="w-full h-full object-cover" />
            {s.caption && (
              <span className="absolute left-4 bottom-4 bg-black/55 text-white text-sm px-3 py-1 rounded-full">{s.caption}</span>
            )}
          </div>
        ))}
      </div>
      <div className="absolute right-3 top-1/2 -translate-y-1/2 flex flex-col gap-2">
        {slides.map((s, k) => (
          <button
            key={s.src}
            type="button"
            onClick={() => setI(k)}
            aria-label={`Vai alla foto ${k + 1} di ${n}`}
            aria-current={k === i}
            className={`w-3 h-3 rounded-full border border-white/80 transition-colors ${k === i ? "bg-white" : "bg-white/30 hover:bg-white/70"}`}
          />
        ))}
      </div>
    </div>
  );
}
