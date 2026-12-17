"""Punto de entrada de la aplicación gráfica."""
import sys
import traceback
from datetime import datetime

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from .core.settings import Settings
from .paths import data_dir
from .ui import theme
from .ui.main_window import MainWindow
from .ui.startup import choose_language, first_steps, open_organizer, synchronize


def _excepthook(kind, value, tb):
    """Cualquier error inesperado se muestra y se guarda en data/error.log."""
    text = "".join(traceback.format_exception(kind, value, tb))
    try:
        with open(data_dir() / "error.log", "a", encoding="utf-8") as f:
            f.write(f"\n=== {datetime.now().isoformat(timespec='seconds')}\n{text}")
    except OSError:
        pass
    QMessageBox.critical(None, "Schem Organizer", text[-3000:])


class App:
    def __init__(self):
        self.qt = QApplication(sys.argv)
        self.qt.setApplicationName("Schem Organizer")
        theme.apply(self.qt)
        self.settings = Settings()
        self.org = None
        self.window = None

    def run(self) -> int:
        sys.excepthook = _excepthook
        choose_language(self.settings)
        self.org = open_organizer(self.settings)
        if self.org is None:
            return 0
        sorted_result = first_steps(None, self.org, self.settings)
        to_classify = synchronize(None, self.org)
        self.window = MainWindow(self)
        self.window.show()
        if to_classify:
            QTimer.singleShot(0, lambda: self.window.import_files(to_classify))
        elif sorted_result == "history":
            QTimer.singleShot(0, self.window.history)
        return self.qt.exec()

    def rebuild_window(self):
        """Cambio de idioma: se vuelve a crear la ventana."""
        old = self.window
        self.window = MainWindow(self)
        self.window.show()
        old.close()

    def change_folder(self, new_path):
        """Otra carpeta schematics = otro perfil (se recupera si ya existía)."""
        previous = self.settings["schematics_path"]
        self.settings["schematics_path"] = str(new_path)
        org = open_organizer(self.settings, self.window)
        if org is None:
            self.settings["schematics_path"] = previous
            return
        self.org.close()
        self.org = org
        sorted_result = first_steps(self.window, self.org, self.settings)
        to_classify = synchronize(self.window, self.org)
        self.window.refresh()
        if to_classify:
            self.window.import_files(to_classify)
        elif sorted_result == "history":
            self.window.history()


def main() -> int:
    return App().run()
