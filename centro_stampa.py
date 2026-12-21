"""Centro stampa di AI Toner Saver.

La stampante virtuale «AI Toner Saver» diventa la stampante del PC: ogni programma
stampa lì, e da qui si decide cosa arriva alle stampanti vere (quale, quante copie,
fronte/retro, pulito per risparmiare toner oppure originale a colori). Qui si vedono
anche lo stato delle stampanti vere e i lavori in coda, senza il programma di Windows.

Le operazioni di Windows passano da PowerShell e da printui.dll, già presenti nel
sistema; i nomi delle stampanti viaggiano nelle variabili d'ambiente, mai dentro
il testo dei comandi.
"""
import json
import os
import subprocess
import sys
import threading
from dataclasses import dataclass, asdict
from pathlib import Path

import fitz
import numpy as np
from PySide6.QtCore import Qt, QObject, Signal, QRectF, QTimer
from PySide6.QtGui import QImage, QPainter, QPageSize
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QGroupBox, QLabel, QPushButton,
                               QTableWidget, QTableWidgetItem, QAbstractItemView, QHeaderView, QComboBox,
                               QSpinBox, QCheckBox, QRadioButton, QButtonGroup, QMessageBox, QWidget)

NOME_VIRTUALE = 'AI Toner Saver'
VERSIONE_APP = ''                     # impostata da app.py
PAGINA_RELEASE = 'https://github.com/BITNBIT/ai-toner-saver/releases/latest'
WINDOWS = sys.platform == 'win32'
NO_FINESTRA = 0x08000000 if WINDOWS else 0          # CREATE_NO_WINDOW: niente finestre nere

# Stampanti che non producono carta: non si propongono come uscita.
VIRTUALI = ('ai toner saver', 'microsoft print to pdf', 'microsoft xps document writer', 'onenote', 'fax',
            'pdf', 'xps', 'snagit', 'send to', 'invia a')

STATI = {
    'normal': 'Pronta', 'paused': 'In pausa', 'error': 'Errore', 'pendingdeletion': 'In eliminazione',
    'paperjam': 'Carta inceppata', 'paperout': 'Carta esaurita', 'manualfeed': 'Alimentazione manuale',
    'paperproblem': 'Problema con la carta', 'offline': 'Non in linea', 'ioactive': 'In comunicazione',
    'busy': 'Occupata', 'printing': 'Sta stampando', 'outputbinfull': 'Vassoio di uscita pieno',
    'notavailable': 'Non disponibile', 'waiting': 'In attesa', 'processing': 'In elaborazione',
    'initialization': 'Si sta avviando', 'initializing': 'Si sta avviando', 'warmingup': 'Si sta scaldando',
    'tonerlow': 'Toner quasi finito', 'notoner': 'Toner esaurito', 'pagepunt': 'Pagina non stampabile',
    'userintervention': 'Serve un intervento', 'outofmemory': 'Memoria esaurita', 'dooropen': 'Sportello aperto',
    'serverunknown': 'Server sconosciuto', 'powersave': 'Risparmio energetico',
    # stati dei lavori
    'spooling': 'In preparazione', 'deleting': 'In annullamento', 'deleted': 'Annullato', 'printed': 'Stampato',
    'completed': 'Completato', 'restart': 'Da ripetere', 'retained': 'Trattenuto', 'blocked': 'Bloccato',
    'sent': 'Inviato', 'complete': 'Completato', 'none': 'In coda',
}
PROBLEMI = {'error', 'paperjam', 'paperout', 'paperproblem', 'offline', 'notavailable', 'notoner',
            'userintervention', 'outofmemory', 'dooropen', 'paused', 'outputbinfull', 'blocked'}

ARRIVI = [('anteprima', 'Apri l\'anteprima e aspetta me (consigliato)'),
          ('pulisci_stampa', 'Pulisci e stampa subito sulla stampante scelta'),
          ('originale', 'Inoltra l\'originale, senza modifiche, sulla stampante scelta')]
FRONTE_RETRO = [('no', 'Solo fronte'), ('lungo', 'Fronte/retro (lato lungo)'), ('corto', 'Fronte/retro (lato corto)')]


def e_virtuale(nome: str) -> bool:
    n = (nome or '').lower()
    return any(v in n for v in VIRTUALI)


