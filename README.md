# Schem Organizer

Organiza automáticamente tus schematics de [Litematica](https://modrinth.com/mod/litematica)
(`.schem` y `.litematic`) en subcarpetas de tu carpeta `schematics`, y **aprende de ti** con el tiempo.

*English summary at the bottom.*

## Qué hace

1. Arrastras una o varias schems a la ventana.
2. Para **cada** archivo eliges una carpeta (opcional) y escribes una descripción breve.
3. El programa decide la carpeta usando tu descripción (lo que más pesa), la carpeta elegida,
   el nombre del archivo y lo aprendido antes.
   - **Si está seguro** (según el umbral de Ajustes), la coloca sin preguntar.
   - **Si no**, te muestra las 3 carpetas más probables y te deja añadir más descripción,
     elegir otra carpeta o crear una nueva. Si tu texto es más específico que la carpeta
     elegida, te propone crear una subcarpeta.
4. Al final, un **resumen** de dónde fue cada archivo.

- Archivos de **fuera** de schematics → se **copian** (el original no se toca).
- Archivos que **ya están dentro** de schematics → se **mueven**.
- Los nombres de archivo **nunca** se cambian (salvo que tú escribas uno nuevo cuando hay un conflicto).
- El contenido de las schems no se abre ni se interpreta; solo se calcula una huella (sha1)
  para reconocer un archivo si cambia de lugar.
- Funciona **100 % sin internet**.

Cada vez que se inicia (o con **Reescanear**) revisa la carpeta schematics:

- **Carpetas** renombradas, movidas, creadas o borradas, en el disco o en `categories.yaml`.
  Te pregunta por cada cambio y mantiene el disco y el YAML sincronizados.
- **Schems** nuevas o movidas fuera del programa: te pregunta si su ubicación es correcta;
  si lo es, aprende de ella. Si una schem se borra, lo aprendido se conserva.

**Historial**: puedes deshacer cualquier operación de los últimos 30 días. Al deshacer,
el programa también olvida lo que aprendió de esa operación.

## Uso

### Con el ejecutable
Descarga `SchemOrganizer.exe` (o el de tu sistema), ponlo en cualquier carpeta y ábrelo.
La primera vez te pedirá el idioma y tu carpeta `schematics`.

> Recomendación: la primera vez, empieza con la carpeta schematics **vacía**. El programa no
> aprende de lo que ya existe (podría estar desordenado).

### Desde el código fuente
Requiere Python 3.10 o superior.

```bash
pip install -r requirements.txt
python run.py
```

### Crear el ejecutable portable
```bash
pip install pyinstaller
python build.py
```
El resultado queda en `dist/`. Para Windows hay que ejecutarlo en Windows (y lo mismo para Mac o Linux).

## Portable: dónde se guarda todo

Todo va en la carpeta `data` **junto al ejecutable** (nunca en AppData):

```
data/
├── settings.json              idioma, umbral de confianza, carpeta activa
├── lang/                      (opcional) tus traducciones: reemplazan a las incluidas
├── error.log                  errores inesperados, si los hubo
├── cache/                     iconos generados para el tema (se pueden borrar)
└── profiles/<id>/             un perfil por cada carpeta schematics usada
    ├── profile.json           a qué carpeta pertenece
    ├── categories.yaml        árbol de categorías y palabras clave (editable a mano)
    ├── knowledge.db           lo aprendido, índice de archivos e historial
    └── backups/               archivos sobrescritos (para poder deshacer)
```

Si cambias de carpeta schematics se empieza un perfil nuevo; si vuelves a una carpeta ya usada,
se recupera todo lo aprendido.

## Editar `categories.yaml`

Botón **categories.yaml** de la barra superior (los cambios se aplican al reiniciar):

```yaml
synonyms:
  - [door, puerta]              # palabras sueltas que significan lo mismo

categories:
  Redstone:
    keywords: [redstone]
    children:
      Storage:
        children:
          Box Sorter:
            keywords: [box sorter, whitelister]
            codes: [BS, FLS]    # reconoce archivos como "BS002_algo.litematic"
```

- El nombre de la carpeta también cuenta como palabra clave.
- Mayúsculas, tildes, plurales simples y el orden de las palabras no importan.
- Si **renombras** una carpeta en el YAML, el programa te pregunta y la renombra en el disco.
  Si la **borras**, sus archivos pasan a la carpeta padre (nunca se borran archivos).

## Estructura del código

```
run.py                     arranca el programa
build.py                   crea el ejecutable
schem_organizer/
├── paths.py               rutas portables (carpeta data)
├── app.py                 aplicación Qt: arranque y cambio de carpeta/idioma
├── core/                  LÓGICA (no depende de la interfaz)
│   ├── organizer.py       ★ el "cerebro": une todo lo demás. Empieza a leer aquí
│   ├── classifier.py      puntuación de carpetas y confianza (pesos al principio del archivo)
│   ├── learning.py        aprender / olvidar
│   ├── text.py            palabras, tildes, plurales, sinónimos
│   ├── categories.py      leer y escribir categories.yaml (conserva comentarios)
│   ├── scanner.py         detectar cambios de carpetas y archivos
│   ├── file_ops.py        copiar, mover, conflictos, huellas
│   ├── knowledge.py       base de datos SQLite
│   ├── settings.py        settings.json
│   ├── profiles.py        un perfil por carpeta schematics
│   └── i18n.py            traducciones
├── ui/                    INTERFAZ (PySide6 / Qt)
│   ├── main_window.py     ventana principal, ajustes, historial
│   ├── import_flow.py     describir → clasificar → elegir → resumen
│   ├── changes_dialogs.py cambios detectados al iniciar
│   ├── startup.py         primer uso y sincronización
│   ├── theme.py           ★ aspecto visual: colores, fuentes, iconos y hoja de estilos
│   └── widgets.py         piezas reutilizables (botones, diálogos, selector de carpeta…)
└── resources/
    ├── default_categories.yaml   árbol inicial
    ├── fonts/                    Inter y JetBrains Mono (licencia SIL OFL)
    └── lang/es.json, en.json     textos de la interfaz
tests/                     pruebas automáticas:  python -m pytest
```

Para **cambiar colores** edita el diccionario `C` al principio de `ui/theme.py`: toda la
hoja de estilos se genera a partir de él.

Para **ajustar cómo decide** el programa, cambia las constantes `W_*` al principio de
`core/classifier.py`. Para **añadir un idioma**, copia `resources/lang/en.json` con otro nombre
(por ejemplo `pt.json`) y traduce los textos.

## Licencia

MIT. Ver [LICENSE](LICENSE).

Las fuentes incluidas en `schem_organizer/resources/fonts/` (Inter y JetBrains Mono) se
distribuyen con la licencia SIL Open Font License 1.1; sus textos están en esa misma carpeta.

---

## English summary

Schem Organizer sorts your Litematica schematics (`.schem` / `.litematic`) into subfolders of your
`schematics` folder. Drop files on the window, give each one a short description (plus an optional
folder), and it places them by keyword rules and synonyms (English and Spanish), learning from every
decision. When unsure, it shows its 3 best guesses and lets you add details, pick a folder or create
a new one. It is portable: everything is stored in a `data` folder next to the executable. It works
fully offline, never renames files, copies files from outside `schematics` and moves files already
inside it, keeps `categories.yaml` and the real folders in sync, and lets you undo any operation from
the last 30 days. Run with `pip install -r requirements.txt` and `python run.py`; build a portable
executable with `python build.py`. The look (dark "Graphite" theme) lives in
`schem_organizer/ui/theme.py`; the bundled fonts (Inter, JetBrains Mono) are under the SIL Open Font License.
