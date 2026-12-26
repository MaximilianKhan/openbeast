#!/bin/bash
# T1.10 ours-spectra, CPU-polite: nice 19, 2 workers x 4 BLAS threads
# re-exec once at nice 19 (and idle I/O class where ionice exists, i.e.
# Linux): the header promised this, the script never did it
if [ -z "${E33_NICED:-}" ]; then
  if command -v ionice >/dev/null 2>&1; then
    E33_NICED=1 exec ionice -c3 nice -n 19 bash "$0" "$@"
  fi
  E33_NICED=1 exec nice -n 19 bash "$0" "$@"
fi
export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4
cd "$(dirname "$0")" || exit 1
python3 collect_points.py compute q38-27b-Q2K-ours --workers 2 --threads 4