def _chiave(testo):
    return str(testo or '').replace(' ', '').replace('_', '').lower()


def stato_it(stato) -> str:
    parti = [p.strip() for p in str(stato or '').replace('|', ',').split(',') if p.strip()]
    return ', '.join(STATI.get(_chiave(p), p) for p in parti) or 'Pronta'


def ha_problemi(stato) -> bool:
    return any(_chiave(p) in PROBLEMI for p in str(stato or '').replace('|', ',').split(','))


# --------------------------------------------------------------------------- profilo

@dataclass
class Profilo:
    stampante: str = ''              # stampante vera di uscita
    copie: int = 1
    fronte_retro: str = 'no'
    colore_originale: bool = True    # l'inoltro dell'originale conserva i colori
    arrivo: str = 'anteprima'        # cosa fare quando arriva una stampa sulla stampante virtuale
    resta_attivo: bool = True        # chiudendo la finestra resta vicino all'orologio

    @classmethod
    def carica(cls, impostazioni):
        p = cls()
        for k, v in asdict(p).items():
            grezzo = impostazioni.value('centro/' + k, v)
            if isinstance(v, bool):
                grezzo = str(grezzo).lower() in ('true', '1')
            elif isinstance(v, int):
                try:
                    grezzo = max(1, min(99, int(grezzo)))
                except (TypeError, ValueError):
                    grezzo = v
            setattr(p, k, grezzo)
        if p.arrivo not in dict(ARRIVI):
            p.arrivo = 'anteprima'
        if p.fronte_retro not in dict(FRONTE_RETRO):
            p.fronte_retro = 'no'
        return p

    def salva(self, impostazioni):
        for k, v in asdict(self).items():
            impostazioni.setValue('centro/' + k, v)


# --------------------------------------------------------------------------- stampa vera

def stampanti_qt():
    return [p.printerName() for p in QPrinterInfo.availablePrinters()]


def stampanti_uscita():
    return [n for n in stampanti_qt() if not e_virtuale(n)]


def prepara_stampante(nome: str, profilo: Profilo, colore: bool = False, titolo: str = 'AI Toner Saver'):
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setDocName(titolo)
    if nome:
        printer.setPrinterName(nome)
    printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    printer.setCopyCount(max(1, int(profilo.copie)))
    printer.setDuplex({'lungo': QPrinter.DuplexMode.DuplexLongSide,
                       'corto': QPrinter.DuplexMode.DuplexShortSide}.get(profilo.fronte_retro,
                                                                         QPrinter.DuplexMode.DuplexNone))
    printer.setColorMode(QPrinter.ColorMode.Color if colore else QPrinter.ColorMode.GrayScale)
    # Il foglio contiene già i suoi margini: si disegna sulla carta intera, così i
    # millimetri restano veri.
    printer.setFullPage(True)
    return printer


def immagini_documento(document, colore=False, dpi=300):
    """Pagine di un documento PyMuPDF come QImage pronte per la carta A4 verticale."""
    for page in document:
        pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB if colore else fitz.csGRAY, alpha=False)
        canali = 3 if colore else 1
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, :pix.width * canali]
        if colore:
            arr = arr.reshape(pix.height, pix.width, 3)
        if pix.width > pix.height:                      # foglio orizzontale su carta verticale
            arr = np.rot90(arr, 1)
        arr = np.ascontiguousarray(arr)
        formato = QImage.Format.Format_RGB888 if colore else QImage.Format.Format_Grayscale8
        yield QImage(arr.data, arr.shape[1], arr.shape[0], arr.strides[0], formato).copy()


