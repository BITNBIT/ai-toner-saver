"""AI Toner Saver 1.7.1 - Windows 11 | Trascina, controlla, stampa."""
import getpass
import os
import socketserver
import sys
import tempfile
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import (Qt, QObject, Signal, QSettings, QSize, QTimer, QPointF, QRectF, QRect,
                            QLockFile, QDir, QFileSystemWatcher, QItemSelectionModel)
from PySide6.QtGui import (QImage, QPixmap, QPainter, QPageSize, QAction, QIcon, QPen, QColor, QBrush, QDrag,
                           QPainterPath, QPolygonF, QKeySequence, QShortcut, QFont)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtPrintSupport import QPrinter, QPrintDialog, QPrinterInfo
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLayout,
                               QPushButton, QLabel, QFileDialog, QMessageBox, QComboBox, QCheckBox, QSlider,
                               QDoubleSpinBox, QProgressBar, QSplitter, QStatusBar, QDialog, QListWidget,
                               QListWidgetItem, QAbstractItemView, QMenu, QFrame, QSizePolicy, QToolButton,
                               QSystemTrayIcon)

import centro_stampa as cs
import engine
from engine import (Settings, SourcePage, PageResult, collect_files, iter_pages, process_page, detect_document,
                    compose_sheets, free_spot, save_pdf_sheets, build_document, LAYOUTS, SUPPORTED, fitz)

VERSION = '2.1.0'
cs.VERSIONE_APP = VERSION
APP_NAME = 'AI Toner Saver ' + VERSION
APP_DIR = Path(__file__).resolve().parent
ICON_FILE = APP_DIR / 'icona.ico'
SINK_PORT = 9100          # stampante virtuale: il driver PDF locale manda i lavori su questa porta TCP
MODES =['automatico', 'delicato', 'massimo', 'originale']
MODE_LABELS = ['Automatico intelligente', 'Delicato (firme/timbri)', 'Massimo risparmio', 'Originale']
CUSTOM_SIZE = 'personalizzata'
PAGE_SIZES = [('Automatica (segue l\'impaginazione)', None), ('Scontrino stretto · 58 mm', 58.),
              ('Scontrino largo · 80 mm', 80.), ('Tessera · 85,6 mm', 85.6), ('A6 · 105 mm', 105.),
              ('A5 · 148 mm', 148.), ('Personalizzata', CUSTOM_SIZE)]



def _portable_dir():
    """Versione portatile (Python dentro la cartella): tutto resta nella cartella, se scrivibile."""
    if not (APP_DIR / 'runtime' / 'python.exe').exists():
        return None
    try:
        probe = APP_DIR / '.prova_scrittura'
        probe.write_text('ok')
        probe.unlink()
        return APP_DIR
    except OSError:
        return None             # cartella in sola lettura: si usa il profilo di Windows


PORTABLE_DIR = _portable_dir()
if PORTABLE_DIR:
    import hashlib
    SERVER_NAME = 'AITonerSaver17-' + hashlib.md5(str(APP_DIR).lower().encode()).hexdigest()[:10]
    LOG_DIR = PORTABLE_DIR
    LOCK_DIR = PORTABLE_DIR
else:
    SERVER_NAME = 'AITonerSaver17-' + getpass.getuser()
    LOG_DIR = Path(os.environ.get('LOCALAPPDATA', tempfile.gettempdir())) / 'AITonerSaver'
    LOCK_DIR = Path(tempfile.gettempdir())


class _JobSinkHandler(socketserver.StreamRequestHandler):
    """Un collegamento = un lavoro: riceve i byte del lavoro di stampa (PDF dal driver
    integrato di Windows) e li consegna all'applicazione."""
    def handle(self):
        data = self.rfile.read()
        if data:
            self.server.app.receive_job(data)


class _JobSink(socketserver.ThreadingTCPServer):
    """Listener locale (127.0.0.1) della stampante virtuale. Solo loopback, mai in rete."""
    allow_reuse_address = True
    daemon_threads = True


def make_settings():
    if PORTABLE_DIR:
        return QSettings(str(PORTABLE_DIR / 'impostazioni.ini'), QSettings.Format.IniFormat)
    return QSettings('LocalTools', 'AITonerSaver17')

STYLE = '''
QMainWindow, QWidget { background: #0f1724; color: #e5ecf7; font-family: 'Segoe UI'; font-size: 10pt; }
QPushButton { background: #2563eb; color: white; border: none; border-radius: 7px; padding: 8px 12px; font-weight: 600; }
QPushButton:hover { background: #3976ff; } QPushButton:disabled { background: #334055; color: #8995a8; }
QPushButton#ghost { background: #1d2a40; border: 1px solid #34445e; }
QPushButton#ghost:hover { background: #26375a; }
QPushButton#good { background: #15803d; } QPushButton#good:hover { background: #16a34a; }
QPushButton#warn { background: #b45309; } QPushButton#warn:hover { background: #d97706; }
QComboBox, QDoubleSpinBox { background: #1c2a40; border: 1px solid #3d4a60; border-radius: 5px; padding: 5px; }
QComboBox QAbstractItemView { background: #1c2a40; selection-background-color: #2563eb; }
QCheckBox { padding: 2px; }
QLabel#panel { background: #152036; border: 1px solid #2f3e56; border-radius: 8px; color: #8fa3c0; }
QLabel#banner { background: #3b2a0a; border: 1px solid #b45309; border-radius: 6px; padding: 6px 10px; color: #fde68a; }
QListWidget { background: #131e31; border: 1px solid #2f3e56; border-radius: 8px; padding: 4px; }
QListWidget::item { border-radius: 6px; padding: 4px; margin: 2px; }
QListWidget::item:selected { background: #1e3a6e; }
QProgressBar { border: 1px solid #3d4a60; border-radius: 4px; text-align: center; height: 16px; }
QProgressBar::chunk { background: #22c55e; }
QStatusBar { color: #b4c5dc; }
QMenu { background: #1c2a40; border: 1px solid #3d4a60; } QMenu::item:selected { background: #2563eb; }
QSlider::groove:horizontal { height: 5px; background: #2f3e56; border-radius: 2px; }
QSlider::handle:horizontal { background: #60a5fa; width: 14px; margin: -5px 0; border-radius: 7px; }
'''


def gray_pixmap(gray: np.ndarray, max_dimension=1400):
    h, w = gray.shape
    factor = min(1.0, max_dimension / max(h, w))
    if factor < 1:
        gray = cv2.resize(gray, (max(1, int(w*factor)), max(1, int(h*factor))), interpolation=cv2.INTER_AREA)
    gray = np.ascontiguousarray(gray)
    height, width = gray.shape
    qimg = QImage(gray.data, width, height, gray.strides[0], QImage.Format.Format_Grayscale8)
    return QPixmap.fromImage(qimg.copy()), factor


def rgb_pixmap(rgb: np.ndarray):
    rgb = np.ascontiguousarray(rgb)
    h, w = rgb.shape[:2]
    return QPixmap.fromImage(QImage(rgb.data, w, h, rgb.strides[0], QImage.Format.Format_RGB888).copy())


@dataclass
class PageItem:
    uid: int
    src: SourcePage
    corners: object = None          # angoli manuali (pixel sorgente) o None = automatico
    rotation: int = 0               # quarti di giro in senso orario
    mode: str | None = None         # modalita' solo per questa pagina
    include: bool | None = None     # None = decide il programma (pagine vuote escluse)
    print_width: float | None = None  # larghezza di stampa in mm; None = segue l'impaginazione
    free_pos: tuple | None = None   # posizione scelta sull'anteprima: x, y in punti, foglio orizzontale
    join_prev: bool = False         # sullo stesso foglio della pagina precedente
    result: PageResult | None = None
    detection: object = None
    version: int = 0
    error: str = ''
    dpi: int = 0

    @property
    def name(self):
        return Path(self.src.source).name

    @property
    def key(self):
        return (self.src.source.lower(), self.src.number)


class Bridge(QObject):
    page_loaded = Signal(object)
    load_error = Signal(str, str)
    source_done = Signal(str)
    load_finished = Signal()
    result = Signal(int, int, object, object, str)


# --------------------------------------------------------------------------- viste

