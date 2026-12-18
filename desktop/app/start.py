"""Fixed entry point for the portable desktop build."""

import ctypes
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if sys.platform == "win32":
    lib = HERE.parent / "runtime" / "tcl"
    if lib.exists():
        os.environ["TCL_LIBRARY"] = str(lib / "tcl8.6")
        os.environ["TK_LIBRARY"] = str(lib / "tk8.6")
    ctypes.windll.user32.SetProcessDPIAware()


def main():
    try:
        from desktop import App
        import tkinter

        win = tkinter.Tk()
        win.rook = App(win)
        win.mainloop()
    except Exception as err:
        if sys.platform != "win32" or sys.stderr is not None:
            raise
        ctypes.windll.user32.MessageBoxW(
            None,
            "Could not open Rook ("
            + type(err).__name__
            + "). Extract the entire ZIP to a short folder and read START HERE.txt.",
            "Rook · TraceWorks",
            16,
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
