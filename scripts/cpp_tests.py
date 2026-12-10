"""Build a C++ conformance executable in a temporary directory."""

import os
from pathlib import Path
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def compile_driver(component: Path, directory: str) -> Path:
    exe = Path(directory) / "vectors"
    flags = shlex.split(os.environ.get("CXX", "c++"))
    flags += ["-std=gnu++11", "-Wall", "-Wextra", "-Werror", "-pedantic",
              "-I", str(ROOT / "protocol/cpp/include"), "-I", str(component / "cpp/include"),
              "-I", str(ROOT / "scripts")]
    prefix = os.environ.get("OPENSSL_PREFIX")
    if prefix:
        flags.extend(["-I", str(Path(prefix) / "include"), "-L", str(Path(prefix) / "lib")])
    subprocess.run([*flags, str(component / "cpp/tests/vectors.cpp"), "-lcrypto", "-o", str(exe)],
                   check=True)
    return exe
