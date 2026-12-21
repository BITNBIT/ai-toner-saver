"""Test del Centro stampa: funzioni pure, stampa su PDF e flusso della stampante virtuale.

Girano anche su Linux e macOS senza stampanti (Qt in modalità offscreen).
"""
import json
import os
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

import fitz  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtPrintSupport import QPrinter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import centro_stampa as cs  # noqa: E402

APP = QApplication.instance() or QApplication([])


def pdf_prova(percorso, pagine=2, colore=(1, 0, 0)):
    doc = fitz.open()
    for i in range(pagine):
        p = doc.new_page(width=595, height=842)
        p.insert_text((72, 100), f'Pagina di prova {i + 1}', fontsize=24)
        p.draw_rect(fitz.Rect(72, 150, 300, 300), color=colore, fill=colore)
    doc.save(str(percorso))
    doc.close()


class Funzioni(unittest.TestCase):
    def test_virtuali(self):
        for nome in ('AI Toner Saver', 'Microsoft Print to PDF', 'Microsoft XPS Document Writer', 'OneNote (Desktop)', 'Fax'):
            self.assertTrue(cs.e_virtuale(nome), nome)
        for nome in ('HP LaserJet M15w', 'Brother HL-L3220CW series', 'EPSON ET-2850 Series'):
            self.assertFalse(cs.e_virtuale(nome), nome)

    def test_stati(self):
        self.assertEqual(cs.stato_it('Normal'), 'Pronta')
        self.assertEqual(cs.stato_it('PaperOut'), 'Carta esaurita')
        self.assertEqual(cs.stato_it('Printing, Retained'), 'Sta stampando, Trattenuto')
        self.assertEqual(cs.stato_it(''), 'Pronta')
        self.assertEqual(cs.stato_it('Qualcosa'), 'Qualcosa')
        self.assertTrue(cs.ha_problemi('Offline'))
        self.assertTrue(cs.ha_problemi('Printing, Blocked'))
        self.assertFalse(cs.ha_problemi('Normal'))

    def test_json_di_powershell(self):
        # PowerShell 5.1 trasforma una lista di un solo elemento in un oggetto: va gestito.
        uno = json.dumps({'predefinita': 'AI Toner Saver', 'stampanti': {'nome': 'HP LaserJet M15w', 'stato': 'Offline',
                                                                         'lavori': 2, 'porta': 'USB001', 'driver': 'HP'}})
        d = cs.leggi_stampanti(uno)
        self.assertEqual(d['predefinita'], 'AI Toner Saver')
        self.assertEqual(d['stampanti'][0]['lavori'], 2)
        self.assertFalse(d['stampanti'][0]['virtuale'])
        molti = json.dumps({'predefinita': None, 'stampanti': [{'nome': 'AI Toner Saver'}, {'nome': 'Brother'}, {}]})
        d = cs.leggi_stampanti(molti)
        self.assertEqual([s['nome'] for s in d['stampanti']], ['AI Toner Saver', 'Brother'])
        self.assertTrue(d['stampanti'][0]['virtuale'])
        self.assertEqual(cs.leggi_stampanti(''), {'predefinita': '', 'stampanti': []})
        lav = cs.leggi_lavori(json.dumps({'id': 7, 'documento': 'Fattura.pdf', 'stato': 'Printing', 'pagine': 3}))
        self.assertEqual(lav[0]['id'], 7)
        self.assertEqual(cs.leggi_lavori(''), [])

    def test_profilo(self):
        with tempfile.TemporaryDirectory() as t:
            s = QSettings(str(Path(t) / 'p.ini'), QSettings.Format.IniFormat)
            p = cs.Profilo.carica(s)
            self.assertEqual((p.arrivo, p.copie, p.fronte_retro), ('anteprima', 1, 'no'))
            p.stampante, p.copie, p.arrivo, p.fronte_retro, p.colore_originale = 'Brother', 3, 'originale', 'lungo', False
            p.salva(s)
            s.sync()
            q = cs.Profilo.carica(QSettings(str(Path(t) / 'p.ini'), QSettings.Format.IniFormat))
            self.assertEqual((q.stampante, q.copie, q.arrivo, q.fronte_retro, q.colore_originale),
                             ('Brother', 3, 'originale', 'lungo', False))
            s.setValue('centro/arrivo', 'boh')
            s.setValue('centro/copie', 'mille')
            r = cs.Profilo.carica(s)
            self.assertEqual((r.arrivo, r.copie), ('anteprima', 1))


