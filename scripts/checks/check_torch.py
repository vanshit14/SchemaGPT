"""Check the active interpreter's PyTorch installation."""
import os
import sys
from pathlib import Path


if __name__ == "__main__":
    if os.name == "nt":
        torch_lib = Path(sys.prefix) / "Lib" / "site-packages" / "torch" / "lib"
        dll_directory = os.add_dll_directory(str(torch_lib))
    import torch

    print("PyTorch version:", torch.__version__)
