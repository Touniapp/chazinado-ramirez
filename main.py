"""Punto de entrada de Faustina Ramirez."""

import ctypes
import sys
import tkinter as tk
from tkinter import messagebox

from ui.app import FaustinaApp


def enable_windows_dpi_awareness():
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def set_tk_scaling(root: tk.Tk):
    try:
        dpi = root.winfo_fpixels("1i")
        root.tk.call("tk", "scaling", dpi / 72.0)
    except tk.TclError:
        pass


def main():
    enable_windows_dpi_awareness()
    root = tk.Tk()
    set_tk_scaling(root)
    try:
        FaustinaApp(root)
    except Exception as exc:
        messagebox.showerror("No se pudo iniciar", f"No fue posible abrir los datos locales:\n{exc}", parent=root)
        root.destroy()
        raise
    root.mainloop()


if __name__ == "__main__":
    main()
