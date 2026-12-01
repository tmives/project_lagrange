"""Unit factors for scripts and reports only.

The engine computes in SI throughout (m, A, T). Nothing in the field code
may import this module; conversion belongs to presentation layers (the web
UI has its own single conversion module).
"""

MM = 1e-3  # metres per millimetre
INCH = 0.0254  # metres per inch (exact)
MILLITESLA = 1e-3  # tesla per millitesla
GAUSS = 1e-4  # tesla per gauss (exact)