class ElidedLabel(QLabel):
    """Testo su una riga che si accorcia con «…»: non allarga mai la finestra. Testo intero nel suggerimento."""

    def __init__(self, text=''):
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text):
        self.full_text = text
        self.setToolTip(text)
        self._elide()

    def _elide(self):
        super().setText(self.fontMetrics().elidedText(self.full_text, Qt.TextElideMode.ElideRight, max(self.width(), 10)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()


class FlowLayout(QLayout):
    """Comandi in fila che vanno a capo quando la finestra e' stretta."""
    GAP = 8

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setContentsMargins(0, 0, 0, 0)
        self.entries = []

    def addItem(self, item):
        self.entries.append(item)

    def count(self):
        return len(self.entries)

    def itemAt(self, index):
        return self.entries[index] if 0 <= index < len(self.entries) else None

    def takeAt(self, index):
        return self.entries.pop(index) if 0 <= index < len(self.entries) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize(0, 0)
        for item in self.entries:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        return size

    def _arrange(self, rect, apply):
        lines, line, used = [], [], 0
        for item in self.entries:
            if item.isEmpty():
                continue
            w = item.sizeHint().width()
            if line and used + self.GAP + w > rect.width():
                lines.append(line)
                line, used = [], 0
            used += (self.GAP if line else 0) + w
            line.append(item)
        if line:
            lines.append(line)
        y = rect.y()
        for line in lines:
            height = max(item.sizeHint().height() for item in line)
            x = rect.x()
            for item in line:
                hint = item.sizeHint()
                if apply:
                    item.setGeometry(QRect(x, y + (height - hint.height()) // 2, min(hint.width(), rect.width()), hint.height()))
                x += hint.width() + self.GAP
            y += height + self.GAP
        return max(0, y - rect.y() - (self.GAP if lines else 0))


def together(*widgets):
    """Etichetta e comando restano sulla stessa riga anche quando i comandi vanno a capo."""
    box = QWidget()
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    for widget in widgets:
        layout.addWidget(widget)
    return box


def flow_row(parent_layout):
    box = QWidget()
    flow = FlowLayout(box)
    parent_layout.addWidget(box)
    return flow


class ImageView(QLabel):
    def __init__(self, hint):
        super().__init__(hint)
        self.setObjectName('panel')
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(200, 160)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self._pix = None
        self._hint = hint

    def set_array(self, arr, corners=None, color='#22c55e', rotation=0):
        if arr is None:
            self._pix = None
            self.clear()
            self.setText(self._hint)
            return
        pix, factor = gray_pixmap(arr)
        if corners is not None:
            painter = QPainter(pix)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            polygon = QPolygonF([QPointF(float(x) * factor, float(y) * factor) for x, y in corners])
            path = QPainterPath()
            path.addRect(QRectF(pix.rect()))
            path.addPolygon(polygon)
            path.setFillRule(Qt.FillRule.OddEvenFill)
            painter.fillPath(path, QColor(0, 0, 0, 110))
            pen = QPen(QColor(color), max(2., pix.width() / 350.))
            painter.setPen(pen)
            painter.drawPolygon(polygon)
            painter.end()
        self._pix = pix
        self._refresh()

    def _refresh(self):
        if self._pix is not None:
            self.setPixmap(self._pix.scaled(self.size() - QSize(14, 14), Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._refresh()


PAGE_MIME = 'application/x-qabstractitemmodeldatalist'


class PageList(QListWidget):
    """Elenco pagine: si riordina trascinando e le righe si possono portare sul foglio."""
    drag_began = Signal(object)        # la pagina mostrata prima di prendere la riga
    drag_ended = Signal()

    def __init__(self):
        super().__init__()
        self.shown_before_press = None

    def mousePressEvent(self, event):
        current = self.currentItem()
        self.shown_before_press = current.data(Qt.ItemDataRole.UserRole) if current is not None else None
        super().mousePressEvent(event)

    def startDrag(self, supported_actions):
        # Come il trascinamento standard, ma qui non si cancella mai una riga: il riordino interno
        # lo fa gia' QListWidget, e un rilascio sul foglio non deve togliere la pagina dall'elenco.
        indexes = self.selectedIndexes()
        if not indexes:
            return
        drag = QDrag(self)
        drag.setMimeData(self.model().mimeData(indexes))
        icon = self.currentItem().icon() if self.currentItem() is not None else QIcon()
        if not icon.isNull():
            drag.setPixmap(icon.pixmap(self.iconSize()))
        self.drag_began.emit(self.shown_before_press)
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            self.drag_ended.emit()


class SheetView(QWidget):
    """Il foglio A4 che verra' stampato: le pagine si spostano e si ridimensionano col mouse."""
    changed = Signal(int, float, float, float, float)     # pagina, nuovo rettangolo in punti
    page_clicked = Signal(int)
    page_dropped = Signal(float, float)                   # riga dell'elenco rilasciata qui, in punti
    page_deleted = Signal(int)
    HANDLE = 11
    MIN_SIDE = 10 * engine.MM

    def __init__(self, hint):
        super().__init__()
        self.setMinimumSize(200, 160)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.hint = hint
        self.sheet = None
        self.current = None
        self.editable = False
        self.pixmaps = {}
        self.drag = None
        self.drop_hover = False
        self.mark_hover = False

    def dragEnterEvent(self, event):
        if self.editable and self.sheet is not None and event.mimeData().hasFormat(PAGE_MIME):
            self.drop_hover = True
            event.acceptProposedAction()
            self.update()

    def dragMoveEvent(self, event):
        event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.drop_hover = False
        self.update()

    def dropEvent(self, event):
        self.drop_hover = False
        if self.editable and self.sheet is not None and event.mimeData().hasFormat(PAGE_MIME):
            event.acceptProposedAction()
            self.page_dropped.emit(*self._to_sheet(event.position()))
        self.update()

    def clear_sheet(self, text=None):
        self.sheet, self.drag = None, None
        self.pixmaps = {}
        self.hint_now = text or self.hint
        self.update()

    def set_sheet(self, sheet, images, current, editable=True):
        self.sheet, self.current, self.editable, self.drag = sheet, current, editable, None
        self.page_images = images
        cache = {}
        for p in sheet.items:
            key = (id(images[p.index]), p.rotate)
            cached = self.pixmaps.get(key)
            if cached is None:
                gray = images[p.index] if not p.rotate else np.ascontiguousarray(np.rot90(images[p.index], -1))
                cached = (images[p.index], gray_pixmap(gray)[0])   # l'immagine tenuta qui rende stabile l'id
            cache[key] = cached
        self.pixmaps = cache
        self.update()

    def _geometry(self):
        sheet_w, sheet_h = self.sheet.size
        scale = min((self.width() - 16) / sheet_w, (self.height() - 16) / sheet_h)
        return scale, (self.width() - sheet_w * scale) / 2, (self.height() - sheet_h * scale) / 2

    def _to_view(self, rect):
        s, ox, oy = self._geometry()
        return QRectF(ox + rect[0] * s, oy + rect[1] * s, (rect[2] - rect[0]) * s, (rect[3] - rect[1]) * s)

    def _to_sheet(self, pos):
        s, ox, oy = self._geometry()
        return (pos.x() - ox) / s, (pos.y() - oy) / s

    def _rect_of(self, placement):
        if self.drag is not None and self.drag['index'] == placement.index:
            return self.drag['rect']
        return placement.rect

    def _placement(self, index):
        return next((p for p in self.sheet.items if p.index == index), None) if self.sheet else None

    def _delete_mark(self):
        """Centro della ✕ sulla pagina selezionata; niente ✕ se la pagina e' troppo piccola a video."""
        current = self._placement(self.current)
        if current is None or not self.editable or self.drag is not None:
            return None
        view = self._to_view(current.rect)
        # Sopra la pagina, a meta': non copre il contenuto ne' gli angoli. Se sopra non c'e' posto, appena dentro.
        y = view.top() - 14 if view.top() >= 26 else view.top() + 14
        return QPointF(view.center().x(), y)

    def _on_delete_mark(self, pos):
        mark = self._delete_mark()
        if mark is None:
            return False
        d = mark - pos
        return d.x() * d.x() + d.y() * d.y() <= 13 * 13

    def _corner_at(self, pos):
        """Angolo della pagina corrente sotto il mouse: (destra, basso) oppure None."""
        current = self._placement(self.current)
        if current is None:
            return None
        view = self._to_view(current.rect)
        for right in (False, True):
            for low in (False, True):
                corner = QPointF(view.right() if right else view.left(), view.bottom() if low else view.top())
                if (corner - pos).manhattanLength() <= self.HANDLE * 1.5:
                    return right, low
        return None

    def _page_at(self, pos):
        for p in reversed(self.sheet.items):
            if self._to_view(p.rect).contains(pos):
                return p
        return None

    def mousePressEvent(self, event):
        if not self.editable or self.sheet is None or event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position()
        if self._on_delete_mark(pos):
            self.page_deleted.emit(self.current)
            return
        corner = self._corner_at(pos)
        if corner is not None:
            p = self._placement(self.current)
            x0, y0, x1, y1 = p.rect
            self.drag = {'index': p.index, 'corner': corner, 'rect': p.rect, 'moved': False, 'press': pos,
                         'anchor': (x0 if corner[0] else x1, y0 if corner[1] else y1)}
            return
        page = self._page_at(pos)
        if page is None:
            return
        index = page.index
        if index != self.current:
            self.page_clicked.emit(index)       # ridisegna la vista: la pagina va ripresa dopo
            page = self._placement(index)
            if page is None:
                return
            self.current = index
        self.drag = {'index': index, 'corner': None, 'rect': page.rect, 'moved': False, 'press': pos,
                     'start': self._to_sheet(pos), 'origin': page.rect}
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self.drag is None:
            if self.editable and self.sheet is not None:
                corner = self._corner_at(pos)
                on_mark = self._on_delete_mark(pos)
                if on_mark != self.mark_hover:
                    self.mark_hover = on_mark
                    self.setToolTip('Elimina questa pagina (Canc) · Ctrl+Z per annullare' if on_mark else '')
                    self.update()
                if on_mark:
                    self.setCursor(Qt.CursorShape.PointingHandCursor)
                elif corner is not None:
                    self.setCursor(Qt.CursorShape.SizeFDiagCursor if corner[0] == corner[1]
                                   else Qt.CursorShape.SizeBDiagCursor)
                else:
                    self.setCursor(Qt.CursorShape.OpenHandCursor if self._page_at(pos) is not None
                                   else Qt.CursorShape.ArrowCursor)
            return
        if not self.drag['moved'] and (pos - self.drag['press']).manhattanLength() < 4:
            return
        self.drag['moved'] = True
        x, y = self._to_sheet(pos)
        self.drag['rect'] = self._resized(x, y) if self.drag['corner'] is not None else self._moved(x, y)
        self.update()

    def _moved(self, x, y):
        x0, y0, x1, y1 = self.drag['origin']
        sx, sy = self.drag['start']
        return engine._inside_sheet(x0 + x - sx, y0 + y - sy, x1 - x0, y1 - y0, self.sheet)

    def _resized(self, x, y):
        """Ridimensiona dall'angolo preso, con l'opposto fermo e le proporzioni intatte."""
        p = self._placement(self.drag['index'])
        ax, ay = self.drag['anchor']
        right, low = self.drag['corner']
        ratio = (p.rect[2] - p.rect[0]) / (p.rect[3] - p.rect[1])
        sheet_w, sheet_h = self.sheet.size
        safe = engine.SAFE_MM * engine.MM
        room_w = sheet_w - safe - ax if right else ax - safe
        room_h = sheet_h - safe - ay if low else ay - safe
        w = max(x - ax if right else ax - x, (y - ay if low else ay - y) * ratio)
        w = max(self.MIN_SIDE, min(w, room_w, room_h * ratio))
        h = w / ratio
        x0, y0 = ax if right else ax - w, ay if low else ay - h
        return (x0, y0, x0 + w, y0 + h)

    def mouseReleaseEvent(self, event):
        drag, self.drag = self.drag, None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        if drag is not None and drag['moved']:
            self.changed.emit(drag['index'], *drag['rect'])
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setPen(QPen(QColor('#2f3e56')))
        painter.setBrush(QBrush(QColor('#152036')))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 8, 8)
        if self.sheet is None:
            painter.setPen(QColor('#8fa3c0'))
            painter.drawText(self.rect().adjusted(12, 12, -12, -12),
                             int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                             getattr(self, 'hint_now', self.hint))
            painter.end()
            return
        s, ox, oy = self._geometry()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor('white')))
        painter.drawRect(QRectF(ox, oy, self.sheet.size[0] * s, self.sheet.size[1] * s))
        for p in self.sheet.items:
            cached = self.pixmaps.get((id(self.page_images[p.index]), p.rotate))
            if cached is not None:
                painter.drawPixmap(self._to_view(self._rect_of(p)), cached[1], QRectF(cached[1].rect()))
        if self.editable:
            for p in self.sheet.items:
                view = self._to_view(self._rect_of(p))
                selected = p.index == self.current
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor('#2563eb' if selected else '#93a7c4'), 2 if selected else 1,
                                    Qt.PenStyle.SolidLine if selected else Qt.PenStyle.DashLine))
                painter.drawRect(view)
                if selected:
                    painter.setPen(QPen(QColor('white'), 1))
                    painter.setBrush(QBrush(QColor('#2563eb')))
                    for corner in (view.topLeft(), view.topRight(), view.bottomLeft(), view.bottomRight()):
                        painter.drawRect(QRectF(corner.x() - 5, corner.y() - 5, 10, 10))
        mark = self._delete_mark()
        if mark is not None:
            radius = 12 if self.mark_hover else 10
            painter.setPen(QPen(QColor('white'), 1.5))
            painter.setBrush(QBrush(QColor('#b91c1c' if self.mark_hover else '#dc2626')))
            painter.drawEllipse(mark, radius, radius)
            painter.setPen(QPen(QColor('white'), 2.2))
            painter.drawLine(mark + QPointF(-4, -4), mark + QPointF(4, 4))
            painter.drawLine(mark + QPointF(-4, 4), mark + QPointF(4, -4))
        if self.drop_hover:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor('#22c55e'), 3, Qt.PenStyle.DashLine))
            painter.drawRect(QRectF(ox, oy, self.sheet.size[0] * s, self.sheet.size[1] * s))
        painter.end()


class CornerCanvas(QWidget):
    """Quattro maniglie da trascinare, con lente d'ingrandimento sul punto."""

    def __init__(self, gray, corners, max_w, max_h):
        super().__init__()
        h, w = gray.shape
        self.scale = min(1., max_w / w, max_h / h)
        small = cv2.resize(gray, (max(1, int(w*self.scale)), max(1, int(h*self.scale))), interpolation=cv2.INTER_AREA)
        self.pix, _ = gray_pixmap(small, max_dimension=99999)
        self.full_w, self.full_h = w, h
        self.setFixedSize(self.pix.size())
        self.setMouseTracking(True)
        self.drag = None
        self.set_corners(corners)

    def set_corners(self, corners):
        self.points = [QPointF(float(x) * self.scale, float(y) * self.scale) for x, y in corners]
        self.update()

    def corners(self):
        return [(p.x() / self.scale, p.y() / self.scale) for p in self.points]

    def _nearest(self, pos):
        d = [(p - pos).manhattanLength() for p in self.points]
        i = int(np.argmin(d))
        return i, d[i]

    def _clamp(self, pos):
        return QPointF(min(max(pos.x(), 0.), self.width() - 1.), min(max(pos.y(), 0.), self.height() - 1.))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = self._clamp(event.position())
            i, _ = self._nearest(pos)
            self.drag = i
            self.points[i] = pos
            self.update()

    def mouseMoveEvent(self, event):
        pos = self._clamp(event.position())
        if self.drag is not None:
            self.points[self.drag] = pos
        else:
            i, d = self._nearest(pos)
            self.setCursor(Qt.CursorShape.SizeAllCursor if d < 30 else Qt.CursorShape.CrossCursor)
        self.update()

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.drawPixmap(0, 0, self.pix)
        ordered = engine._ordered_corners([(p.x(), p.y()) for p in self.points])
        polygon = QPolygonF([QPointF(float(x), float(y)) for x, y in ordered])
        path = QPainterPath()
        path.addRect(QRectF(self.rect()))
        path.addPolygon(polygon)
        path.setFillRule(Qt.FillRule.OddEvenFill)
        painter.fillPath(path, QColor(0, 0, 0, 120))
        painter.setPen(QPen(QColor('#38bdf8'), 2))
        painter.drawPolygon(polygon)
        for i, p in enumerate(self.points):
            painter.setPen(QPen(QColor('white'), 2))
            painter.setBrush(QBrush(QColor('#2563eb' if i != self.drag else '#f59e0b')))
            painter.drawEllipse(p, 9, 9)
        if self.drag is not None:
            p = self.points[self.drag]
            src = QRectF(p.x() - 30, p.y() - 30, 60, 60)
            size = 180
            target = QRectF(10, 10, size, size) if p.x() > self.width() / 2 or p.y() > self.height() / 2 \
                else QRectF(self.width() - size - 10, self.height() - size - 10, size, size)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPixmap(target, self.pix, src)
            painter.setPen(QPen(QColor('#f59e0b'), 2))
            painter.drawRect(target)
            c = target.center()
            painter.drawLine(QPointF(c.x() - 12, c.y()), QPointF(c.x() + 12, c.y()))
            painter.drawLine(QPointF(c.x(), c.y() - 12), QPointF(c.x(), c.y() + 12))
        painter.end()


