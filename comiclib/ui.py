"""Tkinter: revisión de páginas dudosas + formulario final."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path

from PIL import Image, ImageTk

import config

_ROOT: tk.Tk | None = None

ACCIONES = [
    ("nueva",     "Abre una NUEVA historia"),
    ("continua",  "Es continuación de la historia anterior"),
    ("publicidad","Es publicidad"),
    ("indice",    "Es el ÍNDICE"),
    ("cartas",    "Es CARTAS al lector"),
    ("proximo",   "Es PRÓXIMO NÚMERO"),
    ("portada_alt","Es una portada alternativa"),
    ("descartar", "No forma parte del cómic / otra cosa"),
]


def root() -> tk.Tk | None:
    global _ROOT
    if _ROOT is not None:
        return _ROOT
    try:
        r = tk.Tk()
    except tk.TclError:
        return None
    r.withdraw()
    _ROOT = r
    return r


def _thumbnail(ruta: str, ancho: int, alto: int) -> ImageTk.PhotoImage | None:
    try:
        with Image.open(ruta) as im:
            im.thumbnail((ancho, alto), Image.LANCZOS)
            if im.mode != "RGB":
                im = im.convert("RGB")
            return ImageTk.PhotoImage(im)
    except Exception:
        return None


# --------------------------------------------------------------- página dudosa
def revisar_pagina(page, analisis: dict) -> dict | None:
    r = root()
    if r is None:
        return _revisar_consola(page, analisis)

    win = tk.Toplevel(r)
    win.title(f"Página {page.index} — {page.name}")
    win.geometry("1150x720")

    cont = ttk.Frame(win, padding=10)
    cont.pack(fill="both", expand=True)
    cont.columnconfigure(0, weight=0)
    cont.columnconfigure(1, weight=1)

    img = _thumbnail(page.path, 620, 660)
    if img:
        tk.Label(cont, image=img).grid(row=0, column=0, sticky="n")
        win._img = img

    panel = ttk.Frame(cont)
    panel.grid(row=0, column=1, sticky="nsew", padx=(12, 0))

    info = (f"Modelo propone: {analisis.get('page_kind')}\n"
            f"Título detectado: {analisis.get('titulo') or '(ninguno)'}\n"
            f"Confianza página: {analisis.get('confianza', 0):.2f}   "
            f"Título: {analisis.get('titulo_confianza', 0):.2f}")
    if analisis.get("motivo_duda"):
        info += f"\nMotivo de la duda: {analisis['motivo_duda']}"
    ttk.Label(panel, text=info, justify="left", font="TkDefaultFont").pack(anchor="w")

    ttk.Separator(panel).pack(fill="x", pady=8)

    var = tk.StringVar(value=_accion_por_defecto(analisis))
    ttk.Label(panel, text="¿Qué es esta página?", font="TkDefaultFont Bold").pack(anchor="w")
    for val, txt in ACCIONES:
        ttk.Radiobutton(panel, text=txt, value=val, variable=var).pack(anchor="w")

    ttk.Separator(panel).pack(fill="x", pady=8)
    ttk.Label(panel, text="Título (se usará si abre historia / cartas / índice):").pack(anchor="w")
    titulo_var = tk.StringVar(value=analisis.get("titulo") or "")
    ttk.Entry(panel, textvariable=titulo_var, width=60).pack(anchor="w", fill="x")

    nota_var = tk.StringVar(value="")
    ttk.Label(panel, text="Nota (opcional):").pack(anchor="w", pady=(6, 0))
    ttk.Entry(panel, textvariable=nota_var, width=60).pack(anchor="w", fill="x")

    resultado: dict = {}

    def confirmar():
        resultado.update({"accion": var.get(), "titulo": titulo_var.get().strip(),
                          "nota": nota_var.get().strip()})
        win.destroy()

    barra = ttk.Frame(panel)
    barra.pack(anchor="w", pady=14)
    ttk.Button(barra, text="Confirmar", command=confirmar).pack(side="left")
    ttk.Button(barra, text="Saltar (dejar como está)", command=win.destroy).pack(side="left", padx=8)

    win.grab_set()
    win.wait_window()
    return resultado or None


def _accion_por_defecto(a: dict) -> str:
    k = a.get("page_kind")
    return {"indice": "indice", "cartas": "cartas"}.get(k, "nueva")


def _revisar_consola(page, analisis) -> dict | None:
    print(f"\n--- PÁGINA {page.index} DUDOSA ({page.name}) ---")
    print(f"  Propuesta: {analisis.get('page_kind')}  título: {analisis.get('titulo')}")
    if analisis.get("motivo_duda"):
        print(f"  Motivo: {analisis['motivo_duda']}")
    for i, (_, txt) in enumerate(ACCIONES, 1):
        print(f"   {i}. {txt}")
    raw = input("  Elige (Enter = dejar como está): ").strip()
    if not raw:
        return None
    try:
        idx = int(raw) - 1
    except ValueError:
        return None
    titulo = input("  Título: ").strip()
    return {"accion": ACCIONES[idx][0], "titulo": titulo, "nota": ""}


# --------------------------------------------------------------- formulario final
class _ScrolledFrame(ttk.Frame):
    def __init__(self, parent, **kw):
        super().__init__(parent, **kw)
        self.canvas = tk.Canvas(self, highlightthickness=0)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.inner.bind("<Configure>",
                        lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(self._win, width=e.width))
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self._bind_wheel()

    def _bind_wheel(self):
        self.canvas.bind_all("<Button-4>", lambda e: self.canvas.yview_scroll(-3, "units"))
        self.canvas.bind_all("<Button-5>", lambda e: self.canvas.yview_scroll(3, "units"))
        self.canvas.bind_all("<MouseWheel>",
                             lambda e: self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))


def revision_final(historias: list[dict], pages: dict, comic: str) -> list[dict] | None:
    """Devuelve la lista de historias editadas, o None si el usuario cancela."""
    r = root()
    if r is None:
        return _revision_consola(historias)

    win = tk.Toplevel(r)
    win.title(f"Revisión final — {comic}")
    win.geometry("1200x820")

    cab = ttk.Frame(win, padding=(10, 8))
    cab.pack(fill="x")
    ttk.Label(cab, text=f"{comic} — {len(historias)} historias identificadas",
              font="TkDefaultFont Bold").pack(side="left")
    ttk.Button(cab, text="Añadir historia",
               command=lambda: _anadir(historias)).pack(side="right", padx=4)

    sf = _ScrolledFrame(win)
    sf.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    widgets = []
    for h in historias:
        widgets.append(_tarjeta(sf.inner, h, pages, win))

    barra = ttk.Frame(win, padding=10)
    barra.pack(fill="x")

    def enviar():
        nuevos = []
        for w in widgets:
            try:
                nuevos.append(w.obtener())
            except ValueError as exc:
                messagebox.showerror("Datos incorrectos", str(exc), parent=win)
                return
        resultado = {"historias": nuevos}
        win.destroy()
        _RESULTADO.update(resultado)

    _RESULTADO.clear()
    ttk.Button(barra, text="Enviar", command=enviar).pack(side="left")
    ttk.Button(barra, text="Cancelar", command=win.destroy).pack(side="left", padx=8)

    win.grab_set()
    win.wait_window()
    if not _RESULTADO:
        return None
    # recoger altas manuales
    for extra in _EXTRAS:
        pass
    return _RESULTADO["historias"]


_RESULTADO: dict = {}
_EXTRAS: list = []


def _anadir(historias: list[dict]):
    from tkinter import simpledialog
    r = root()
    t = simpledialog.askstring("Nueva historia", "Título:", parent=r)
    if not t:
        return
    i = simpledialog.askstring("Nueva historia", "Página de inicio:", parent=r)
    j = simpledialog.askstring("Nueva historia", "Página de fin:", parent=r)
    try:
        i, j = int(i), int(j)
    except (TypeError, ValueError):
        messagebox.showerror("Error", "Las páginas deben ser números")
        return
    h = {"titulo": t, "tipo": "historia", "pagina_inicio": i, "pagina_fin": j,
         "rangos": [[i, j]], "creditos": {k: None for k in config.CAMPOS_CREDITOS},
         **{f"sinopsis_{c}": "" for c, _ in config.IDIOMAS}, "_manual": True}
    _EXTRAS.append(h)


def _tarjeta(parent, h: dict, pages: dict, win) -> "_Tarjeta":
    return _Tarjeta(parent, h, pages, win)


class _Tarjeta(ttk.LabelFrame):
    def __init__(self, parent, h: dict, pages: dict, win):
        super().__init__(parent, text=h.get("titulo") or "(sin título)", padding=8)
        self.pack(fill="x", pady=6)
        self.h = h
        self.pages = pages
        self.win = win

        fila1 = ttk.Frame(self)
        fila1.pack(fill="x")
        self.titulo_var = tk.StringVar(value=h.get("titulo", ""))
        ttk.Label(fila1, text="Título:").pack(side="left")
        ttk.Entry(fila1, textvariable=self.titulo_var, width=60).pack(side="left", padx=(6, 14))

        self.ini_var = tk.StringVar(value=str(h.get("pagina_inicio", "")))
        self.fin_var = tk.StringVar(value=str(h.get("pagina_fin", "")))
        ttk.Label(fila1, text="Pág. inicio:").pack(side="left")
        ttk.Entry(fila1, textvariable=self.ini_var, width=6).pack(side="left", padx=(4, 12))
        ttk.Label(fila1, text="Pág. fin:").pack(side="left")
        ttk.Entry(fila1, textvariable=self.fin_var, width=6).pack(side="left", padx=(4, 14))

        rangos = ", ".join(f"{a}-{b}" if a != b else f"{a}" for a, b in h.get("rangos", []))
        ttk.Label(fila1, text=f"Rangos: {rangos}").pack(side="left")

        cr = h.get("creditos") or {}
        fila2 = ttk.Frame(self)
        fila2.pack(fill="x", pady=(6, 0))
        self.credit_vars = {}
        for k in config.CAMPOS_CREDITOS:
            ttk.Label(fila2, text=f"{k}:").pack(side="left")
            v = tk.StringVar(value=cr.get(k) or "")
            ttk.Entry(fila2, textvariable=v, width=18).pack(side="left", padx=(3, 10))
            self.credit_vars[k] = v

        # sinopsis 2x2
        grid = ttk.Frame(self)
        grid.pack(fill="both", expand=True, pady=(6, 0))
        self.syn_vars = {}
        for n, (cod, nombre) in enumerate(config.IDIOMAS):
            c, f = divmod(n, 2)
            box = ttk.LabelFrame(grid, text=nombre)
            box.grid(row=c, column=f, sticky="nsew", padx=4, pady=4, **{
                ("rowconfigure" if False else ""): ()})
            txt = tk.Text(box, height=7, wrap="word", width=52)
            txt.insert("1.0", h.get(f"sinopsis_{cod}", ""))
            txt.pack(fill="both", expand=True)
            self.syn_vars[cod] = txt

        for i in range(2):
            grid.rowconfigure(i, weight=1)
        for i in range(2):
            grid.columnconfigure(i, weight=1)

    def obtener(self) -> dict:
        try:
            ini = int(self.ini_var.get())
            fin = int(self.fin_var.get())
        except ValueError as exc:
            raise ValueError(f"Las páginas deben ser números ({exc})")
        if ini > fin:
            raise ValueError("La página de inicio no puede ser mayor que la de fin")
        tit = self.titulo_var.get().strip()
        if not tit:
            raise ValueError("El título no puede estar vacío")
        out = dict(self.h)
        out["titulo"] = tit
        out["pagina_inicio"] = ini
        out["pagina_fin"] = fin
        out["creditos"] = {k: (v.get().strip() or None) for k, v in self.credit_vars.items()}
        for cod, txt in self.syn_vars.items():
            out[f"sinopsis_{cod}"] = txt.get("1.0", "end").strip()
        return out


def _revision_consola(historias: list[dict]) -> list[dict]:
    print("\n=== REVISIÓN FINAL ===")
    for h in historias:
        print(f"\n[{h['titulo']}] págs {h['pagina_inicio']}-{h['pagina_fin']}")
        raw = input("  Título (Enter = mantener): ").strip()
        if raw:
            h["titulo"] = raw
        for cod, nombre in config.IDIOMAS:
            raw = input(f"  Sinopsis {nombre} (Enter = mantener): ").strip()
            if raw:
                h[f"sinopsis_{cod}"] = raw
    return historias
