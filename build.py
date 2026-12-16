"""
Crea el ejecutable portable con PyInstaller:

    pip install pyinstaller
    python build.py

Resultado: dist/SchemOrganizer(.exe). Cópialo donde quieras; creará su
carpeta "data" al lado la primera vez que lo abras.
"""
import PyInstaller.__main__

PyInstaller.__main__.run([
    "run.py",
    "--name", "SchemOrganizer",
    "--onefile",
    "--windowed",
    "--noconfirm",
    "--add-data", "schem_organizer/resources:schem_organizer/resources",
])
