from setuptools import setup, Extension
from Cython.Build import cythonize

extensions = [
    Extension(
        "prometheus_pkg.blender_mcp_bridge",
        ["prometheus_pkg/blender_mcp_bridge.py"],
    ),
]

setup(
    name="bmas-prometheus-core",
    version="1.3.0",
    ext_modules=cythonize(
        extensions,
        compiler_directives={"language_level": "3"},
    ),
)
