"""python example.py -> makes an example folder with 15 real daily files and 3 broken ones to try."""
import random
from pathlib import Path

from cli import write
from faults import FIX, STOP
from feed import days

data = days()
names = list(data)
Path("example/history").mkdir(parents=True, exist_ok=True)
for n in names[100:115]:
    write(f"example/history/{n}.csv", data[n])
today, rng = data[names[115]], random.Random(1)
write("example/broken.csv", FIX["renamed + km text + repeats"](today, rng))
write("example/unsure.csv", FIX["minutes became hours, no cross-check"](today, rng))
write("example/lookalike.csv", STOP["column replaced by a look-alike"](today, rng))
print("Made the example folder. Next: python cli.py learn example/history")
