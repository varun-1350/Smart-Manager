import os

# The classifier handles tiny inputs: one math thread is plenty and saves memory and CPU.
for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_name, "1")

from backend.desktop import main  # noqa: E402
from backend.launcher import run  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run(main))