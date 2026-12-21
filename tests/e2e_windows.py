"""Prova vera su Windows (GitHub Actions): stampa dal sistema sulla stampante virtuale
e controlla che il lavoro arrivi nell'app. Richiede la stampante già installata."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import centro_stampa as cs  # noqa: E402
import app as modulo  # noqa: E402

qapp = QApplication.instance() or QApplication([])
tmp = Path(tempfile.mkdtemp())
modulo.make_settings = lambda: QSettings(str(tmp / 'impostazioni.ini'), QSettings.Format.IniFormat)
modulo.MainWindow._received_dir = lambda self: tmp / 'ricevute'


def attendi(condizione, secondi):
    fine = time.time() + secondi
    while time.time() < fine:
        qapp.processEvents()
        if condizione():
            return True
        time.sleep(.1)
    return False


elenco = cs.elenco_stampanti()
nomi = [s['nome'] for s in elenco['stampanti']]
print('Stampanti viste da PowerShell:', nomi)
assert cs.NOME_VIRTUALE in nomi, 'la stampante virtuale non risulta installata'
assert cs.NOME_VIRTUALE in cs.stampanti_qt(), 'Qt non vede la stampante virtuale'

win = modulo.MainWindow()
assert win.sink is not None, 'porta 9100 non disponibile'
win.profilo.arrivo = 'anteprima'
r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(BASE / 'prova_stampa.ps1')],
                   capture_output=True, text=True, timeout=120)
print(r.stdout, r.stderr)
assert attendi(lambda: any((tmp / 'ricevute').glob('stampante_*.pdf')), 120), 'il lavoro non è arrivato sulla porta 9100'
ricevuto = next((tmp / 'ricevute').glob('stampante_*.pdf'))
assert ricevuto.read_bytes()[:5] == b'%PDF-', 'il driver non ha prodotto un PDF'
assert attendi(lambda: win.page_list.count() >= 1, 120), 'il lavoro non si è aperto in anteprima'
print('Lavoro ricevuto:', ricevuto.name, ricevuto.stat().st_size, 'byte')

cs.imposta_predefinita(cs.NOME_VIRTUALE)
assert cs.elenco_stampanti()['predefinita'] == cs.NOME_VIRTUALE, 'non è diventata la predefinita'
print('Predefinita impostata')

cs.imposta_avvio_automatico(True, BASE / 'app.py', BASE / 'icona.ico')
assert cs.avvio_automatico_attivo(), 'collegamento di avvio non creato'
cs.imposta_avvio_automatico(False, BASE / 'app.py', BASE / 'icona.ico')
assert not cs.avvio_automatico_attivo()
print('Avvio con Windows: ok')
print('lavori in coda sulla virtuale:', cs.lavori(cs.NOME_VIRTUALE))
win._quitting = True
win.close()
print('E2E OK')
