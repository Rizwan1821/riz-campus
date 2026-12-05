import json
import os
import sys
import time
from pathlib import Path

# Only this trusted application directory is eligible for imports in isolated mode.
sys.path.insert(0, "/lab")
from scenario import make

file = Path("/work/packet.json")
if sys.argv[1:] == ["read"]:
    sys.stdout.buffer.write(file.read_bytes())
elif len(sys.argv) == 2:
    os.umask(0o077)
    packet = make(sys.argv[1])
    stage = file.with_suffix(".tmp")
    stage.write_text(json.dumps(packet))
    stage.replace(file)
    time.sleep(900)
else:
    raise SystemExit(2)
