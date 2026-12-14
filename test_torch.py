
import os
from pathlib import Path

venv_path = Path(__file__).resolve().parent / "venv"

torch_lib = venv_path / "Lib" / "site-packages" / "torch" / "lib"

print("DLL directory:", torch_lib)

if torch_lib.exists():
    os.add_dll_directory(str(torch_lib))
    print("DLL directory added successfully")

import torch

print("PyTorch version:", torch.__version__)
print("PyTorch imported successfully!")
