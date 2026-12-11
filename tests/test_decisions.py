"""Validate decision catalog using Python standard library."""
import json
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "decisions"
def read(p):
    return json.loads(p.read_text(encoding="utf-8"))
class DecisionTests(unittest.TestCase):
    def test_catalog(self):
        schema = read(DATA / "schema.json")
        index = read(DATA / "index.json")["decisions"]
        self.assertEqual(len(index), len({x["id"] for x in index}))
        self.assertEqual(len(index), len({x["slug"] for x in index}))
        for item in index:
            with self.subTest(id=item["id"]):
                folder = DATA / item["slug"]
                d = read(DATA / item["path"])
                self.assertEqual(set(schema["required"]), set(d))
                self.assertEqual(item["id"], d["id"])
                self.assertEqual(item["slug"], d["slug"])
                self.assertEqual(d["sources"], read(folder / "sources.json"))
                self.assertTrue((folder / "analysis.md").is_file())
                self.assertTrue((ROOT / "docs" / "decisions" / (item["slug"] + ".html")).is_file())
                sources = {s["id"] for s in d["sources"]}
                self.assertEqual(len(sources), len(d["sources"]))
                alts = {a["id"] for a in d["alternatives"]}
                self.assertGreaterEqual(len(alts), 2)
                self.assertTrue(set(d["actual_decision"]["selected"]) <= alts)
                self.assertTrue({x["alternative_id"] for x in d["counterfactuals"]} <= alts)
                facts = d["information_available"] + d["actual_decision"]["documented_reasoning"] + d["outcomes"]["short_term"] + d["outcomes"]["long_term"]
                for f in facts + d["alternatives"]:
                    self.assertTrue(set(f["source_ids"]) <= sources)
                for f in facts:
                    self.assertTrue(f["source_ids"])
                for a in d["alternatives"]:
                    if a["evidence_type"] == "documented":
                        self.assertTrue(a["source_ids"])
        self.assertEqual({p.name for p in DATA.iterdir() if p.is_dir()}, {x["slug"] for x in index})
if __name__ == "__main__":
    unittest.main()
