import os
import sys
from pathlib import Path


base_path = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
tcl_library = base_path / "tcl" / "tcl8.6"
tk_library = base_path / "tcl" / "tk8.6"

if tcl_library.exists():
    os.environ.setdefault("TCL_LIBRARY", str(tcl_library))

if tk_library.exists():
    os.environ.setdefault("TK_LIBRARY", str(tk_library))
