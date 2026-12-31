# RDM Seestar Photometry

Applicazione desktop Python (PyQt6 + Matplotlib) con tema **Obsidian / Neon** per aprire le cartelle `_sub` prodotte da **ZWO Seestar** (S50 / S50 Pro / S30 / S30 Pro), visualizzare le curve di luce fotometriche ed esportarle in PDF.

## Funzionalità principali

- **Lettura veloce dei CSV Seestar `_sub`:** analizza in pochi secondi centinaia o migliaia di file `Magnitude_*.csv` (singoli frame, riepiloghi e blocchi `refData:`), aggregando la stella target e tutte le stelle di campo/riferimento per nome o coordinate RA/Dec.
- **Ricalcolo differenziale fotogramma per fotogramma:**
  - **Ensemble locale automatico** sulle 8 stelle costanti più vicine sul sensore (elimina velature, gradienti locali e vignettatura al bordo).
  - **Singola stella di confronto** selezionabile tra le stelle più vicine ordinate per distanza angolare.
- **Analisi transiti esoplanetari e stelle variabili:**
  - **Media mobile robusta** (con scarto outlier `> 3σ MAD`, finestra regolabile `5–45 min`) e calcolo automatico di $\Delta m$ e variazione di flusso in `%`.
  - **Amplificazione asse Y (zoom sul trend)** per evidenziare anche transiti dell'1–2%.
  - **Doppio asse verticale:** Magnitudine (sinistra, invertita) + **Flusso relativo (%)** (destra, `100%` sulla media).
  - **Orari attesi di ingresso e uscita** dell'esopianeta disegnati come linee verticali tratteggiate.
  - **Asse X flessibile:** Ora UTC, Ora locale del PC o Giorno Giuliano (JD).
- **Esportazione PDF & Salvataggio sessione JSON:**
  - Esporta la curva di luce in **PDF A4 orizzontale (300 DPI)** su sfondo bianco pronto per la stampa, con statistiche e impostazioni attive.
  - Salva automaticamente accanto al PDF un file **`.json`** con tutti i parametri (nome oggetto/esopianeta, cartella, stella, ensemble/confronto, opzioni e orari di transito), ricaricabile in un clic tramite **Carica salvataggio (.json)...**.

## Download Windows (.exe standalone)

Scarica l'eseguibile pronto all'uso (non richiede Python) dalla pagina **[GitHub Releases](https://github.com/qsecofr76/RdmSeestarPhotometry/releases/latest)**:
- `RDMSeestarPhotometry.exe`
- `SHA256SUMS.txt`

## Installazione da sorgenti (Windows)

```powershell
git clone https://github.com/qsecofr76/RdmSeestarPhotometry.git
cd RdmSeestarPhotometry
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

Per avviare l'applicazione fai doppio clic su `Avvia_RDMSeestarPhotometry.bat` oppure esegui:

```powershell
.\.venv\Scripts\python.exe app.py
```

## Test

```powershell
$env:QT_QPA_PLATFORM="offscreen"
.\.venv\Scripts\python.exe -m pytest -v
```
