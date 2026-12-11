"""Where MLflow writes. One definition, read by every suite that logs runs.

This constant lived in `evals/rag/tracking.py` because day 11 was the first day
to use MLflow; days 16 and 17 imported it sideways from there. Day 18 needs it
from `football_ai.ml`, which is **production** code, and `football_ai.evals`
**measures** production code -- importing it the other way would make the eval
package a runtime dependency of model training, so any deploy image or CI job
that excluded `evals/` would break training for an unrelated-looking reason.

Promoting a shared thing to the package root the moment a second subsystem
needs it is the move this project has already made three times, for
`naming.py`, `numbers.py` and `pricing.py`. As in those cases no
backwards-compatibility alias is left behind: a second import path is a
diverging copy.

**Not `./mlruns`.** MLflow 3.18 raises on the filesystem backend ("in
maintenance mode and will not receive further updates") unless
`MLFLOW_ALLOW_FILE_STORE` is set. Opting into a deprecated backend to keep a
directory layout would be choosing the thing the library is actively moving
away from; sqlite is what it points at, it is still a single local file, and it
needs no server. The file is git-ignored -- the same posture as raw parquet
since day 1.

Browse it with: `mlflow ui --backend-store-uri sqlite:///mlflow.db`
"""

from __future__ import annotations

from football_ai.data.db import REPO_ROOT

TRACKING_DB = REPO_ROOT / "mlflow.db"
TRACKING_URI = f"sqlite:///{TRACKING_DB.as_posix()}"
