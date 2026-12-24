"""Load MiniLM only when indexing or embedding a question."""
import os
import sys
from pathlib import Path
from threading import Lock

_model = None
_lock = Lock()
_dll_directory = None


def get_model():
    global _model, _dll_directory
    with _lock:
        if _model is None:
            if os.name == "nt":
                torch_lib = Path(sys.prefix) / "Lib" / "site-packages" / "torch" / "lib"
                _dll_directory = os.add_dll_directory(str(torch_lib))
            from sentence_transformers import SentenceTransformer

            _model = SentenceTransformer("all-MiniLM-L6-v2")
        return _model