class CornerEditor(QDialog):
    def __init__(self, item: PageItem, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Bordi del documento - ' + item.name)
        self.item = item
        gray = item.src.gray
        h, w = gray.shape
        self.full = [(0, 0), (w - 1, 0), (w - 1, h - 1), (0, h - 1)]
        start = item.corners if item.corners is not None else \
            (item.result.corners if item.result is not None and item.result.corners is not None else None)
        if start is None and item.detection is not None and item.detection.corners is not None:
            start = item.detection.corners
        if start is None:
            start = [(w * .06, h * .06), (w * .94, h * .06), (w * .94, h * .94), (w * .06, h * .94)]
        screen = QApplication.primaryScreen().availableGeometry()
        v = QVBoxLayout(self)
        info = QLabel('Trascina i 4 punti blu sugli angoli del documento. Mentre trascini compare una lente '
                      'per essere precisi. L\'ordine dei punti non conta.')
        info.setWordWrap(True)
        v.addWidget(info)
        self.canvas = CornerCanvas(gray, start, screen.width() - 120, screen.height() - 230)
        v.addWidget(self.canvas, 0, Qt.AlignmentFlag.AlignCenter)
        row = QHBoxLayout()
        auto = QPushButton('Rileva di nuovo')
        auto.setObjectName('ghost')
        auto.clicked.connect(self.redetect)
        whole = QPushButton('Usa tutta la foto')
        whole.setObjectName('ghost')
        whole.clicked.connect(lambda: self.canvas.set_corners(self.full))
        cancel = QPushButton('Annulla')
        cancel.setObjectName('ghost')
        cancel.clicked.connect(self.reject)
        ok = QPushButton('Applica')
        ok.setObjectName('good')
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        row.addWidget(auto)
        row.addWidget(whole)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(ok)
        v.addLayout(row)

    def redetect(self):
        det = detect_document(self.item.src.gray, self.item.src.color_small)
        if det.corners is None:
            QMessageBox.information(self, 'Nessun bordo', 'Non trovo un bordo affidabile: posiziona i punti a mano.')
            return
        self.canvas.set_corners(det.corners)

    def corners(self):
        return self.canvas.corners()


# --------------------------------------------------------------------------- finestra

class MainWindow(QMainWindow):
    job_arrived = Signal(str)          # lavoro della stampante virtuale arrivato (thread di rete)

    def __init__(self, initial=None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setAcceptDrops(True)
        self.stored = make_settings()
        self.items: dict[int, PageItem] = {}
        self.next_uid = 1
        self.bridge = Bridge()
        self.bridge.page_loaded.connect(self.on_page_loaded)
        self.bridge.load_error.connect(self.on_load_error)
        self.bridge.source_done.connect(self.on_source_done)
        self.bridge.load_finished.connect(self.on_load_finished)
        self.bridge.result.connect(self.on_result)
        workers = max(1, min(6, (os.cpu_count() or 2) - 1))
        self.pool = ThreadPoolExecutor(max_workers=workers)
        self.load_queue = []
        self.load_lock = threading.Lock()
        self.loading = False
        self.pending = 0
        self.loaded_sources = set()       # sorgenti lette completamente
        self.auto_sources = {}            # sorgente -> cartella di uscita (cartella automatica)
        self.load_errors = []
        self.sheets = []
        self.sheet_items = []
        self.size_synced_uid = None
        self.pinned_uid = None            # mentre si trascina una riga, il foglio mostrato resta fermo
        self.pending_drop = None
        self.undo_stack = []
        self.undo_key = None
        self.reload_order = None
        self.reload_row = 0
        self.shown_sheet = None
        self._make_ui()
        self._fit_to_screen()
        self.reprocess_timer =QTimer(self, singleShot=True, interval=350, timeout=self.reprocess_all)
        self.recompose_timer = QTimer(self, singleShot=True, interval=250, timeout=self.recompose)
        self.watch_timer = QTimer(self, interval=2000, timeout=self.scan_watch_folder)
        self.watcher = QFileSystemWatcher(self)
        self.watcher.directoryChanged.connect(lambda _p: self.watch_timer.start())
        self.watch_seen = {}
        self.job_arrived.connect(self._on_job_arrived)
        self._restore_watch()
        self.profilo = cs.Profilo.carica(self.stored)    # prima della ricezione: i lavori in coda arrivano subito
        self.sink = self._start_job_sink()
        self.auto_print_sources = {}      # sorgente -> stampa diretta appena pulita (stampante virtuale)
        self._quitting = False
        self._tray_hint_shown = False
        self._make_tray()
        self._update_print_button()
        if initial:
            self.add_paths(initial)

    # ---------------------------------------------------------------- interfaccia
    def _fit_to_screen(self):
        """All'apertura la finestra sta tutta nello schermo, qualunque sia la risoluzione."""
        area = QApplication.primaryScreen().availableGeometry()
        width, height = min(1400, area.width() - 16), min(880, area.height() - 40)   # 40: barra del titolo
        self.resize(width, height)
        self.move(area.x() + (area.width() - width) // 2, area.y() + max(0, (area.height() - height - 32) // 2))

    def _make_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        main.setContentsMargins(16, 12, 16, 8)
        main.setSpacing(9)

        head = QHBoxLayout()
        title = QLabel(f'AI TONER SAVER <span style="color:#60a5fa">{VERSION}</span>'
                       + (' <span style="color:#86efac;font-size:10pt">portatile</span>' if PORTABLE_DIR else ''))
        title.setStyleSheet('font-size: 17pt; font-weight: 700; color: #f0f6ff;')
        head.addWidget(title)
        sub = ElidedLabel('Trascina qui PDF, foto o intere cartelle: scontorno, pulizia e impaginazione sono automatici.')
        sub.setStyleSheet('color:#93a7c4; padding-left: 14px;')
        head.addWidget(sub, 1)
        main.addLayout(head)

        row = flow_row(main)
        self.open_btn = self._button('📂 Aggiungi file', self.select_files, row)
        self.folder_btn = self._button('🗂 Aggiungi cartella', self.select_folder, row, 'ghost')
        self.clear_btn = self._button('🧹 Svuota', self.clear_all, row, 'ghost')
        self.undo_btn = self._button('↩ Annulla', self.undo, row, 'ghost')
        self.undo_btn.setToolTip('Annulla l\'ultima modifica (Ctrl+Z).')
        self.undo_btn.setEnabled(False)
        self.corners_btn = self._button('📐 Bordi…', self.edit_corners, row, 'ghost')
        self.rot_l_btn = self._button('⟲', lambda: self.rotate_selected(-1), row, 'ghost')
        self.rot_r_btn = self._button('⟳', lambda: self.rotate_selected(1), row, 'ghost')
        self.rot_l_btn.setToolTip('Ruota a sinistra (Ctrl+L)')
        self.rot_r_btn.setToolTip('Ruota a destra (Ctrl+R)')
        self.save_btn = self._button('💾 Salva PDF', self.export_pdf, row, 'good')
        self.print_btn = self._button('🖨 Stampa', lambda: self.print_pages(), row, 'good')
        self.center_btn = self._button('🖨 Centro stampa', self.open_print_center, row, 'ghost')
        self.center_btn.setToolTip('Stampante virtuale, stampanti vere, code di stampa e cosa fare quando '
                                   'un programma stampa su «AI Toner Saver».')

        settings = flow_row(main)
        self.mode = QComboBox()
        self.mode.addItems(MODE_LABELS)
        self.mode.setCurrentIndex(int(self.stored.value('mode', 0)))
        settings.addWidget(together(QLabel('Modalità:'), self.mode))
        self.strength = QSlider(Qt.Orientation.Horizontal)
        self.strength.setRange(0, 100)
        self.strength.setValue(int(self.stored.value('strength', 65)))
        self.strength.setFixedWidth(120)
        self.intensity = QLabel(f'{self.strength.value()}%')
        self.intensity.setFixedWidth(36)
        settings.addWidget(together(QLabel('Intensità:'), self.strength, self.intensity))
        self.crop_document = self._check('Scontorno automatico', 'crop', True, settings)
        self.straighten = self._check('Raddrizza', 'straighten', True, settings)
        self.clean_edges = self._check('Pulisci bordi', 'edges', True, settings)
        self.lighten = self._check('Schiarisci zone piene', 'lighten', True, settings,
                                   'Alleggerisce l\'interno di fasce nere, foto e riquadri pieni: il testo resta intatto.')
        self.skip_blank = self._check('Salta pagine vuote', 'skipblank', True, settings)
        self.dpi = QComboBox()
        self.dpi.addItems(['200', '250', '300'])
        self.dpi.setCurrentText(str(self.stored.value('dpi', '250')))
        settings.addWidget(together(QLabel('Risoluzione PDF:'), self.dpi))

        layout_row = flow_row(main)
        self.layout_mode = QComboBox()
        self.layout_keys = list(LAYOUTS)
        self.layout_mode.addItems(list(LAYOUTS.values()))
        self.layout_mode.setCurrentIndex(int(self.stored.value('layout', 0)))
        self.layout_mode.setToolTip('Automatica: i documenti riempiono il foglio (verticale o orizzontale), '
                                    'le tessere vengono stampate a grandezza reale e raggruppate fronte/retro.')
        layout_row.addWidget(together(QLabel('Impaginazione A4:'), self.layout_mode))
        self.content_width = QDoubleSpinBox()
        self.content_width.setRange(10, 196)
        self.content_width.setDecimals(1)
        self.content_width.setSuffix(' mm')
        self.content_width.setValue(float(self.stored.value('width', 85.6)))
        self.width_group = together(QLabel('Larghezza:'), self.content_width)
        layout_row.addWidget(self.width_group)
        self.margin = QDoubleSpinBox()
        self.margin.setRange(3, 25)
        self.margin.setSuffix(' mm')
        self.margin.setValue(float(self.stored.value('margin', 7)))
        layout_row.addWidget(together(QLabel('Margine:'), self.margin))
        self.watch_check = QCheckBox('Cartella automatica')
        self.watch_check.setToolTip('Ogni PDF o foto copiato in questa cartella viene pulito e salvato da solo '
                                    'nella sottocartella "Puliti".')
        layout_row.addWidget(self.watch_check)
        self.watch_label = QLabel('')
        self.watch_label.setStyleSheet('color:#93a7c4')
        layout_row.addWidget(self.watch_label)
        self.watch_btn = self._button('Scegli…', self.choose_watch_folder, layout_row, 'ghost')

        self.banner = QWidget()
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(0, 0, 0, 0)
        self.banner_label = QLabel('')
        self.banner_label.setObjectName('banner')
        self.banner_label.setWordWrap(True)
        bl.addWidget(self.banner_label, 1)
        self.banner_btn = self._button('Controlla ora', self.review_next, bl, 'warn')
        self.banner.hide()
        main.addWidget(self.banner)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        main.addWidget(splitter, 1)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(ElidedLabel('PAGINE  (trascina per riordinare, spunta = da stampare)'))
        self.page_list = PageList()
        self.page_list.drag_began.connect(self.on_list_drag_began)
        self.page_list.drag_ended.connect(self.on_list_drag_ended)
        self.page_list.setIconSize(QSize(72, 96))
        self.page_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.page_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.page_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.page_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.page_list.customContextMenuRequested.connect(self.page_menu)
        self.page_list.currentRowChanged.connect(lambda _r: self.show_current())
        self.page_list.itemChanged.connect(self.on_item_changed)
        self.page_list.model().rowsMoved.connect(lambda *a: self.recompose())
        self.page_list.itemDoubleClicked.connect(lambda _i: self.edit_corners())
        lv.addWidget(self.page_list, 1)
        splitter.addWidget(left)

        mid = QWidget()
        mv = QVBoxLayout(mid)
        mv.setContentsMargins(0, 0, 0, 0)
        self.before_title = ElidedLabel('ORIGINALE  (in verde il bordo trovato)')
        mv.addWidget(self.before_title)
        self.before = ImageView('Trascina qui i tuoi file\n\nPDF · JPG · PNG · TIFF · WEBP · cartelle intere\n\n'
                                'oppure usa «Aggiungi file»')
        mv.addWidget(self.before, 1)
        splitter.addWidget(mid)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        self.after_title = ElidedLabel('FOGLIO A4 CHE VERRÀ STAMPATO')
        title_row = QHBoxLayout()
        self.prev_sheet_btn = self._button('◀', lambda: self._goto_sheet(-1), title_row, 'ghost')
        self.next_sheet_btn = self._button('▶', lambda: self._goto_sheet(1), title_row, 'ghost')
        for button, tip in ((self.prev_sheet_btn, 'Foglio precedente'), (self.next_sheet_btn, 'Foglio successivo')):
            button.setToolTip(tip)
            button.setFixedWidth(34)
        title_row.addWidget(self.after_title, 1)
        rv.addLayout(title_row)
        size_row = flow_row(rv)
        self.page_size = QComboBox()
        self.page_size.addItems([label for label, _ in PAGE_SIZES])
        self.page_size.setToolTip('Vale per le pagine selezionate: la larghezza sul foglio, l\'altezza segue in '
                                  'proporzione. Le pagine piccole consecutive stanno sullo stesso foglio.')
        size_row.addWidget(together(QLabel('Stampa:'), self.page_size))
        self.page_width = QDoubleSpinBox()
        self.page_width.setRange(10, 291)
        self.page_width.setDecimals(1)
        self.page_width.setSuffix(' mm')
        self.page_width.setValue(float(self.stored.value('page_width', 100)))
        self.page_width.hide()
        size_row.addWidget(self.page_width)
        self.join_btn = QPushButton('🔗 Unisci alla precedente')
        self.join_btn.setObjectName('ghost')
        self.join_btn.setCheckable(True)
        self.join_btn.setToolTip('Porta questa pagina sul foglio della pagina precedente, nel primo spazio libero.')
        self.join_btn.toggled.connect(self.on_join)
        size_row.addWidget(self.join_btn)
        self.dup_btn = self._button('📄 Duplica', self.duplicate_selected, size_row, 'ghost')
        self.dup_btn.setToolTip('Crea una copia della pagina sullo stesso foglio (Ctrl+D).')
        self.remove_btn = self._button('🗑 Elimina', self.remove_selected, size_row, 'ghost')
        self.remove_btn.setToolTip('Toglie la pagina selezionata (Canc). Il file originale non viene toccato.')
        self.add_btn = QPushButton('➕ Aggiungi qui')
        self.add_btn.setObjectName('ghost')
        self.add_btn.setToolTip('Scegli una delle pagine importate e portala su questo foglio.')
        self.add_menu = QMenu(self)
        self.add_menu.aboutToShow.connect(self.fill_add_menu)
        self.add_btn.setMenu(self.add_menu)
        size_row.addWidget(self.add_btn)
        hint = ElidedLabel('Trascina per spostare · tira un angolo per la misura · trascina qui una pagina dall\'elenco '
                           'per aggiungerla')
        hint.setStyleSheet('color:#93a7c4; font-size: 9pt')
        rv.addWidget(hint)
        self.after = SheetView('Qui apparirà il foglio A4 pulito')
        self.after.changed.connect(self.on_sheet_edit)
        self.after.page_clicked.connect(self.on_sheet_click)
        self.after.page_dropped.connect(self.on_sheet_drop)
        self.after.page_deleted.connect(self.on_sheet_delete)
        rv.addWidget(self.after, 1)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)      # chi si allarga e' soprattutto il foglio da comporre
        splitter.setStretchFactor(1, 2)
        splitter.setStretchFactor(2, 3)
        splitter.setSizes([230, 400, 770])

        bottom = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(320)
        self.progress.setValue(0)
        bottom.addWidget(self.progress)
        self.summary = ElidedLabel('')
        self.summary.setStyleSheet('color:#86efac;font-weight:600')
        bottom.addWidget(self.summary, 1)
        credit = QLabel('Developed by Vincenzo Ciccarelli | '
                        '<a href="https://bitnbit.com" style="color:#60a5fa">BITNBIT.COM</a>')
        credit.setStyleSheet('color:#93a7c4; font-size: 9pt')
        credit.setOpenExternalLinks(True)
        bottom.addWidget(credit)
        main.addLayout(bottom)
        note = QLabel('Verifica sempre nell\'anteprima numeri, firme, timbri e testi piccoli. La copertura indicata '
                      'è una stima sull\'immagine, non una misura del toner. I PDF esportati sono immagini.')
        note.setWordWrap(True)
        note.setStyleSheet('color:#c9a24a; font-size: 9pt')
        main.addWidget(note)
        self.setStatusBar(QStatusBar())

        for widget in (self.mode,):
            widget.currentIndexChanged.connect(self.settings_changed)
        self.strength.valueChanged.connect(lambda v: (self.intensity.setText(f'{v}%'), self.settings_changed()))
        for box in (self.crop_document, self.straighten, self.clean_edges, self.lighten):
            box.toggled.connect(self.settings_changed)
        self.skip_blank.toggled.connect(self.on_skip_blank)
        self.dpi.currentTextChanged.connect(self.on_dpi_changed)
        self.layout_mode.currentIndexChanged.connect(self.layout_changed)
        self.content_width.valueChanged.connect(self.layout_changed)
        self.margin.valueChanged.connect(self.layout_changed)
        self.page_size.currentIndexChanged.connect(self.on_page_size)
        self.page_width.valueChanged.connect(self.on_page_width)
        self.watch_check.toggled.connect(self.toggle_watch)

        QShortcut(QKeySequence(QKeySequence.StandardKey.Open), self, self.select_files)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Save), self, self.export_pdf)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Print), self, lambda: self.print_pages())
        QShortcut(QKeySequence('Ctrl+Shift+P'), self, lambda: self.print_pages(choose=True))
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self.page_list, self.remove_selected)
        QShortcut(QKeySequence('Ctrl+L'), self, lambda: self.rotate_selected(-1))
        QShortcut(QKeySequence('Ctrl+R'), self, lambda: self.rotate_selected(1))
        QShortcut(QKeySequence('Ctrl+B'), self, self.edit_corners)
        QShortcut(QKeySequence('Ctrl+D'), self, self.duplicate_selected)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Undo), self, self.undo)
        self.layout_changed(store=False)
        self._enable()

    def _button(self, text, slot, layout, name=None):
        b = QPushButton(text)
        if name:
            b.setObjectName(name)
        b.clicked.connect(slot)
        layout.addWidget(b)
        return b

    def _check(self, text, key, default, layout, tip=''):
        c = QCheckBox(text)
        c.setChecked(str(self.stored.value(key, default)).lower() in ('true', '1'))
        c.setProperty('key', key)
        if tip:
            c.setToolTip(tip)
        layout.addWidget(c)
        return c

    def _enable(self):
        has = self.page_list.count() > 0
        ready = any(self._included(it) for it in self.items.values())
        selected = self.current_item() is not None
        for b in (self.corners_btn, self.rot_l_btn, self.rot_r_btn, self.remove_btn, self.page_size, self.page_width):
            b.setEnabled(selected)
        placed = selected and self.current_item().result is not None
        self.dup_btn.setEnabled(placed)
        self.add_btn.setEnabled(placed)
        self.clear_btn.setEnabled(has)
        self.save_btn.setEnabled(ready and self.pending == 0 and not self.loading)
        self.print_btn.setEnabled(ready and self.pending == 0 and not self.loading)

    # ---------------------------------------------------------------- impostazioni
    def params(self) -> Settings:
        return Settings(mode=MODES[self.mode.currentIndex()], strength=self.strength.value(),
                        straighten=self.straighten.isChecked(), dpi=int(self.dpi.currentText()),
                        crop_document=self.crop_document.isChecked(),
                        clean_outer_edges=self.clean_edges.isChecked(), lighten_solids=self.lighten.isChecked())

    def store_settings(self):
        s = self.stored
        s.setValue('mode', self.mode.currentIndex())
        s.setValue('strength', self.strength.value())
        s.setValue('dpi', self.dpi.currentText())
        s.setValue('layout', self.layout_mode.currentIndex())
        s.setValue('width', self.content_width.value())
        s.setValue('margin', self.margin.value())
        s.setValue('page_width', self.page_width.value())
        for box in (self.crop_document, self.straighten, self.clean_edges, self.lighten, self.skip_blank):
            s.setValue(box.property('key'), box.isChecked())

    def settings_changed(self, *args):
        self.store_settings()
        if self.items:
            self.reprocess_timer.start()

    def layout_changed(self, *args, store=True):
        key = self.layout_keys[self.layout_mode.currentIndex()]
        self.width_group.setVisible(key == 'larghezza')
        if store:
            self.store_settings()
        self.recompose()

    def on_page_size(self, index):
        value = PAGE_SIZES[index][1]
        custom = value == CUSTOM_SIZE
        self._remember()
        self.page_width.setVisible(custom)
        self._set_print_width(self.page_width.value() if custom else value)

    def on_page_width(self, value):
        self.stored.setValue('page_width', value)
        if PAGE_SIZES[self.page_size.currentIndex()][1] == CUSTOM_SIZE:
            self._remember('larghezza')       # una sola voce per tutte le cifre digitate
            self._set_print_width(value)

    def _set_print_width(self, width):
        for item in self.selected_items():
            item.print_width = width
            if width is None:            # Automatica: si annulla anche la composizione a mano
                item.free_pos, item.join_prev = None, False
            self._update_row(self._row_of(item.uid))
        self.recompose_timer.start()

    def on_sheet_edit(self, index, x0, y0, x1, y1):
        """Pagina spostata o ridimensionata col mouse sull'anteprima."""
        if index >= len(self.sheet_items):
            return
        self._remember()
        item = self.sheet_items[index]
        placement = self.after._placement(index)
        side = (y1 - y0) if placement is not None and placement.rotate else (x1 - x0)
        item.print_width = side / engine.MM
        item.free_pos = (x0, y0, self.after.sheet.landscape)
        self.size_synced_uid = None      # il menu deve mostrare la nuova larghezza
        self._update_row(self._row_of(item.uid))
        self.recompose()

    def on_sheet_delete(self, index):
        if index < len(self.sheet_items):
            self._remember()
            self._remove_uids([self.sheet_items[index].uid])
            self.statusBar().showMessage('Pagina eliminata. Ctrl+Z per annullare.', 6000)

    # ---------------------------------------------------------------- annulla
    def _state(self):
        rows = [self.items[self._uid(r)] for r in range(self.page_list.count())]
        return [self._item_state(it) for it in rows]

    @staticmethod
    def _item_state(it):
        return (it, it.corners, it.rotation, it.mode, it.include, it.print_width, it.free_pos, it.join_prev)

    def _remember(self, key=None):
        """Da chiamare prima di una modifica. Con la stessa key piu' modifiche di fila sono una voce sola."""
        if key is not None and key == self.undo_key:
            return
        self.undo_key = key
        current = self.current_item()
        self.undo_stack.append((self._state(), current.uid if current is not None else None))
        del self.undo_stack[:-30]
        self.undo_btn.setEnabled(True)

    def undo(self):
        if not self.undo_stack:
            return
        rows, current_uid = self.undo_stack.pop()
        self.undo_key = None
        keep = {row[0].uid for row in rows}
        for uid, item in self.items.items():
            if uid not in keep:
                item.version += 1000         # i risultati in arrivo per le pagine tolte vanno ignorati
        self.page_list.blockSignals(True)
        self.page_list.clear()
        self.page_list.blockSignals(False)
        self.items = {}
        redo = []
        for item, corners, rotation, mode, include, width, free_pos, join_prev in rows:
            if item.result is None or corners != item.corners or rotation != item.rotation or mode != item.mode:
                redo.append(item)
            item.corners, item.rotation, item.mode, item.include = corners, rotation, mode, include
            item.print_width, item.free_pos, item.join_prev = width, free_pos, join_prev
            self.items[item.uid] = item
            self._insert_row(item, self.page_list.count())
        for item in redo:
            self.submit(item)
        self.undo_btn.setEnabled(bool(self.undo_stack))
        self.size_synced_uid = None
        target = self.items.get(current_uid) or next(iter(self.items.values()), None)
        if target is not None:
            self._select(target)
        self.recompose()
        self._update_banner()
        self.statusBar().showMessage('Modifica annullata.', 4000)

    def _goto_sheet(self, delta):
        if self.shown_sheet is None:
            return
        n = self.shown_sheet + delta
        if 0 <= n < len(self.sheets):
            self._select(self.sheet_items[self.sheets[n].items[0].index])

    def on_sheet_click(self, index):
        if index < len(self.sheet_items):
            row = self._row_of(self.sheet_items[index].uid)
            self.page_list.setCurrentRow(row, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def on_join(self, on):
        item = self.current_item()
        if item is None or not any(it is item for it in self.sheet_items):
            return
        self._remember()
        if on:
            self._join(item)
        else:
            item.join_prev, item.free_pos = False, None
        self.size_synced_uid = None
        self._update_row(self._row_of(item.uid))
        self.recompose()

    def _join(self, item):
        """Porta la pagina sul foglio della precedente; se non c'e' posto, il foglio si ridispone a griglia."""
        items = self.ordered_included()
        index = next((i for i, it in enumerate(items) if it is item), 0)
        if index == 0:
            return
        item.join_prev, item.free_pos = False, None
        sheets = self.make_sheets(items)
        mine = next(p for s in sheets for p in s.items if p.index == index)
        target = next(s for s in sheets if any(p.index == index - 1 for p in s.items))
        others = engine.Sheet(target.landscape, [p for p in target.items if p.index != index])
        size = lambda p: ((p.rect[3] - p.rect[1], p.rect[2] - p.rect[0]) if p.rotate
                          else (p.rect[2] - p.rect[0], p.rect[3] - p.rect[1]))
        w, h = size(mine)
        x, y, width = free_spot(others, w, h)
        item.join_prev = True
        if width >= w * .6 and (x, y) != (engine.SAFE_MM * engine.MM,) * 2:
            item.free_pos, item.print_width = (x, y, target.landscape), width / engine.MM
            return True
        group = others.items + [mine]
        for p, (x, y, width) in zip(group, engine.grid_spots(target, [size(p) for p in group])):
            items[p.index].free_pos = (x, y, target.landscape)
            items[p.index].print_width = width / engine.MM
            self._update_row(self._row_of(items[p.index].uid))
        return False

    def on_list_drag_began(self, shown_uid):
        self.pending_drop = None
        self._remember()                     # vale sia per il riordino sia per il rilascio sul foglio
        self.pinned_uid = shown_uid if shown_uid in self.items else None
        self.show_current()

    def on_sheet_drop(self, x, y):
        # Si esegue a trascinamento finito: durante il trascinamento l'elenco non va modificato.
        self.pending_drop = (x, y)

    def on_list_drag_ended(self):
        target = self.items.get(self.pinned_uid) or self.current_item()
        drop, self.pending_drop = self.pending_drop, None
        self.pinned_uid = None
        if drop is not None and target is not None:
            pages = [it for it in self.selected_items() if it.result is not None]
            for page in pages:
                self.add_to_sheet(page, target, drop if len(pages) == 1 else None)
        if self.undo_stack and self.undo_stack[-1][0] == self._state():    # non e' cambiato nulla
            self.undo_stack.pop()
            self.undo_btn.setEnabled(bool(self.undo_stack))
        self.show_current()

    def _copy_page(self, item, after_row):
        """Nuova pagina indipendente dallo stesso originale, nella riga dopo after_row."""
        copy = PageItem(self.next_uid, item.src, corners=item.corners, rotation=item.rotation, mode=item.mode,
                        include=True, print_width=item.print_width, result=item.result, detection=item.detection,
                        dpi=item.dpi)
        self.next_uid += 1
        self.items[copy.uid] = copy
        self._insert_row(copy, after_row + 1)
        if self.pending or copy.result is None:     # c'e' un'elaborazione in corso: la copia non resta indietro
            self.submit(copy)
        return copy

    def _select(self, item):
        self.page_list.setCurrentRow(self._row_of(item.uid), QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def duplicate_selected(self):
        last = None
        pages = [it for it in self.selected_items() if it.result is not None]
        if pages:
            self._remember()
        for item in pages:
            copy = self._copy_page(item, self._row_of(item.uid))
            self._join(copy)
            self._update_row(self._row_of(copy.uid))
            last = copy
        if last is not None:
            self.size_synced_uid = None
            self._select(last)
            self.recompose()

    def _sheet_mates(self, item):
        """Le pagine sullo stesso foglio di item (lei compresa)."""
        items = self.ordered_included()
        index = next((i for i, it in enumerate(items) if it is item), None)
        if index is None:
            return [item]
        sheet = next(s for s in self.make_sheets(items) if any(p.index == index for p in s.items))
        return [items[p.index] for p in sheet.items]

    def fill_add_menu(self):
        self.add_menu.clear()
        current = self.current_item()
        if current is None:
            return
        mates = self._sheet_mates(current)
        for row in range(self.page_list.count()):
            other = self.items[self._uid(row)]
            if other.result is None:
                continue
            here = any(m is other for m in mates)
            label = other.name + (f' · pag. {other.src.number}' if other.src.number > 1 else '')
            self.add_menu.addAction(self.page_list.item(row).icon(), label + (' (altra copia)' if here else ''),
                                    lambda o=other: (self._remember(), self.add_to_sheet(o)))

    def add_to_sheet(self, other, target=None, center=None):
        """Una pagina importata va sul foglio di target; se ci sta gia', se ne aggiunge una copia.

        center: punto del foglio dove centrarla (rilascio col mouse), se c'e' posto.
        """
        current = target or self.current_item()
        if current is None or other.result is None:
            return
        mates = self._sheet_mates(current)
        last_row = max(self._row_of(m.uid) for m in mates)
        if any(m is other for m in mates):
            other = self._copy_page(other, last_row)
        else:
            self._release_joined({other.uid})
            row = self._row_of(other.uid)
            self.page_list.blockSignals(True)
            widget = self.page_list.takeItem(row)
            self.page_list.insertItem(last_row if row < last_row else last_row + 1, widget)
            self.page_list.blockSignals(False)
            other.include, other.free_pos = True, None
        if self._join(other) and center is not None:
            h, w = other.result.image.shape
            width = other.print_width * engine.MM
            other.free_pos = (center[0] - width / 2, center[1] - width * h / w / 2, other.free_pos[2])
        self._update_row(self._row_of(other.uid))
        self.size_synced_uid = None
        self._select(other)
        self.recompose()

    def _release_joined(self, uids):
        """Se se ne va la prima pagina di un foglio, la successiva non deve finire sul foglio prima."""
        head_gone = False
        for row in range(self.page_list.count()):
            item = self.items[self._uid(row)]
            if item.uid in uids:
                head_gone = head_gone or not item.join_prev
            else:
                if head_gone and item.join_prev:
                    item.join_prev = False
                head_gone = False

    def _sync_join(self, item):
        index = next((i for i, it in enumerate(self.sheet_items) if it is item), None)
        self.join_btn.blockSignals(True)
        self.join_btn.setChecked(bool(item is not None and item.join_prev))
        self.join_btn.blockSignals(False)
        self.join_btn.setEnabled(index is not None and index > 0)

    def _sync_page_size(self, item):
        """Mostra la dimensione della pagina corrente; va fatto solo quando si cambia pagina."""
        uid = item.uid if item is not None else None
        if uid == self.size_synced_uid:
            return
        self.size_synced_uid = uid
        self.undo_key = None
        width = item.print_width if item is not None else None
        index = next((i for i, (_, v) in enumerate(PAGE_SIZES) if v == width), len(PAGE_SIZES) - 1)
        custom = PAGE_SIZES[index][1] == CUSTOM_SIZE
        for widget in (self.page_size, self.page_width):
            widget.blockSignals(True)
        self.page_size.setCurrentIndex(index)
        if custom:
            self.page_width.setValue(width)
        for widget in (self.page_size, self.page_width):
            widget.blockSignals(False)
        self.page_width.setVisible(custom)

    def on_skip_blank(self, *args):
        self.store_settings()
        for row in range(self.page_list.count()):
            self._update_row(row)
        self.recompose()

    def on_dpi_changed(self, *args):
        self.store_settings()
        pdfs = sorted({it.src.source for it in self.items.values() if it.src.source.lower().endswith('.pdf')})
        if pdfs:
            self.statusBar().showMessage('Rilettura dei PDF alla nuova risoluzione…')
            self.reload_sources(pdfs)

    # ---------------------------------------------------------------- caricamento
    def select_files(self):
        start = str(self.stored.value('last_dir', str(Path.home() / 'Documents')))
        pattern = ' '.join('*' + e for e in sorted(SUPPORTED))
        paths, _ = QFileDialog.getOpenFileNames(self, 'Aggiungi documenti (puoi selezionarne molti)', start,
                                                f'Documenti e foto ({pattern});;Tutti i file (*.*)')
        if paths:
            self.stored.setValue('last_dir', str(Path(paths[0]).parent))
            self.add_paths(paths)

    def select_folder(self):
        start = str(self.stored.value('last_dir', str(Path.home() / 'Documents')))
        folder = QFileDialog.getExistingDirectory(self, 'Aggiungi tutti i documenti di una cartella', start)
        if folder:
            self.stored.setValue('last_dir', folder)
            self.add_paths([folder])

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.add_paths(paths)
            event.acceptProposedAction()

    def add_paths(self, paths, auto_out=None, restore=None, auto_print=False):
        files = collect_files(paths)
        if not files:
            if paths:
                self.statusBar().showMessage('Nessun file PDF o immagine riconosciuto.')
            return
        if auto_out:
            for f in files:
                self.auto_sources[f.lower()] = auto_out
        if auto_print:
            for f in files:
                self.auto_print_sources[f.lower()] = True
        dpi = int(self.dpi.currentText())
        with self.load_lock:
            self.load_queue.extend((f, restore or {}, dpi) for f in files)
            start = not self.loading
            self.loading = True
        self.statusBar().showMessage(f'Lettura di {len(files)} file…')
        if start:
            threading.Thread(target=self._loader, daemon=True).start()
        self._enable()

    def _loader(self):
        while True:
            with self.load_lock:
                if not self.load_queue:
                    self.loading = False
                    break
                path, restore, dpi = self.load_queue.pop(0)
            try:
                for page in iter_pages(path, dpi):
                    self.bridge.page_loaded.emit((page, restore))
            except Exception as exc:
                self.bridge.load_error.emit(path, str(exc))
            self.bridge.source_done.emit(path)
        self.bridge.load_finished.emit()

    def on_page_loaded(self, payload):
        page, restore = payload
        # Una rilettura restituisce una pagina sola: le sue copie si ricreano dagli stati salvati.
        for old in restore.get((page.source.lower(), page.number)) or [None]:
            item = PageItem(self.next_uid, page)
            self.next_uid += 1
            if old:
                item.corners, item.rotation, item.mode, item.include, item.print_width, item.free_pos, \
                    item.join_prev = old
            self.items[item.uid] = item
            self._insert_row(item, self.page_list.count())
            for rows, _current in self.undo_stack:    # annullare non deve far sparire cio' che si importa dopo
                rows.append(self._item_state(item))
            self.submit(item)
        if self.page_list.currentRow() < 0:
            self.page_list.setCurrentRow(0)

    def _insert_row(self, item, position):
        row = QListWidgetItem()
        row.setData(Qt.ItemDataRole.UserRole, item.uid)
        row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsDragEnabled)
        row.setSizeHint(QSize(240, 108))
        self.page_list.blockSignals(True)
        self.page_list.insertItem(position, row)
        self.page_list.blockSignals(False)
        self._update_row(position)

    def on_load_error(self, path, message):
        self.load_errors.append(f'{Path(path).name}: {message}')

    def on_source_done(self, path):
        self.loaded_sources.add(path.lower())
        self._check_auto_export(path)

    def on_load_finished(self):
        if self.load_errors:
            QMessageBox.warning(self, 'Alcuni file non sono stati letti', '\n'.join(self.load_errors[:15]))
            self.load_errors = []
        if self.reload_order is not None:
            self._restore_order()
        self._progress()
        self._enable()

    def _restore_order(self):
        """Dopo una rilettura ogni pagina torna al suo posto: la composizione dipende dall'ordine."""
        order, self.reload_order = self.reload_order, None
        rows = [self._uid(r) for r in range(self.page_list.count())]
        pools = {}
        for uid in rows:
            pools.setdefault(self.items[uid].key, []).append(uid)
        wanted = []
        for kind, value in order:
            if kind == 'pagina' and value in self.items:
                wanted.append(value)
            elif kind == 'riletta' and pools.get(value):
                wanted.append(pools[value].pop(0))
        wanted += [uid for uid in rows if uid not in set(wanted)]
        self.page_list.blockSignals(True)
        widgets = {self._uid(0): self.page_list.takeItem(0) for _ in rows}
        for uid in wanted:
            self.page_list.addItem(widgets[uid])
        self.page_list.blockSignals(False)
        if wanted:
            self.page_list.setCurrentRow(min(self.reload_row, len(wanted) - 1),
                                         QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.recompose()

    def reload_sources(self, sources):
        keep = {}
        dpi_now = int(self.dpi.currentText())
        self.undo_stack.clear()               # le pagine rilette sostituiscono quelle in memoria
        self.undo_btn.setEnabled(False)
        self.reload_row = max(0, self.page_list.currentRow())
        self.reload_order = [('riletta', self.items[u].key) if self.items[u].src.source in sources else ('pagina', u)
                             for u in [self._uid(r) for r in range(self.page_list.count())]]
        for uid in [self._uid(r) for r in range(self.page_list.count())]:
            it = self.items[uid]
            if it.src.source in sources:
                corners = it.corners
                if corners is not None and getattr(it, 'dpi', None):
                    corners = [(x * dpi_now / it.dpi, y * dpi_now / it.dpi) for x, y in corners]
                keep.setdefault(it.key, []).append((corners, it.rotation, it.mode, it.include, it.print_width,
                                                    it.free_pos, it.join_prev))
        self._remove_uids([u for u, it in self.items.items() if it.src.source in sources])
        self.add_paths(sources, restore=keep)

    # ---------------------------------------------------------------- elaborazione
    def submit(self, item: PageItem):
        item.version += 1
        item.dpi = int(self.dpi.currentText())
        version, settings = item.version, self.params()
        corners, rotation, mode, detection = item.corners, item.rotation, item.mode, item.detection
        src = item.src
        self.pending += 1
        self._progress()

        def job():
            if item.version != version:          # superato da una modifica piu' recente
                self.bridge.result.emit(item.uid, version, None, None, 'superato')
                return
            try:
                det = detection
                if det is None and src.is_photo and corners is None and settings.crop_document:
                    det = detect_document(src.gray, src.color_small)
                res = process_page(src, settings, corners, rotation, mode, det)
                self.bridge.result.emit(item.uid, version, res, det, '')
            except Exception as exc:
                self.bridge.result.emit(item.uid, version, None, None, f'{exc}\n{traceback.format_exc()}')
        self.pool.submit(job)

    def reprocess_all(self):
        for row in range(self.page_list.count()):
            self.submit(self.items[self._uid(row)])

    def on_result(self, uid, version, result, detection, error):
        self.pending = max(0, self.pending - 1)
        item = self.items.get(uid)
        if item is not None and version == item.version:
            if detection is not None:
                item.detection = detection
            item.result, item.error = result, error
            if error:
                self._log(error)
            row = self._row_of(uid)
            if row is not None:
                self._update_row(row)
            if self.current_item() is item:
                self.show_current()
            self._check_auto_export(item.src.source)
        self._progress()
        self.recompose_timer.start()
        if self.pending == 0:
            self._update_banner()
        self._enable()

    def _progress(self):
        total = self.page_list.count()
        if self.pending == 0 and not self.loading:
            self.progress.setValue(100 if total else 0)
            if total:
                self.statusBar().showMessage('Pronto. Controlla l\'anteprima e poi Salva o Stampa.', 6000)
        else:
            done = max(0, total - self.pending)
            self.progress.setValue(int(done * 100 / max(1, total)))
            self.statusBar().showMessage(f'Elaborazione… {done}/{total} pagine')

    # ---------------------------------------------------------------- elenco pagine
    def _uid(self, row):
        return self.page_list.item(row).data(Qt.ItemDataRole.UserRole)

    def _row_of(self, uid):
        for row in range(self.page_list.count()):
            if self._uid(row) == uid:
                return row
        return None

    def current_item(self):
        row = self.page_list.currentRow()
        if row < 0 or row >= self.page_list.count():
            return None
        return self.items.get(self._uid(row))

    def selected_items(self):
        rows = sorted({self.page_list.row(i) for i in self.page_list.selectedItems()})
        if not rows and self.current_item() is not None:
            return [self.current_item()]
        return [self.items[self._uid(r)] for r in rows]

    def _included(self, item):
        if item.result is None:
            return False
        if item.include is not None:
            return item.include
        return not (self.skip_blank.isChecked() and item.result.blank)

    def _update_row(self, row):
        # Cambiare icona o testo emette itemChanged: senza blocco sembrerebbe un clic sulla spunta.
        self.page_list.blockSignals(True)
        try:
            self._fill_row(row)
        finally:
            self.page_list.blockSignals(False)

    def _fill_row(self, row):
        widget = self.page_list.item(row)
        item = self.items[self._uid(row)]
        res = item.result
        label = item.name if len(item.name) < 30 else item.name[:27] + '…'
        multi = sum(1 for it in self.items.values() if it.src.source == item.src.source) > 1
        lines = [label + (f' · pag. {item.src.number}' if multi else '')]
        color = '#93a7c4'
        if item.error:
            lines.append('✖ errore di elaborazione')
            color = '#f87171'
        elif res is None:
            lines.append('⏳ in elaborazione…')
        else:
            if res.blank:
                lines.append('○ pagina vuota')
            elif res.crop in ('auto', 'manuale'):
                lines.append('✓ ' + ('scontornata' if res.crop == 'auto' else 'bordi manuali'))
                color = '#86efac'
            elif res.crop == 'verifica':
                lines.append('⚠ controlla i bordi')
                color = '#fbbf24'
            else:
                lines.append('• pagina intera')
            extra = []
            if res.card:
                extra.append('tessera')
            extra.append({'testo': 'testo', 'misto': 'testo e immagini', 'foto': 'foto/grafica'}[res.kind])
            if item.mode:
                extra.append(MODE_LABELS[MODES.index(item.mode)].split(' (')[0].lower())
            if item.rotation % 4:
                extra.append(f'ruotata {90 * (item.rotation % 4)}°')
            if item.print_width is not None:
                extra.append(f'{item.print_width:.1f} mm'.replace('.0 mm', ' mm').replace('.', ','))
            lines.append(' · '.join(extra))
            thumb = res.image
            h, w = thumb.shape
            f = 192. / max(h, w)
            small = cv2.resize(thumb, (max(1, int(w * f)), max(1, int(h * f))), interpolation=cv2.INTER_AREA)
            widget.setIcon(QIcon(gray_pixmap(small)[0]))
        if res is None and widget.icon().isNull():
            g = item.src.gray
            f = 192. / max(g.shape)
            small = cv2.resize(g, (max(1, int(g.shape[1] * f)), max(1, int(g.shape[0] * f))), interpolation=cv2.INTER_AREA)
            widget.setIcon(QIcon(gray_pixmap(small)[0]))
        widget.setText('\n'.join(lines))
        widget.setForeground(QBrush(QColor(color)))
        widget.setCheckState(Qt.CheckState.Checked if self._included(item) else Qt.CheckState.Unchecked)
        widget.setToolTip(item.src.source + (f'\n{res.crop_text}' if res else ''))

    def on_item_changed(self, widget):
        item = self.items.get(widget.data(Qt.ItemDataRole.UserRole))
        if item is None or item.result is None:
            return
        checked = widget.checkState() == Qt.CheckState.Checked
        if checked != self._included(item):
            self._remember()
            item.include = checked
            self.recompose()
            self._enable()

    def page_menu(self, pos):
        if self.current_item() is None:
            return
        menu = QMenu(self)
        menu.addAction('📐 Bordi del documento…', self.edit_corners)
        menu.addAction('↺ Torna allo scontorno automatico', self.reset_selected)
        menu.addSeparator()
        menu.addAction('⟲ Ruota a sinistra', lambda: self.rotate_selected(-1))
        menu.addAction('⟳ Ruota a destra', lambda: self.rotate_selected(1))
        menu.addAction('⟳ Capovolgi (180°)', lambda: self.rotate_selected(2))
        sub = menu.addMenu('Modalità solo per questa pagina')
        sub.addAction('Come impostazione generale', lambda: self.set_mode_selected(None))
        for key, label in zip(MODES, MODE_LABELS):
            sub.addAction(label, lambda k=key: self.set_mode_selected(k))
        menu.addSeparator()
        menu.addAction('📄 Duplica sullo stesso foglio', self.duplicate_selected)
        menu.addAction('🗑 Togli dall\'elenco', self.remove_selected)
        menu.exec(self.page_list.mapToGlobal(pos))

    def rotate_selected(self, quarter):
        if self.selected_items():
            self._remember()
        for item in self.selected_items():
            item.rotation = (item.rotation + quarter) % 4
            if quarter % 2 and item.print_width is not None and item.result is not None:
                h, w = item.result.image.shape      # stessa scala: la larghezza diventa la vecchia altezza
                item.print_width = item.print_width * h / w
                self.size_synced_uid = None
            self.submit(item)
            self._update_row(self._row_of(item.uid))

    def set_mode_selected(self, mode):
        self._remember()
        for item in self.selected_items():
            item.mode = mode
            self.submit(item)

    def reset_selected(self):
        self._remember()
        for item in self.selected_items():
            item.corners = None
            self.submit(item)

    def remove_selected(self):
        items = self.selected_items()
        if items:
            self._remember()
            self._remove_uids([it.uid for it in items])
            self.statusBar().showMessage('Pagina eliminata. Ctrl+Z per annullare.', 6000)

    def _remove_uids(self, uids):
        uids = set(uids)
        self._release_joined(uids)
        self.page_list.blockSignals(True)
        for row in reversed(range(self.page_list.count())):
            if self._uid(row) in uids:
                self.page_list.takeItem(row)
        self.page_list.blockSignals(False)
        for uid in uids:
            item = self.items.pop(uid, None)
            if item:
                item.version += 1000     # i risultati in arrivo vengono ignorati
        self.show_current()
        self.recompose()
        self._update_banner()
        self._enable()

    def clear_all(self):
        if self.items:
            self._remember()
        self._remove_uids(list(self.items))
        self.loaded_sources.clear()
        self.before.set_array(None)
        self.after.clear_sheet()
        self.summary.setText('')
        self._progress()

    def edit_corners(self):
        item = self.current_item()
        if item is None:
            return
        editor = CornerEditor(item, self)
        if editor.exec() == QDialog.DialogCode.Accepted:
            self._remember()
            item.corners = editor.corners()
            item.include = None if item.include is False else item.include
            self.submit(item)
            self._update_row(self._row_of(item.uid))

    def review_next(self):
        for row in range(self.page_list.count()):
            item = self.items[self._uid(row)]
            if item.result is not None and item.result.crop == 'verifica':
                self.page_list.setCurrentRow(row, QItemSelectionModel.SelectionFlag.ClearAndSelect)
                self.edit_corners()
                return

    def _update_banner(self):
        todo = [it for it in self.items.values() if it.result is not None and it.result.crop == 'verifica']
        if todo:
            self.banner_label.setText(f'⚠  {len(todo)} pagin{"a" if len(todo) == 1 else "e"} con bordo incerto: '
                                      'per sicurezza sono state lasciate intere. Controlla e sistema gli angoli.')
            self.banner.show()
        else:
            self.banner.hide()

    # ---------------------------------------------------------------- anteprima
    def ordered_included(self):
        out = []
        for row in range(self.page_list.count()):
            item = self.items[self._uid(row)]
            if self._included(item):
                out.append(item)
        return out

    def layout_params(self):
        return (self.layout_keys[self.layout_mode.currentIndex()], self.content_width.value(), self.margin.value())

    def make_sheets(self, items):
        layout, width, margin = self.layout_params()
        joined = self._effective_joined(items)
        return compose_sheets([it.result.image.shape for it in items], layout, width, margin,
                              [it.result.card for it in items], [it.print_width for it in items],
                              [it.free_pos for it in items], [joined.get(it.uid, False) for it in items])

    def _effective_joined(self, items):
        """Unioni valide per questo gruppo: se la prima pagina di un foglio manca (esclusa, o di un altro
        file nel salvataggio per file), le successive restano insieme ma non finiscono sul foglio prima."""
        members = {it.uid for it in items}
        joined, head_missing = {}, False
        for row in range(self.page_list.count()):
            item = self.items[self._uid(row)]
            if item.uid in members:
                joined[item.uid] = item.join_prev and not head_missing
                head_missing = False
            elif not item.join_prev:
                head_missing = True
        return joined

    def recompose(self):
        self.sheet_items = self.ordered_included()
        self.sheets = self.make_sheets(self.sheet_items) if self.sheet_items else []
        if self.sheet_items:
            before = np.mean([it.result.before for it in self.sheet_items])
            after = np.mean([it.result.after for it in self.sheet_items])
            excluded = sum(1 for it in self.items.values() if it.result is not None and not self._included(it))
            pages, sheets = len(self.sheet_items), len(self.sheets)
            text = f'{pages} pagin{"a" if pages == 1 else "e"} → {sheets} fogl{"io" if sheets == 1 else "i"} A4' \
                   f'   ·   copertura stimata {before:.1f}% → {after:.1f}%'.replace('.', ',')
            if excluded:
                text += f'   ·   {excluded} esclus{"a" if excluded == 1 else "e"}'
            self.summary.setText(text)
        else:
            self.summary.setText('')
        self.show_current()
        self._enable()

    def show_current(self):
        item = self.items.get(self.pinned_uid) or self.current_item()
        self._sync_page_size(item)
        self._enable()
        self._sync_join(item)
        self.shown_sheet = None
        self.prev_sheet_btn.setEnabled(False)
        self.next_sheet_btn.setEnabled(False)
        if item is None:
            self.before.set_array(None)
            self.after.clear_sheet()
            return
        res = item.result
        corners, color = None, '#22c55e'
        if item.corners is not None:
            corners, color = item.corners, '#38bdf8'
        elif res is not None and res.corners is not None:
            corners = res.corners
            color = '#22c55e' if res.crop == 'auto' else '#f59e0b'
        self.before.set_array(item.src.gray, corners, color)
        self.before_title.setText(f'ORIGINALE · {item.name}' + (f' · pag. {item.src.number}' if item.src.number > 1 else '')
                                  + (f'   —   {res.crop_text}' if res else ''))
        if res is None:
            self.after.clear_sheet('Elaborazione in corso…')
            return
        index = next((i for i, s in enumerate(self.sheet_items) if s is item), None)
        if index is None:
            preview = compose_sheets([res.image.shape], 'adatta', *self.layout_params()[1:], None,
                                     [item.print_width])[0]
            self.after.set_sheet(preview, [res.image], 0, editable=False)
            self.after_title.setText('ESCLUSA DALLA STAMPA (spunta la pagina per includerla)')
            return
        for n, sheet in enumerate(self.sheets):
            if any(p.index == index for p in sheet.items):
                self.after.set_sheet(sheet, [it.result.image for it in self.sheet_items], index)
                x0, y0, x1, y1 = next(p.rect for p in sheet.items if p.index == index)
                width_mm, height_mm = (x1 - x0) / engine.MM, (y1 - y0) / engine.MM
                reduced = item.print_width is not None and width_mm < item.print_width - .5
                rects = [p.rect for p in sheet.items]
                overlap = any(min(a[2], b[2]) - max(a[0], b[0]) > engine.MM and min(a[3], b[3]) - max(a[1], b[1]) > engine.MM
                              for i, a in enumerate(rects) for b in rects[i + 1:])
                self.after_title.setText(f'FOGLIO A4 {n + 1} DI {len(self.sheets)}'
                                         + ('  · orizzontale' if sheet.landscape else '')
                                         + f'  · pagina {width_mm:.0f} × {height_mm:.0f} mm'
                                         + ('  · ⚠ pagine sovrapposte' if overlap else '')
                                         + ('  · ridotta per entrare nel foglio' if reduced else ''))
                self.shown_sheet = n
                self.prev_sheet_btn.setEnabled(n > 0)
                self.next_sheet_btn.setEnabled(n + 1 < len(self.sheets))
                break

    # ---------------------------------------------------------------- uscita
    def _unique(self, path: Path):
        if not path.exists():
            return path
        for n in range(2, 999):
            candidate = path.with_name(f'{path.stem} ({n}){path.suffix}')
            if not candidate.exists():
                return candidate
        return path

    def export_pdf(self):
        items = self.ordered_included()
        if not items:
            return
        sources = list(dict.fromkeys(it.src.source for it in items))
        per_file = False
        if len(sources) > 1:
            box = QMessageBox(self)
            box.setWindowTitle('Salva PDF')
            box.setText(f'Hai {len(items)} pagine da {len(sources)} file diversi. Come vuoi salvarle?')
            one = box.addButton('Un unico PDF', QMessageBox.ButtonRole.AcceptRole)
            many = box.addButton('Un PDF per ogni file', QMessageBox.ButtonRole.AcceptRole)
            box.addButton('Annulla', QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() not in (one, many):
                return
            per_file = box.clickedButton() is many
        try:
            if per_file:
                folder = QFileDialog.getExistingDirectory(self, 'Cartella dove salvare i PDF puliti',
                                                          str(Path(sources[0]).parent))
                if not folder:
                    return
                saved = []
                for source in sources:
                    group = [it for it in items if it.src.source == source]
                    target = self._unique(Path(folder) / (Path(source).stem + '_PULITO.pdf'))
                    save_pdf_sheets(self.make_sheets(group), [it.result.image for it in group], str(target),
                                    Path(source).stem)
                    saved.append(target.name)
                self.statusBar().showMessage(f'{len(saved)} PDF salvati in {folder}')
                QMessageBox.information(self, 'PDF pronti', f'Salvati {len(saved)} PDF in:\n{folder}')
            else:
                first = Path(sources[0])
                name = first.stem + '_PULITO.pdf' if len(sources) == 1 else 'Documenti_PULITI.pdf'
                proposal = str(self._unique(first.with_name(name)))
                filename, _ = QFileDialog.getSaveFileName(self, 'Salva documento pulito', proposal, 'PDF (*.pdf)')
                if not filename:
                    return
                save_pdf_sheets(self.make_sheets(items), [it.result.image for it in items], filename, Path(filename).stem)
                self.statusBar().showMessage('PDF salvato: ' + filename)
                box = QMessageBox(self)
                box.setWindowTitle('PDF pronto')
                box.setText('File salvato:\n' + filename)
                open_btn = box.addButton('Apri il PDF', QMessageBox.ButtonRole.ActionRole)
                box.addButton('OK', QMessageBox.ButtonRole.AcceptRole)
                box.exec()
                if box.clickedButton() is open_btn:
                    os.startfile(filename)
        except Exception as exc:
            QMessageBox.critical(self, 'Errore salvataggio', str(exc))

    def print_pages(self, choose=False):
        """Stampa diretta sulla stampante scelta nel Centro stampa; senza una stampante
        scelta (o con Ctrl+Maiusc+P) si apre la finestra di stampa di Windows."""
        items = self.ordered_included()
        if not items:
            return
        target = self.profilo.stampante
        if not choose and target and target in cs.stampanti_qt():
            sheets = self.make_sheets(items)
            document = build_document(sheets, [it.result.image for it in items])
            try:
                cs.stampa_documento(document, target, self.profilo, titolo='AI Toner Saver - ' + items[0].name)
                self.statusBar().showMessage(f'{len(sheets)} fogli inviati a {target} '
                                             f'({self.profilo.copie} copie). Ctrl+Maiusc+P per un\'altra stampante.')
            except Exception as exc:
                QMessageBox.critical(self, 'Errore di stampa', str(exc))
            finally:
                document.close()
            return
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setDocName('AI Toner Saver - ' + items[0].name)
        names = cs.stampanti_qt()
        preferred = target or str(self.stored.value('printer', ''))
        match = preferred if preferred in names else next((n for n in names if not cs.e_virtuale(n)), None)
        if match:
            printer.setPrinterName(match)
        printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle('Stampa')
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if not printer.isValid():
            QMessageBox.warning(self, 'Stampante non valida', 'Installa/configura la stampante in Windows e riprova.')
            return
        if printer.printerName() == cs.NOME_VIRTUALE:
            QMessageBox.warning(self, 'Stampante virtuale', 'Hai scelto «AI Toner Saver» stessa: scegli una '
                                'stampante vera, altrimenti il foglio tornerebbe qui.')
            return
        self.stored.setValue('printer', printer.printerName())
        printer.setFullPage(True)
        sheets = self.make_sheets(items)
        document = build_document(sheets, [it.result.image for it in items])
        try:
            cs.disegna(printer, cs.immagini_documento(document))
            self.statusBar().showMessage(f'{len(sheets)} fogli inviati alla stampante {printer.printerName()}.')
        except Exception as exc:
            QMessageBox.critical(self, 'Errore di stampa', str(exc))
        finally:
            document.close()

    # ---------------------------------------------------------------- centro stampa
    def open_print_center(self):
        self.show_window()
        dialog = cs.CentroStampa(self, self.profilo, APP_DIR, self.sink is not None)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.profilo.salva(self.stored)
            self._update_print_button()
            nomi = dict(cs.ARRIVI)
            self.statusBar().showMessage('Centro stampa: ' + nomi.get(self.profilo.arrivo, ''), 8000)

    def _update_print_button(self):
        target = self.profilo.stampante
        if target and target in cs.stampanti_qt():
            short = target if len(target) <= 22 else target[:20] + '…'
            self.print_btn.setText('🖨 Stampa su ' + short)
            self.print_btn.setToolTip(f'Stampa subito su {target}. Ctrl+Maiusc+P per scegliere un\'altra stampante.')
        else:
            self.print_btn.setText('🖨 Stampa')
            self.print_btn.setToolTip('Scegli la stampante. Nel Centro stampa puoi fissarne una per stampare in un clic.')

    def _check_auto_print(self, source):
        """Stampa virtuale in modalità «pulisci e stampa»: appena tutte le pagine del lavoro
        sono pulite, vanno dritte sulla stampante vera e lasciano l'elenco."""
        key = source.lower()
        if key not in self.auto_print_sources or key not in self.loaded_sources:
            return
        group = [self.items[self._uid(r)] for r in range(self.page_list.count())
                 if self.items[self._uid(r)].src.source.lower() == key]
        if not group or any(it.result is None and not it.error for it in group):
            return
        del self.auto_print_sources[key]
        printable = [it for it in group if self._included(it)]
        target = self.profilo.stampante
        if not printable:
            self._remove_uids([it.uid for it in group])
            return
        sheets = self.make_sheets(printable)
        document = build_document(sheets, [it.result.image for it in printable])
        try:
            cs.stampa_documento(document, target, self.profilo, titolo='AI Toner Saver - ' + Path(source).stem)
            self._notify('Stampa inviata', f'{len(sheets)} fogli puliti inviati a {target}.')
            self._remove_uids([it.uid for it in group])
        except Exception as exc:
            self._log(f'Stampa automatica {source}: {exc}')
            self._notify('Stampa non riuscita', f'{exc} Il lavoro resta aperto in anteprima.')
            self.show_window()
        finally:
            document.close()

    # ---------------------------------------------------------------- icona vicino all'orologio
    def _make_tray(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(QIcon(str(ICON_FILE)), self)
        tray.setToolTip(APP_NAME + ' · stampante virtuale')
        menu = QMenu(self)
        menu.addAction('Apri AI Toner Saver', self.show_window)
        menu.addAction('Centro stampa…', self.open_print_center)
        menu.addAction('Stampe ricevute', self.open_received_folder)
        menu.addSeparator()
        menu.addAction('Esci', self.quit_app)
        tray.setContextMenu(menu)
        tray.activated.connect(self._tray_activated)
        tray.show()
        self.tray = tray

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def _notify(self, title, text):
        if self.tray is not None:
            self.tray.showMessage(title, text, QIcon(str(ICON_FILE)), 6000)
        self.statusBar().showMessage(f'{title}: {text}', 10000)

    def show_window(self):
        if self.isMinimized() or not self.isVisible():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def open_received_folder(self):
        folder = self._received_dir()
        folder.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(folder))
        except (AttributeError, OSError):
            self._notify('Stampe ricevute', str(folder))

    def _received_dir(self):
        return APP_DIR / 'stampante_ricezione'

    def quit_app(self):
        self._quitting = True
        self.close()
        QApplication.quit()

    # ---------------------------------------------------------------- cartella automatica
    def _restore_watch(self):
        folder = str(self.stored.value('watch_folder', ''))
        self._sink_dir = folder
        self.watch_label.setText(self._short(folder) if folder else '(nessuna cartella)')
        if folder and str(self.stored.value('watch_on', 'false')).lower() == 'true' and Path(folder).is_dir():
            self.watch_check.setChecked(True)

    def _short(self, folder):
        return folder if len(folder) < 40 else '…' + folder[-38:]

    def choose_watch_folder(self):
        start = str(self.stored.value('watch_folder', '')) or str(Path.home() / 'Documents')
        folder = QFileDialog.getExistingDirectory(self, 'Cartella automatica: i file messi qui vengono puliti da soli',
                                                  start)
        if folder:
            self.stored.setValue('watch_folder', folder)
            self._sink_dir = folder
            self.watch_label.setText(self._short(folder))
            if self.watch_check.isChecked():
                self.toggle_watch(False)
                self.toggle_watch(True)
            else:
                self.watch_check.setChecked(True)

    # ---------------------------------------------------------------- stampante virtuale
    def _start_job_sink(self):
        """La stampante 'AI Toner Saver' (driver PDF integrato di Windows) manda i lavori
        su 127.0.0.1:9100; qui li raccoglie un listener locale dentro l'app."""
        try:
            sink = _JobSink(('127.0.0.1', SINK_PORT), _JobSinkHandler)
        except OSError as exc:
            self._log(f'Stampante virtuale: porta {SINK_PORT} non disponibile ({exc})')
            return None
        sink.app = self
        threading.Thread(target=sink.serve_forever, daemon=True).start()
        return sink

    def receive_job(self, data):
        """Salva un lavoro della stampante virtuale nella cartella automatica.
        Chiamato dal thread di rete: solo file e log, niente GUI."""
        folder = getattr(self, '_sink_dir', '') if self.profilo.arrivo == 'anteprima' else ''
        out_dir = Path(folder) if folder and Path(folder).is_dir() else self._received_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
        target = self._unique(out_dir / (time.strftime('stampante_%Y%m%d_%H%M%S') + '.pdf'))
        tmp = target.with_name(target.stem + '.tmp')
        tmp.write_bytes(data)
        os.replace(tmp, target)
        self._log(f'Stampante virtuale: lavoro ricevuto {target.name} ({len(data)} byte)')
        self.job_arrived.emit(str(target))

    def toggle_watch(self, on):
        folder = str(self.stored.value('watch_folder', ''))
        if self.watcher.directories():
            self.watcher.removePaths(self.watcher.directories())
        self.watch_timer.stop()
        if on and not (folder and Path(folder).is_dir()):
            self.watch_check.blockSignals(True)
            self.watch_check.setChecked(False)
            self.watch_check.blockSignals(False)
            self.choose_watch_folder()
            return
        self.stored.setValue('watch_on', bool(on))
        if on:
            self.watcher.addPath(folder)
            out = Path(folder) / 'Puliti'
            # I file gia' presenti e gia' puliti non vengono rifatti.
            self.watch_seen = {}
            for f in collect_files([folder]):
                if (out / (Path(f).stem + '_PULITO.pdf')).exists():
                    self.watch_seen[f.lower()] = 'fatto'
            self.watch_timer.start()
            self.statusBar().showMessage(f'Cartella automatica attiva: {folder}', 8000)

    def scan_watch_folder(self):
        folder = str(self.stored.value('watch_folder', ''))
        if not self.watch_check.isChecked() or not Path(folder).is_dir():
            self.watch_timer.stop()
            return
        ready, waiting = [], False
        for f in collect_files([folder]):
            key = f.lower()
            if self.watch_seen.get(key) == 'fatto':
                continue
            try:
                stat = os.stat(f)
            except OSError:
                continue
            signature = (stat.st_size, stat.st_mtime)
            if self.watch_seen.get(key) == signature and time.time() - stat.st_mtime > 1.5:
                self.watch_seen[key] = 'fatto'
                ready.append(f)
            else:
                self.watch_seen[key] = signature      # file ancora in copia: si riprova tra poco
                waiting = True
        if ready:
            out = Path(folder) / 'Puliti'
            out.mkdir(exist_ok=True)
            self.add_paths(ready, auto_out=str(out))
        if not waiting:
            self.watch_timer.stop()

    def _check_auto_export(self, source):
        self._check_auto_print(source)
        out = self.auto_sources.get(source.lower())
        if not out or source.lower() not in self.loaded_sources:
            return
        group = [self.items[self._uid(r)] for r in range(self.page_list.count())
                 if self.items[self._uid(r)].src.source.lower() == source.lower()]
        if not group or any(it.result is None and not it.error for it in group):
            return
        del self.auto_sources[source.lower()]
        group = [it for it in group if self._included(it)]
        if not group:
            return
        target = self._unique(Path(out) / (Path(source).stem + '_PULITO.pdf'))
        try:
            save_pdf_sheets(self.make_sheets(group), [it.result.image for it in group], str(target), Path(source).stem)
            self.statusBar().showMessage(f'Cartella automatica: salvato {target.name}', 10000)
        except Exception as exc:
            self._log(f'Salvataggio automatico {source}: {exc}')

    # ---------------------------------------------------------------- varie
    def _log(self, text):
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            with open(LOG_DIR / 'errori.log', 'a', encoding='utf-8') as f:
                f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + text + '\n')
        except OSError:
            pass

    def receive_paths(self, paths):
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
        if paths:
            self.add_paths(paths)

    def _on_job_arrived(self, path):
        """Lavoro della stampante virtuale arrivato. Secondo il Centro stampa: anteprima
        (finestra in primo piano), pulizia e stampa diretta, oppure inoltro dell'originale."""
        mode = self.profilo.arrivo
        target = self.profilo.stampante
        if mode != 'anteprima' and not (target and target in cs.stampanti_qt()):
            self._notify('Stampante di uscita non trovata', f'«{target or "nessuna"}» non è disponibile: '
                         'il lavoro resta in anteprima.')
            mode = 'anteprima'
        if mode == 'originale':
            try:
                sheets = cs.stampa_pdf(path, target, self.profilo)
                self._notify('Stampa inoltrata', f'{sheets} pagine inviate a {target} senza modifiche.')
                return
            except Exception as exc:
                self._log(f'Inoltro {path}: {exc}')
                self._notify('Inoltro non riuscito', f'{exc} Il lavoro resta in anteprima.')
                mode = 'anteprima'
        if mode == 'pulisci_stampa':
            self.add_paths([path], auto_print=True)
            self._notify('Stampa ricevuta', f'Pulizia in corso, poi va a {target}.')
            return
        self.show_window()
        folder = str(self.stored.value('watch_folder', ''))
        gestita = (self.watch_check.isChecked() and folder and Path(folder).is_dir()
                   and str(Path(path).parent).casefold() == str(Path(folder)).casefold())
        if not gestita:
            self.add_paths([path])

    def closeEvent(self, event):
        stays = (not self._quitting and self.tray is not None and self.profilo.resta_attivo
                 and self.sink is not None and cs.NOME_VIRTUALE in cs.stampanti_qt())
        if stays:
            event.ignore()
            self.store_settings()
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self._notify('AI Toner Saver resta attivo', 'È vicino all\'orologio, pronto a ricevere le stampe. '
                             'Per chiuderlo: tasto destro sull\'icona ▸ Esci.')
            return
        if self.tray is not None:
            self.tray.hide()
        if getattr(self, 'sink', None) is not None:
            self.sink.shutdown()
        self.store_settings()
        self.pool.shutdown(wait=False, cancel_futures=True)
        super().closeEvent(event)


# --------------------------------------------------------------------------- avvio

def excepthook(kind, value, tb):
    text = ''.join(traceback.format_exception(kind, value, tb))
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_DIR / 'errori.log', 'a', encoding='utf-8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + text + '\n')
    except OSError:
        pass
    if QApplication.instance():
        QMessageBox.critical(None, 'Errore imprevisto', f'{value}\n\nDettagli in {LOG_DIR / "errori.log"}')


def send_to_running(paths, attempts=1):
    message = ('\n'.join(paths) if paths else '').encode('utf-8') + b'\n<<FINE>>'
    for _ in range(attempts):
        socket = QLocalSocket()
        socket.connectToServer(SERVER_NAME)
        if socket.waitForConnected(500):
            socket.write(message)
            socket.flush()
            socket.waitForBytesWritten(2000)
            socket.disconnectFromServer()
            return True
        time.sleep(.25)
    return False


def main():
    sys.excepthook = excepthook
    flags = {a.lower() for a in sys.argv[1:] if a.startswith('--')}
    background = '--sfondo' in flags          # avvio con Windows: solo icona vicino all'orologio
    args = [a for a in sys.argv[1:] if a.strip() and not a.startswith('--')]
    try:      # senza questo la barra delle applicazioni mostra l'icona di Python
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('BITNBIT.AITonerSaver')
    except (AttributeError, OSError):
        pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QIcon(str(ICON_FILE)))
    app.setStyleSheet(STYLE)
    # Un solo programma aperto: i file scelti da Esplora risorse (anche molti insieme) arrivano
    # tutti nella stessa finestra.
    lock = QLockFile(str(LOCK_DIR / ('.' + SERVER_NAME + '.lock')))
    lock.setStaleLockTime(0)
    if not lock.tryLock(150):
        if background:
            return 0                          # e' gia' aperto: non serve una seconda copia
        if send_to_running(args, attempts=24):
            return 0
        lock.removeStaleLockFile()
        lock.tryLock(150)
    window = MainWindow(args or None)
    server = QLocalServer()
    QLocalServer.removeServer(SERVER_NAME)
    server.listen(SERVER_NAME)
    buffers = {}

    def on_connection():
        while server.hasPendingConnections():
            sock = server.nextPendingConnection()
            buffers[sock] = b''

            def read(s=sock):
                buffers[s] += bytes(s.readAll())
                if buffers[s].endswith(b'<<FINE>>'):
                    text = buffers.pop(s)[:-len(b'<<FINE>>')].decode('utf-8', 'replace')
                    window.receive_paths([p for p in text.splitlines() if p.strip()])
            sock.readyRead.connect(read)
    server.newConnection.connect(on_connection)
    if window.tray is not None:
        app.setQuitOnLastWindowClosed(False)   # la finestra si nasconde, l'icona resta
    if background and window.tray is not None:
        pass
    elif background:
        window.showMinimized()
    else:
        window.show()
    code = app.exec()
    lock.unlock()
    return code


if __name__ == '__main__':
    sys.exit(main())