def disegna(printer: QPrinter, immagini) -> int:
    painter = QPainter()
    if not painter.begin(printer):
        raise RuntimeError('La stampante non ha accettato il lavoro: controlla che sia accesa e collegata.')
    fogli = 0
    try:
        for img in immagini:
            if fogli:
                printer.newPage()
            rect = printer.paperRect(QPrinter.Unit.DevicePixel)
            fit = img.size().scaled(rect.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
            left = rect.x() + (rect.width() - fit.width()) / 2
            top = rect.y() + (rect.height() - fit.height()) / 2
            painter.drawImage(QRectF(left, top, fit.width(), fit.height()), img)
            fogli += 1
    finally:
        painter.end()
    return fogli


def stampa_documento(document, nome: str, profilo: Profilo, colore=False, titolo='AI Toner Saver') -> int:
    if not nome:
        raise RuntimeError('Scegli la stampante di uscita nel Centro stampa.')
    printer = prepara_stampante(nome, profilo, colore, titolo)
    if not printer.isValid():
        raise RuntimeError(f'La stampante «{nome}» non è disponibile in Windows.')
    return disegna(printer, immagini_documento(document, colore))


def stampa_pdf(percorso, nome: str, profilo: Profilo) -> int:
    """Inoltro dell'originale: il PDF arrivato dalla stampante virtuale va così com'è."""
    with fitz.open(str(percorso)) as document:
        return stampa_documento(document, nome, profilo, colore=profilo.colore_originale,
                                titolo='AI Toner Saver - ' + Path(percorso).stem)


# --------------------------------------------------------------------------- Windows

def _powershell(script: str, env=None, timeout=20) -> str:
    if not WINDOWS:
        raise RuntimeError('Disponibile solo su Windows.')
    ambiente = dict(os.environ)
    ambiente.update(env or {})
    r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command',
                        '[Console]::OutputEncoding=[Text.Encoding]::UTF8;' + script],
                       capture_output=True, timeout=timeout, env=ambiente, creationflags=NO_FINESTRA)
    testo = r.stdout.decode('utf-8', 'replace').strip()
    if r.returncode != 0 and not testo:
        raise RuntimeError(r.stderr.decode('utf-8', 'replace').strip()[:300] or 'Comando di Windows non riuscito.')
    return testo


PS_STAMPANTI = r'''
$ErrorActionPreference = 'SilentlyContinue'
$def = (Get-CimInstance Win32_Printer -Filter 'Default=TRUE').Name
$lista = @(Get-Printer | ForEach-Object { [pscustomobject]@{
  nome = $_.Name; stato = [string]$_.PrinterStatus; lavori = [int]$_.JobCount; porta = [string]$_.PortName;
  driver = [string]$_.DriverName; condivisa = [bool]$_.Shared } })
[pscustomobject]@{ predefinita = $def; stampanti = $lista } | ConvertTo-Json -Depth 3 -Compress
'''

PS_LAVORI = r'''
$ErrorActionPreference = 'SilentlyContinue'
@(Get-PrintJob -PrinterName $env:RW_STAMPANTE | ForEach-Object { [pscustomobject]@{
  id = [int]$_.Id; documento = [string]$_.DocumentName; stato = [string]$_.JobStatus; pagine = [int]$_.TotalPages;
  utente = [string]$_.UserName; inviato = $(if ($_.SubmittedTime) { $_.SubmittedTime.ToString('dd/MM HH:mm') } else { '' }) } }) |
  ConvertTo-Json -Depth 2 -Compress
'''

PS_ANNULLA = r"Remove-PrintJob -PrinterName $env:RW_STAMPANTE -ID ([int]$env:RW_LAVORO) -ErrorAction Stop; 'ok'"

PS_PREDEFINITA = r'''
$ErrorActionPreference = 'Stop'
# Windows non deve più scegliere da solo la stampante predefinita.
Set-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Windows' -Name LegacyDefaultPrinterMode -Value 1 -Type DWord
(New-Object -ComObject WScript.Network).SetDefaultPrinter($env:RW_STAMPANTE)
'ok'
'''

PS_AVVIO = r'''
$ErrorActionPreference = 'Stop'
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'AI Toner Saver.lnk'
if ($env:RW_ATTIVA -eq '1') {
  $s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
  $s.TargetPath = $env:RW_PROGRAMMA; $s.Arguments = $env:RW_ARGOMENTI; $s.WorkingDirectory = $env:RW_CARTELLA
  $s.IconLocation = $env:RW_ICONA; $s.WindowStyle = 7; $s.Description = 'AI Toner Saver - stampante virtuale'
  $s.Save()
} elseif (Test-Path $link) { Remove-Item $link }
'ok'
'''


def _lista(dati):
    if dati is None:
        return []
    return dati if isinstance(dati, list) else [dati]