class StampaSuPdf(unittest.TestCase):
    """Al posto di una stampante vera Qt scrive un PDF: si controlla cosa arriverebbe sulla carta."""

    def stampa(self, sorgente, colore):
        with tempfile.TemporaryDirectory() as t:
            uscita = Path(t) / 'carta.pdf'
            printer = cs.prepara_stampante('', cs.Profilo(copie=1), colore)
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(str(uscita))
            with fitz.open(str(sorgente)) as doc:
                fogli = cs.disegna(printer, cs.immagini_documento(doc, colore, dpi=72))
            with fitz.open(str(uscita)) as carta:
                pix = carta[0].get_pixmap(dpi=40)
                return fogli, len(carta), pix

    def test_originale_a_colori_e_pulito_in_grigio(self):
        with tempfile.TemporaryDirectory() as t:
            src = Path(t) / 'job.pdf'
            pdf_prova(src)
            fogli, pagine, pix = self.stampa(src, colore=True)
            self.assertEqual((fogli, pagine), (2, 2))
            rossi = sum(1 for i in range(0, len(pix.samples), 3)
                        if pix.samples[i] > 180 and pix.samples[i + 1] < 90 and pix.samples[i + 2] < 90)
            self.assertGreater(rossi, 20, 'l\'inoltro a colori deve conservare il rosso')
            fogli, pagine, pix = self.stampa(src, colore=False)
            self.assertEqual(fogli, 2)
            rossi = sum(1 for i in range(0, len(pix.samples), pix.n)
                        if pix.n >= 3 and pix.samples[i] > 180 and pix.samples[i + 1] < 90)
            self.assertEqual(rossi, 0, 'la stampa pulita è in scala di grigi')

    def test_pagina_orizzontale_ruotata(self):
        with tempfile.TemporaryDirectory() as t:
            src = Path(t) / 'orizzontale.pdf'
            doc = fitz.open()
            doc.new_page(width=842, height=595).insert_text((72, 100), 'Orizzontale', fontsize=30)
            doc.save(str(src))
            doc.close()
            with fitz.open(str(src)) as d:
                img = next(cs.immagini_documento(d, False, dpi=72))
            self.assertGreater(img.height(), img.width())

    def test_stampante_mancante(self):
        with self.assertRaises(RuntimeError):
            cs.stampa_documento(fitz.open(), '', cs.Profilo())


