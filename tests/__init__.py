"""Backend tests. Every test run gets a throwaway data folder, so no test can
write saved runs or document copies into the real data/ folder."""

import atexit
import os
import shutil
import tempfile

_DATA_DIR = tempfile.mkdtemp(prefix="parsebench-test-data-")
os.environ["PARSEBENCH_DATA_DIR"] = _DATA_DIR
atexit.register(shutil.rmtree, _DATA_DIR, ignore_errors=True)