def leggi_stampanti(testo: str) -> dict:
    dati = json.loads(testo) if testo else {}
    stampanti = []
    for s in _lista(dati.get('stampanti')):
        if not isinstance(s, dict) or not s.get('nome'):
            continue
        stampanti.append({'nome': str(s['nome']), 'stato': str(s.get('stato') or 'Normal'),
                          'lavori': int(s.get('lavori') or 0), 'porta': str(s.get('porta') or ''),
                          'driver': str(s.get('driver') or ''), 'virtuale': e_virtuale(str(s['nome']))})
    return {'predefinita': str(dati.get('predefinita') or ''), 'stampanti': stampanti}


def leggi_lavori(testo: str) -> list:
    out = []
    for j in _lista(json.loads(testo) if testo else None):
        if isinstance(j, dict) and 'id' in j:
            out.append({'id': int(j['id']), 'documento': str(j.get('documento') or ''),
                        'stato': str(j.get('stato') or ''), 'pagine': int(j.get('pagine') or 0),
                        'utente': str(j.get('utente') or ''), 'inviato': str(j.get('inviato') or '')})
    return out


def elenco_stampanti() -> dict:
    if not WINDOWS:
        predef = QPrinterInfo.defaultPrinterName()
        return {'predefinita': predef, 'stampanti': [
            {'nome': n, 'stato': '', 'lavori': 0, 'porta': '', 'driver': '', 'virtuale': e_virtuale(n)}
            for n in stampanti_qt()]}
    return leggi_stampanti(_powershell(PS_STAMPANTI))


def lavori(nome: str) -> list:
    return leggi_lavori(_powershell(PS_LAVORI, {'RW_STAMPANTE': nome}))


def annulla_lavoro(nome: str, lavoro: int):
    _powershell(PS_ANNULLA, {'RW_STAMPANTE': nome, 'RW_LAVORO': str(int(lavoro))})


def imposta_predefinita(nome: str):
    _powershell(PS_PREDEFINITA, {'RW_STAMPANTE': nome})


def cartella_esecutore():
    """pythonw.exe accanto all'interprete in uso: avvio senza finestra nera."""
    exe = Path(sys.executable)
    w = exe.with_name('pythonw.exe')
    return w if w.exists() else exe


def link_avvio() -> Path:
    base = Path(os.environ.get('APPDATA', str(Path.home()))) / 'Microsoft' / 'Windows' / 'Start Menu' / 'Programs' / 'Startup'
    return base / 'AI Toner Saver.lnk'


def avvio_automatico_attivo() -> bool:
    return WINDOWS and link_avvio().exists()


def imposta_avvio_automatico(attivo: bool, script: Path, icona: Path):
    _powershell(PS_AVVIO, {'RW_ATTIVA': '1' if attivo else '0', 'RW_PROGRAMMA': str(cartella_esecutore()),
                           'RW_ARGOMENTI': f'"{script}" --sfondo', 'RW_CARTELLA': str(script.parent),
                           'RW_ICONA': str(icona)})


def printui(opzione: str, nome: str):
    """Finestre di Windows: /e preferenze di stampa, /o coda, /k pagina di prova."""
    if not WINDOWS:
        raise RuntimeError('Disponibile solo su Windows.')
    subprocess.Popen(['rundll32', 'printui.dll,PrintUIEntry', opzione, '/n', nome], creationflags=NO_FINESTRA)


# --------------------------------------------------------------------------- finestra

class _Ponte(QObject):
    pronto = Signal(object, object)          # (dati, errore)


def in_sfondo(funzione, al_termine):
    """Esegue una funzione lenta (PowerShell) senza bloccare la finestra."""
    ponte = _Ponte()
    ponte.pronto.connect(al_termine)

    def lavoro():
        try:
            ponte.pronto.emit(funzione(), None)
        except Exception as exc:          # noqa: BLE001 - l'errore va mostrato all'utente
            ponte.pronto.emit(None, str(exc))
    threading.Thread(target=lavoro, daemon=True).start()
    return ponte


def _numeri_versione(testo):
    import re
    m = re.match(r'^\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?', str(testo or ''))
    return tuple(int(x or 0) for x in m.groups()) if m else None


def piu_nuova(candidata, attuale) -> bool:
    a, b = _numeri_versione(candidata), _numeri_versione(attuale)
    return bool(a and b and a > b)


