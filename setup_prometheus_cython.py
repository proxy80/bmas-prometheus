import os
from setuptools import setup, Extension
from Cython.Build import cythonize

candidates = [
    ("prometheus_pkg.blender_mcp_bridge", "prometheus_pkg/blender_mcp_bridge.py"),
    ("bmas_media_preview", "bmas_media_preview.py"),
]

extensions = [
    Extension(name, [src], extra_compile_args=["-g0"])
    for name, src in candidates
    if os.path.exists(src)
]

setup(
    name="bmas-prometheus-core",
    version="1.3.0",
    ext_modules=cythonize(
        extensions,
        compiler_directives={"language_level": "3"},
    ),
)
