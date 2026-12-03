# Pubblicazione v1.1.0: un unico sito React (senza sottodominio)

Situazione di partenza: WordPress sulla radice di ceramicaincontro.it, negozio in `/store`.
WordPress NON si sposta: resta installato per `/wp-admin` e per l'invio email del negozio.

## Fase 1: collaudo in ceramicaincontro.it/nuovo/ (noindex)
```
cd frontend
REACT_APP_SITE_BASE=/nuovo npm run build      # (su Windows: set REACT_APP_SITE_BASE=/nuovo)
```
Il comando crea `build/` e `build/site/`.
- Copia il contenuto di `build/site/` (con `.htaccess`) in una nuova cartella `/nuovo` del sito.
- Home, Smusso, Battiscopa, Moon Spots, Chi siamo, Contatti sono visibili su `ceramicaincontro.it/nuovo/…`.
- Il negozio resta quello attuale finché non copi il nuovo (passo successivo).
- Il negozio nuovo (colori, intestazione, mini banner) si pubblica copiando `build/` (senza `site/`)
  in `/store`. **Prima fai il backup della cartella `/store` attuale.**

## Fase 2: scambio (le pagine alla radice)
```
cd frontend
npm run build                                  # senza REACT_APP_SITE_BASE
```
1. Backup del `.htaccess` della radice.
2. Copia `build/site/*` (incluso `.htaccess`, `robots.txt`, `sitemap.xml`) nella radice.
   Il `.htaccess` nuovo sostituisce il blocco WordPress e lascia passare `wp-admin`, `wp-json`, `wp-content`.
3. Ricopia `build/` (senza `site/`) in `/store`, perché i link del menu ora puntano alla radice.
4. Controlla `WP_MAIL_RELAY_URL` con un ordine di prova (email in arrivo).
5. Verifica i 301 dei vecchi indirizzi (sezione 1 di `deploy/root.htaccess`) con Search Console e invia `sitemap.xml`.

## Esperienza finale
- `/` Home · `/smusso` · `/battiscopa` · `/moon-spots` · `/chi-siamo` · `/contatti`
- `/store` → 301 su `/store/prodotti` (catalogo con mini banner)
- Intestazione, piè di pagina e Glaze uguali su tutto il sito.
- Il passaggio tra sito e negozio ricarica la pagina (sono due aree dello stesso progetto React).