def ultima_versione(timeout=12) -> str:
    """Solo quando l'utente preme «Cerca aggiornamenti»: legge la pagina pubblica delle release."""
    import urllib.request
    req = urllib.request.Request('https://api.github.com/repos/BITNBIT/ai-toner-saver/releases/latest',
                                 headers={'User-Agent': f'AI-Toner-Saver/{VERSIONE_APP}',
                                          'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return str(json.loads(r.read(500_000).decode('utf-8')).get('tag_name', '')).lstrip('vV')


class CodaDialog(QDialog):
    def __init__(self, nome, parent=None):
        super().__init__(parent)
        self.nome = nome
        self.setWindowTitle('Coda di ' + nome)
        self.resize(720, 380)
        v = QVBoxLayout(self)
        self.tabella = QTableWidget(0, 5)
        self.tabella.setHorizontalHeaderLabels(['Documento', 'Stato', 'Pagine', 'Utente', 'Inviato'])
        self.tabella.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tabella.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabella.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        v.addWidget(self.tabella, 1)
        self.info = QLabel('')
        v.addWidget(self.info)
        riga = QHBoxLayout()
        for testo, fn in (('Aggiorna', self.aggiorna), ('Annulla il lavoro selezionato', self.annulla),
                          ('Apri la coda di Windows', lambda: self._prova(lambda: printui('/o', self.nome)))):
            b = QPushButton(testo)
            b.setObjectName('ghost')
            b.clicked.connect(fn)
            riga.addWidget(b)
        riga.addStretch(1)
        chiudi = QPushButton('Chiudi')
        chiudi.clicked.connect(self.accept)
        riga.addWidget(chiudi)
        v.addLayout(riga)
        self.lavori = []
        self.aggiorna()

    def _prova(self, fn):
        try:
            fn()
        except Exception as exc:          # noqa: BLE001
            QMessageBox.warning(self, 'Operazione non riuscita', str(exc))

    def aggiorna(self):
        self.info.setText('Lettura della coda…')
        self._ponte = in_sfondo(lambda: lavori(self.nome), self._mostra)

    def _mostra(self, dati, errore):
        if errore:
            self.info.setText('Coda non leggibile: ' + errore)
            return
        self.lavori = dati or []
        self.tabella.setRowCount(len(self.lavori))
        for r, j in enumerate(self.lavori):
            for c, v in enumerate((j['documento'], stato_it(j['stato']), j['pagine'] or '', j['utente'], j['inviato'])):
                self.tabella.setItem(r, c, QTableWidgetItem(str(v)))
        self.info.setText(f'{len(self.lavori)} lavori in coda.' if self.lavori else 'Nessun lavoro in coda.')

    def annulla(self):
        r = self.tabella.currentRow()
        if r < 0 or r >= len(self.lavori):
            return
        j = self.lavori[r]
        if QMessageBox.question(self, 'Annulla stampa', f'Annullare «{j["documento"]}»?') != QMessageBox.StandardButton.Yes:
            return
        self._prova(lambda: annulla_lavoro(self.nome, j['id']))
        QTimer.singleShot(800, self.aggiorna)


class CentroStampa(QDialog):
    """Pannello unico: stampante virtuale, stampanti vere, cosa fare quando arriva una stampa."""

    def __init__(self, finestra, profilo: Profilo, cartella_app: Path, in_ascolto: bool):
        super().__init__(finestra)
        self.finestra = finestra
        self.profilo = profilo
        self.cartella_app = Path(cartella_app)
        self.in_ascolto = in_ascolto
        self.dati = {'predefinita': '', 'stampanti': []}
        self.setWindowTitle('Centro stampa')
        self.resize(880, 780)
        v = QVBoxLayout(self)
        titolo = QLabel('<b style="font-size:14pt">Centro stampa</b><br>'
                        '<span style="color:#93a7c4">Stampa da qualsiasi programma su «AI Toner Saver»: '
                        'da qui decidi cosa arriva alle stampanti vere.</span>')
        v.addWidget(titolo)

        # --- stampante virtuale
        g = QGroupBox('Stampante AI Toner Saver')
        gl = QGridLayout(g)
        self.stato_virtuale = QLabel('')
        self.stato_virtuale.setWordWrap(True)
        gl.addWidget(self.stato_virtuale, 0, 0, 1, 4)
        self.b_installa = self._bottone('Installa o ripara…', self.installa)
        self.b_predefinita = self._bottone('Rendila la stampante predefinita', self.rendi_predefinita)
        self.b_prova_virtuale = self._bottone('Stampa di prova', lambda: self._azione(lambda: printui('/k', NOME_VIRTUALE)))
        gl.addWidget(self.b_installa, 1, 0)
        gl.addWidget(self.b_predefinita, 1, 1)
        gl.addWidget(self.b_prova_virtuale, 1, 2)
        self.c_avvio = QCheckBox('Avvia con Windows e resta vicino all\'orologio, pronta a ricevere le stampe')
        self.c_avvio.setChecked(avvio_automatico_attivo())
        self.c_avvio.toggled.connect(self.cambia_avvio)
        gl.addWidget(self.c_avvio, 2, 0, 1, 4)
        self.c_attivo = QCheckBox('Chiudendo la finestra resta attiva in background')
        self.c_attivo.setChecked(profilo.resta_attivo)
        gl.addWidget(self.c_attivo, 3, 0, 1, 4)
        v.addWidget(g)

        # --- stampanti vere
        g = QGroupBox('Le tue stampanti')
        gv = QVBoxLayout(g)
        self.tabella = QTableWidget(0, 4)
        self.tabella.setHorizontalHeaderLabels(['Stampante', 'Stato', 'In coda', 'Collegamento'])
        self.tabella.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tabella.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabella.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabella.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabella.itemDoubleClicked.connect(lambda _i: self.usa_selezionata())
        self.tabella.setMinimumHeight(170)
        self.tabella.verticalHeader().setVisible(False)
        gv.addWidget(self.tabella, 1)
        riga = QHBoxLayout()
        for testo, fn in (('Usa per stampare', self.usa_selezionata), ('Coda…', self.apri_coda),
                          ('Preferenze…', lambda: self._sulla_selezionata('/e')),
                          ('Pagina di prova', lambda: self._sulla_selezionata('/k')), ('Aggiorna', self.aggiorna)):
            riga.addWidget(self._bottone(testo, fn))
        riga.addStretch(1)
        gv.addLayout(riga)
        self.info = QLabel('')
        self.info.setStyleSheet('color:#93a7c4')
        gv.addWidget(self.info)
        v.addWidget(g, 1)

        # --- arrivo delle stampe
        g = QGroupBox('Quando stampi su «AI Toner Saver»')
        gl = QGridLayout(g)
        self.gruppo_arrivo = QButtonGroup(self)
        for i, (chiave, testo) in enumerate(ARRIVI):
            r = QRadioButton(testo)
            r.setProperty('chiave', chiave)
            r.setChecked(chiave == profilo.arrivo)
            self.gruppo_arrivo.addButton(r, i)
            gl.addWidget(r, i, 0, 1, 4)
        gl.addWidget(QLabel('Stampante di uscita:'), 3, 0)
        self.uscita = QComboBox()
        gl.addWidget(self.uscita, 3, 1, 1, 3)
        gl.addWidget(QLabel('Copie:'), 4, 0)
        self.copie = QSpinBox()
        self.copie.setRange(1, 99)
        self.copie.setValue(profilo.copie)
        gl.addWidget(self.copie, 4, 1)
        self.fronte_retro = QComboBox()
        for chiave, testo in FRONTE_RETRO:
            self.fronte_retro.addItem(testo, chiave)
        self.fronte_retro.setCurrentIndex(max(0, [k for k, _ in FRONTE_RETRO].index(profilo.fronte_retro)))
        gl.addWidget(self.fronte_retro, 4, 2)
        self.colore = QCheckBox('L\'originale inoltrato resta a colori')
        self.colore.setChecked(profilo.colore_originale)
        gl.addWidget(self.colore, 4, 3)
        nota = QLabel('Con «Pulisci e stampa subito» la pagina viene pulita con le impostazioni attuali della '
                      'finestra principale (modalità, intensità, impaginazione). Controlla la prima stampa.')
        nota.setWordWrap(True)
        nota.setStyleSheet('color:#c9a24a; font-size:9pt')
        gl.addWidget(nota, 5, 0, 1, 4)
        v.addWidget(g)

        fondo = QHBoxLayout()
        self.b_aggiorna = self._bottone('⟳ Cerca aggiornamenti', self.cerca_aggiornamenti)
        self.b_aggiorna.setToolTip('Controlla su GitHub se c\'è una versione nuova. Parte solo quando lo premi: '
                                   'i tuoi documenti non escono mai dal PC.')
        fondo.addWidget(self.b_aggiorna)
        fondo.addStretch(1)
        ok = QPushButton('Salva e chiudi')
        ok.setObjectName('good')
        ok.clicked.connect(self.accept)
        fondo.addWidget(ok)
        v.addLayout(fondo)

        for b in (self.b_installa, self.b_predefinita, self.b_prova_virtuale, self.c_avvio):
            b.setEnabled(WINDOWS)
        self._riempi_uscita(stampanti_uscita())
        self._aggiorna_virtuale()
        self.aggiorna()

    # ---------------------------------------------------------------- aiuti
    def _bottone(self, testo, fn):
        b = QPushButton(testo)
        b.setObjectName('ghost')
        b.clicked.connect(fn)
        return b

    def _azione(self, fn, dopo=None):
        try:
            fn()
        except Exception as exc:          # noqa: BLE001
            QMessageBox.warning(self, 'Operazione non riuscita', str(exc))
            return
        if dopo:
            QTimer.singleShot(1200, dopo)

    def _riempi_uscita(self, nomi):
        attuale = self.uscita.currentData() or self.profilo.stampante
        self.uscita.blockSignals(True)
        self.uscita.clear()
        self.uscita.addItem('(scegli una stampante)', '')
        for n in nomi:
            self.uscita.addItem(n, n)
        i = self.uscita.findData(attuale)
        self.uscita.setCurrentIndex(i if i >= 0 else 0)
        self.uscita.blockSignals(False)

    def _aggiorna_virtuale(self):
        nomi = stampanti_qt()
        installata = NOME_VIRTUALE in nomi
        predef = (self.dati.get('predefinita') or QPrinterInfo.defaultPrinterName()) == NOME_VIRTUALE
        righe = [('✔ Installata' if installata else '✖ Non installata: premi «Installa o ripara»'),
                 ('✔ È la stampante predefinita del PC' if predef else '• Non è la predefinita: i programmi '
                  'stampano altrove finché non la scegli o premi «Rendila la stampante predefinita»'),
                 ('✔ Pronta a ricevere (127.0.0.1:9100)' if self.in_ascolto else '✖ Ricezione non attiva: '
                  'la porta 9100 è occupata da un altro programma')]
        self.stato_virtuale.setText('<br>'.join(righe))
        self.b_predefinita.setEnabled(WINDOWS and installata and not predef)

    # ---------------------------------------------------------------- stampanti vere
    def aggiorna(self):
        self.info.setText('Lettura delle stampanti…')
        self._ponte = in_sfondo(elenco_stampanti, self._mostra)

    def _mostra(self, dati, errore):
        if errore:
            self.info.setText('Stato non disponibile: ' + errore)
            dati = {'predefinita': QPrinterInfo.defaultPrinterName(), 'stampanti': [
                {'nome': n, 'stato': '', 'lavori': 0, 'porta': '', 'virtuale': e_virtuale(n)} for n in stampanti_qt()]}
        self.dati = dati
        vere = [s for s in dati['stampanti'] if not s['virtuale']]
        self.tabella.setRowCount(len(vere))
        for r, s in enumerate(vere):
            nome = s['nome'] + ('   ← uscita' if s['nome'] == (self.uscita.currentData() or '') else '')
            celle = (nome, stato_it(s['stato']) if s['stato'] else '—', str(s['lavori']), s.get('porta', ''))
            for c, testo in enumerate(celle):
                item = QTableWidgetItem(testo)
                item.setData(Qt.ItemDataRole.UserRole, s['nome'])
                if c == 1 and ha_problemi(s['stato']):
                    item.setForeground(Qt.GlobalColor.yellow)
                self.tabella.setItem(r, c, item)
        self._riempi_uscita([s['nome'] for s in vere] or stampanti_uscita())
        if not errore:
            problemi = [s['nome'] for s in vere if ha_problemi(s['stato'])]
            self.info.setText(f'{len(vere)} stampanti. ' + ('Da controllare: ' + ', '.join(problemi) if problemi
                                                            else 'Nessun problema segnalato da Windows.'))
        self._aggiorna_virtuale()

    def _selezionata(self):
        r = self.tabella.currentRow()
        item = self.tabella.item(r, 0) if r >= 0 else None
        return item.data(Qt.ItemDataRole.UserRole) if item else ''

    def usa_selezionata(self):
        nome = self._selezionata()
        if nome:
            i = self.uscita.findData(nome)
            if i >= 0:
                self.uscita.setCurrentIndex(i)
            self._mostra(self.dati, None)

    def _sulla_selezionata(self, opzione):
        nome = self._selezionata()
        if not nome:
            QMessageBox.information(self, 'Centro stampa', 'Seleziona prima una stampante nell\'elenco.')
            return
        self._azione(lambda: printui(opzione, nome))

    def apri_coda(self):
        nome = self._selezionata()
        if nome:
            CodaDialog(nome, self).exec()
            self.aggiorna()

    # ---------------------------------------------------------------- stampante virtuale
    def installa(self):
        bat = self.cartella_app / 'INSTALLA_STAMPANTE.bat'
        if not bat.exists():
            QMessageBox.warning(self, 'File mancante', f'Non trovo {bat.name} nella cartella del programma.')
            return
        QMessageBox.information(self, 'Installazione', 'Windows chiederà il permesso di amministratore una sola '
                                'volta. Al termine premi «Aggiorna».')
        self._azione(lambda: os.startfile(str(bat)), self.aggiorna)

    def rendi_predefinita(self):
        self._azione(lambda: imposta_predefinita(NOME_VIRTUALE), self.aggiorna)

    def cambia_avvio(self, attivo):
        try:
            imposta_avvio_automatico(attivo, self.cartella_app / 'app.py', self.cartella_app / 'icona.ico')
        except Exception as exc:          # noqa: BLE001
            QMessageBox.warning(self, 'Operazione non riuscita', str(exc))
            self.c_avvio.blockSignals(True)
            self.c_avvio.setChecked(avvio_automatico_attivo())
            self.c_avvio.blockSignals(False)

    # ---------------------------------------------------------------- chiusura
    def cerca_aggiornamenti(self):
        self.b_aggiorna.setEnabled(False)
        self.b_aggiorna.setText('⟳ Controllo…')
        self._ponte_agg = in_sfondo(ultima_versione, self._esito_aggiornamenti)

    def _esito_aggiornamenti(self, versione, errore):
        self.b_aggiorna.setEnabled(True)
        self.b_aggiorna.setText('⟳ Cerca aggiornamenti')
        if errore:
            QMessageBox.information(self, 'Aggiornamenti', 'GitHub non raggiungibile adesso. Riprova più tardi.')
        elif piu_nuova(versione, VERSIONE_APP):
            r = QMessageBox.question(self, 'Aggiornamenti',
                                     f'È uscita la versione {versione} (hai la {VERSIONE_APP}).\n'
                                     'Apro la pagina di download?')
            if r == QMessageBox.StandardButton.Yes:
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QDesktopServices
                QDesktopServices.openUrl(QUrl(PAGINA_RELEASE))
        else:
            QMessageBox.information(self, 'Aggiornamenti', f'Hai già la versione più recente ({VERSIONE_APP}).')

    def accept(self):
        p = self.profilo
        p.stampante = self.uscita.currentData() or ''
        p.copie = self.copie.value()
        p.fronte_retro = self.fronte_retro.currentData()
        p.colore_originale = self.colore.isChecked()
        p.resta_attivo = self.c_attivo.isChecked()
        scelto = self.gruppo_arrivo.checkedButton()
        p.arrivo = scelto.property('chiave') if scelto else 'anteprima'
        if p.arrivo != 'anteprima' and not p.stampante:
            QMessageBox.warning(self, 'Manca la stampante', 'Per stampare o inoltrare da solo, scegli la stampante '
                                'di uscita.')
            return
        super().accept()


def avvisa_se_manca(widget: QWidget, profilo: Profilo) -> bool:
    if profilo.stampante and profilo.stampante in stampanti_qt():
        return True
    QMessageBox.information(widget, 'Centro stampa', 'Scegli prima la stampante di uscita nel Centro stampa.')
    return False