class StampanteVirtuale(unittest.TestCase):
    """L'app vera, senza schermo: un lavoro arriva sulla porta 9100 come dal driver di Windows."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        import app as modulo
        cls.app = modulo
        modulo.make_settings = lambda: QSettings(str(Path(cls.tmp.name) / 'impostazioni.ini'), QSettings.Format.IniFormat)
        cls.ricevute = Path(cls.tmp.name) / 'ricevute'
        modulo.MainWindow._received_dir = lambda self: cls.ricevute
        cls.win = modulo.MainWindow()
        if cls.win.sink is None:
            raise unittest.SkipTest('porta 9100 occupata su questa macchina')

    @classmethod
    def tearDownClass(cls):
        cls.win._quitting = True
        cls.win.close()
        cls.tmp.cleanup()

    def invia(self, percorso):
        with socket.create_connection(('127.0.0.1', self.app.SINK_PORT), timeout=5) as s:
            s.sendall(Path(percorso).read_bytes())

    def attendi(self, condizione, secondi=60):
        fine = time.time() + secondi
        while time.time() < fine:
            APP.processEvents()
            if condizione():
                return True
            time.sleep(.05)
        return False

    def test_1_anteprima(self):
        self.win.profilo.arrivo = 'anteprima'
        src = Path(self.tmp.name) / 'documento.pdf'
        pdf_prova(src, pagine=2)
        self.invia(src)
        self.assertTrue(self.attendi(lambda: self.win.page_list.count() == 2), 'il lavoro deve aprirsi in anteprima')
        self.assertTrue(any(self.ricevute.glob('stampante_*.pdf')))
        self.assertTrue(self.attendi(lambda: all(it.result is not None for it in self.win.items.values())))
        self.win.clear_all()

    def test_2_pulisci_e_stampa(self):
        inviati = []
        originale = (cs.stampanti_qt, cs.stampa_documento)
        cs.stampanti_qt = lambda: ['AI Toner Saver', 'Stampante di prova']
        cs.stampa_documento = lambda doc, nome, prof, colore=False, titolo='': inviati.append((nome, len(doc), colore)) or len(doc)
        try:
            self.win.profilo.arrivo, self.win.profilo.stampante = 'pulisci_stampa', 'Stampante di prova'
            src = Path(self.tmp.name) / 'fattura.pdf'
            pdf_prova(src, pagine=3)
            self.invia(src)
            self.assertTrue(self.attendi(lambda: inviati), 'il lavoro pulito deve andare sulla stampante')
            nome, fogli, colore = inviati[0]
            self.assertEqual(nome, 'Stampante di prova')
            self.assertGreaterEqual(fogli, 1)
            self.assertFalse(colore)
            self.assertTrue(self.attendi(lambda: self.win.page_list.count() == 0), 'dopo la stampa l\'elenco si svuota')
        finally:
            cs.stampanti_qt, cs.stampa_documento = originale

    def test_3_inoltro_originale(self):
        inviati = []
        originale = (cs.stampanti_qt, cs.stampa_pdf)
        cs.stampanti_qt = lambda: ['AI Toner Saver', 'Stampante di prova']
        cs.stampa_pdf = lambda percorso, nome, prof: inviati.append((Path(percorso).suffix, nome)) or 1
        try:
            self.win.profilo.arrivo, self.win.profilo.stampante = 'originale', 'Stampante di prova'
            src = Path(self.tmp.name) / 'foto.pdf'
            pdf_prova(src, pagine=1)
            self.invia(src)
            self.assertTrue(self.attendi(lambda: inviati))
            self.assertEqual(inviati[0], ('.pdf', 'Stampante di prova'))
            self.assertEqual(self.win.page_list.count(), 0)
        finally:
            cs.stampanti_qt, cs.stampa_pdf = originale

    def test_4_stampante_sparita_torna_in_anteprima(self):
        self.win.profilo.arrivo, self.win.profilo.stampante = 'originale', 'Non esiste'
        src = Path(self.tmp.name) / 'altro.pdf'
        pdf_prova(src, pagine=1)
        self.invia(src)
        self.assertTrue(self.attendi(lambda: self.win.page_list.count() == 1))
        self.win.clear_all()

    def test_5_centro_stampa_si_apre(self):
        dlg = cs.CentroStampa(self.win, cs.Profilo(), BASE, True)
        self.assertTrue(self.attendi(lambda: 'stampanti' in dlg.info.text() or 'Stato' in dlg.info.text(), 10))
        dlg.reject()


if __name__ == '__main__':
    unittest.main(verbosity=2)


class TestAggiornamenti(unittest.TestCase):
    def test_confronto_versioni(self):
        self.assertTrue(cs.piu_nuova('2.1.0', '2.0.0'))
        self.assertTrue(cs.piu_nuova('v3', '2.9.9'))
        self.assertFalse(cs.piu_nuova('2.0.0', '2.0.0'))
        self.assertFalse(cs.piu_nuova('2.0.9', '2.1.0'))
        self.assertFalse(cs.piu_nuova('', '2.1.0'))

    def test_nessun_controllo_automatico(self):
        testo = (BASE / 'app.py').read_text(encoding='utf-8')
        self.assertNotIn('ultima_versione', testo)    # parte solo dal pulsante del Centro stampa
