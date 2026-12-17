"""Round-trip the membership representation used by the app and shared service."""
import json
import unittest
from kuroladder import core


class Membership(unittest.TestCase):
    def test_wire_roundtrip_and_lookup(self):
        # f9ac59a. Empty membership differs from no published list.
        self.addCleanup(core.set_lines, core.lines())
        for n in range(51):
            members = [i if i % 2 else -i for i in range(1, n + 1)]
            for values in [members, tuple(map(str, members)), None]:
                core.set_lines(dict(lines=core.DEFAULT_LINES, gm_ids=values, gm_n=n))
                if values is not None:
                    core.lines()["gm_ids"].append(999)
                restored = json.loads(json.dumps(core.lines(), allow_nan=False))
                self.assertEqual(restored["gm_ids"], None if values is None else members)
                core.set_lines(restored)
                for i in range(-51, 52):
                    rank = 1 + abs(i)
                    self.assertEqual(core.is_gm(rank, i), rank <= n if values is None else i in members)


if __name__ == "__main__":
    unittest.main()
