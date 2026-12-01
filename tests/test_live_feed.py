import time

import scenarios as scn
import sim
from live_feed import LiveFeed


def test_local_feed_matches_direct_run():
    f = LiveFeed(maxlen=5000)
    f.start(42, scn.preset("single-link"), ["mrhof", "predictive"], 60.0, factor=0.002,
            host="127.0.0.1", port=1, prefer_broker=False)
    t0 = time.time()
    while not f.finished and time.time() - t0 < 60:
        time.sleep(0.1)
    assert f.finished and not f.errors
    assert f.source.startswith("local")
    _, counts = f.snapshot()
    for m in ("mrhof", "predictive"):
        r = sim.run(seed=42, scenario=scn.preset("single-link"), method=m)
        assert counts[m]["alarm"] == r.stats["alarms_on_time"] + r.stats["alarms_late"]
        assert counts[m]["routine"] == r.stats["routine_delivered"]
