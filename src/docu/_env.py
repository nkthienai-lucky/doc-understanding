"""Thread settings that must be applied before ``numpy`` is imported.

OpenBLAS keeps its worker threads spinning after a large matrix product. In the
service they steal cores from the OpenMP threads PyTorch uses to embed the query:
at 100k chunks the embedding went from 51 ms to 145 ms and the whole query from
98 ms to 174 ms (docs/benchmarks, round 18). One BLAS thread costs ~15 ms more in
the vector search and is a clear net win. ``setdefault`` keeps an explicit
operator setting.
"""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
