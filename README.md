![AI Toner Saver: risparmia toner stampando PDF e foto di documenti](.github/copertina.png)

# AI Toner Saver 2.0: la stampante del tuo PC che fa risparmiare toner

**Diventa la stampante del PC.** Stampi da qualsiasi programma (Word, browser, PDF, foto) su
**«AI Toner Saver»**: vedi il foglio, lo pulisci e lo correggi, poi parte sulla stampante vera.
Da un'unica finestra scegli la stampante, le copie e il fronte/retro, vedi se è pronta o senza
carta e annulli i lavori in coda: niente più finestre di stampa diverse in ogni programma.

Pulisce PDF e foto di documenti per stampare in bianco e nero consumando meno toner:
toglie il fondo grigio delle foto, scontorna il foglio, raddrizza e impagina in A4.
Funziona tutto offline, sul computer (l'unico collegamento è il pulsante «Cerca aggiornamenti» del Centro stampa, solo quando lo premi). Per Windows 10/11, con qualsiasi stampante.

Developed by Vincenzo Ciccarelli | [BITNBIT.COM](https://bitnbit.com)

☕ Offrimi un caffè: https://buymeacoffee.com/bitnbit · YouTube: https://www.youtube.com/@bitnbit · Sito: https://bitnbit.com

*A virtual printer for Windows: print from any app to "AI Toner Saver", edit and clean the page,
then send it to your real printer from one print center (printer status, queue, copies, duplex).
Cleans up PDFs and phone photos of documents for black-and-white printing with less toner:
automatic page detection and perspective crop, background removal, deskew, A4 layout
(ID cards at real size). Offline, Windows, Python + PySide6. Interface in Italian.*

## Download e avvio
Dalla pagina **[Releases](https://github.com/BITNBIT/ai-toner-saver/releases/latest)** scegli:

**Versione portatile (consigliata)** — `AI_Toner_Saver_Portatile_v2.1.0.zip`
1. Estrai lo zip dove vuoi (anche su una chiavetta USB).
2. Doppio clic su **AVVIA.bat**. Fatto: Python e librerie sono già dentro, non serve installare nulla
   né internet.

Vive tutto nella sua cartella: impostazioni (`impostazioni.ini`) ed eventuale registro errori
restano lì. Per eliminarla basta cancellare la cartella.

**Versione leggera** — `AI_Toner_Saver_v2.1.0.zip` (o pulsante verde **Code ▸ Download ZIP**)
1. Installa [Python 3.11](https://www.python.org/downloads/) (spunta «Add python.exe to PATH»).
2. Estrai lo zip e fai doppio clic su **AVVIA.bat**. La prima volta scarica le librerie
   (qualche minuto, serve internet), poi si apre subito.

## Diventa la stampante del PC (novità 2.0)
1. Doppio clic su **INSTALLA_STAMPANTE.bat**. Rispondi a due domande:
   - *usarla come stampante predefinita?* **S** = ogni programma stampa già su AI Toner Saver;
   - *avviarla con Windows?* **S** = resta vicino all'orologio, pronta a ricevere.
   Windows chiede **una sola volta** il permesso di amministratore, solo per aggiungere la stampante.
2. Si apre il programma: premi **🖨 Centro stampa** e scegli la tua **stampante vera**.
3. Da adesso stampi come sempre, da qualsiasi programma. Nel Centro stampa decidi cosa succede:
   - **Anteprima e aspetta me** (consigliato): il foglio si apre, lo controlli e lo modifichi, poi
     **🖨 Stampa su …** lo manda in un clic sulla stampante scelta;
   - **Pulisci e stampa subito**: nessuna finestra, il foglio pulito va dritto alla stampante;
   - **Inoltra l'originale**: va sulla stampante vera così com'è, anche a colori (per le foto).

**Il Centro stampa** sostituisce i programmini delle stampanti e le finestre di Windows:
- tutte le tue stampanti con lo **stato vero** (pronta, non in linea, carta esaurita, toner quasi
  finito, sportello aperto…) e quanti lavori hanno in coda;
- **coda** di ogni stampante con **Annulla** sul lavoro bloccato;
- stampante di uscita, **copie**, **fronte/retro**, preferenze del driver e pagina di prova;
- rendi «AI Toner Saver» la predefinita o avviala con Windows con un clic.

Con la finestra chiusa il programma resta vicino all'orologio (icona): i lavori arrivano lo stesso e
un avviso ti dice dove sono andati. Per chiuderlo davvero: tasto destro sull'icona ▸ **Esci**.
Ctrl+Maiusc+P apre ancora la finestra di stampa classica, per scegliere un'altra stampante al volo.

Come funziona dentro: la stampante usa il driver PDF già integrato in Windows (nessun download,
nessuna firma digitale) su una porta locale **127.0.0.1:9100**, mai in rete. Se il programma è
chiuso i lavori restano in coda in Windows e arrivano all'avvio successivo, non si perdono.
**DISINSTALLA_STAMPANTE.bat** toglie stampante, porta e avvio automatico.
La prova completa (installazione, stampa da Windows, ricezione nel programma) gira su Windows
in [GitHub Actions](https://github.com/BITNBIT/ai-toner-saver/actions) a ogni modifica.

## Novità della 1.7
- **Tanti file insieme**: selezione multipla, intere cartelle, trascinamento nella finestra,
  PDF multipagina e TIFF multipagina. Elenco pagine con miniature: trascina per riordinare,
  togli la spunta per non stampare una pagina.
- **Scontorno automatico nuovo**: prova cinque strategie diverse (luminosità, colore del piano,
  carta bianca, bordi netti, bordi deboli) e sceglie quella con il bordo più continuo.
  Funziona anche con ombre forti, foglio bianco su tavolo chiaro, tessere su legno, scontrini.
  Se non è sicuro **non taglia nulla** e mostra l'avviso arancione «Controlla ora».
  Le scansioni non vengono mai ritagliate da sole.
- **Editor dei bordi** con 4 punti già posizionati da trascinare e lente d'ingrandimento
  (doppio clic su una pagina, oppure «Bordi…»). Vale anche per i PDF.
- **Impaginazione automatica**: i documenti riempiono l'A4 (verticale o orizzontale secondo il
  contenuto); le **tessere** (carta d'identità, patente, tessera sanitaria) vengono riconosciute e
  stampate **a grandezza reale**, fronte e retro sullo stesso foglio. Altre scelte: adatta all'A4,
  tessera a grandezza reale, larghezza personalizzata, 2 o 4 pagine per foglio.
- **Modalità automatica intelligente**: riconosce se la pagina è testo, testo e immagini o foto e
  regola la pulizia. Le foto del viso e le fasce colorate non vengono più cancellate.
- **Schiarisci zone piene**: alleggerisce l'interno di fasce nere, foto e riquadri pieni lasciando
  intatti testo e contorni (grande risparmio sui moduli con intestazioni nere).
- **Pagine vuote** riconosciute ed escluse da sole.
- **Componi il foglio a mano** sull'anteprima: trascina una pagina per spostarla, tira un angolo per
  ingrandirla o rimpicciolirla. «Duplica» (Ctrl+D) ne crea una copia sullo stesso foglio e «Aggiungi a
  qui» (o il trascinamento dall'elenco sul foglio) porta lì qualsiasi pagina importata: se manca
  spazio il foglio si ridispone da solo. La ✕ rossa o «Elimina» tolgono la pagina; Ctrl+Z annulla.
  Il menu «Stampa» offre scontrino 58 o 80 mm, tessera, A6, A5 o misura libera; «Automatica» annulla.
- **Ruota** ⟲ ⟳ e modalità diversa per singola pagina (tasto destro sulla pagina).
- **Salvataggio**: un unico PDF oppure un PDF per ogni file; i PDF in bianco e nero puro sono più leggeri.
- **Cartella automatica**: scegli una cartella; ogni PDF o foto copiato lì dentro viene pulito e
  salvato da solo nella sottocartella «Puliti».
- **Più veloce**: le pagine vengono elaborate in parallelo; ogni modifica alle impostazioni
  aggiorna subito l'anteprima, senza premere pulsanti.
- **Una sola finestra**: i file aperti da Esplora risorse, anche molti insieme, arrivano tutti
  nella finestra già aperta.
- Avvio senza finestra nera; le librerie si installano solo la prima volta.

## Integrazione con Windows (facoltativa)
**CONTEXT_MENU_INSTALLA.bat** aggiunge
   - tasto destro su file o cartelle ▸ Mostra altre opzioni ▸ «Ottimizza con AI Toner Saver»
   - tasto destro ▸ Invia a ▸ «AI Toner Saver» (comodo con molti file)
   - collegamento sul Desktop.
   **CONTEXT_MENU_RIMUOVI.bat** toglie tutto.

## Scorciatoie
Ctrl+O aggiungi file · Ctrl+S salva PDF · Ctrl+P stampa · Ctrl+Maiusc+P stampa su un'altra stampante · Ctrl+B bordi ·
Ctrl+L / Ctrl+R ruota · Ctrl+D duplica · Canc elimina pagina · Ctrl+Z annulla.

## Da sapere
- Controlla sempre l'anteprima: numeri, firme, timbri e testi piccoli.
- La copertura indicata è una stima sull'immagine, non una misura del toner consumato.
- I PDF esportati sono immagini (non testo selezionabile).
- Non usa la scheda video né modelli di intelligenza artificiale scaricati: lo scontorno e la
  pulizia sono algoritmi di visione artificiale.
- Non alterare dati e dettagli ufficiali dei documenti d'identità; un riflesso sulla foto
  non può essere ricostruito.
- In caso di errore i dettagli sono in `errori.log` nella cartella (versione portatile) oppure in
  `%LOCALAPPDATA%\AITonerSaver\errori.log` (versione leggera).
- Scrivono fuori dalla cartella solo l'integrazione con Windows (CONTEXT_MENU_INSTALLA.bat: menu del
  tasto destro, «Invia a», collegamento sul Desktop) e la stampante (INSTALLA_STAMPANTE.bat:
  stampante e porta, stampante predefinita, collegamento in Esecuzione automatica). Ognuna ha il suo
  file per toglierla.
- Nella stampa scegli A4 e scala 100% nel driver della stampante.

**Parole chiave / Keywords:** stampante virtuale Windows, risparmiare toner, stampare in bianco e nero,
pulire scansioni, foto documento da stampare, carta d'identità a grandezza reale, gestire stampanti
Windows, coda di stampa, annullare stampa bloccata, stampante predefinita, virtual printer Windows 11,
save toner, print PDF black and white, printer queue manager.
