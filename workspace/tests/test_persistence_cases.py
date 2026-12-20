import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/playtest"))
import persistence_cases


class PersistenceCaseTests(unittest.TestCase):
    TOKEN = "ffffffffffffffff0000000080000000"

    def test_hammer_checks_exact_state_seeded_in_the_empty_fixture_slot(self):
        fixture = persistence_cases.case("hammer", self.TOKEN)
        setup, = fixture["setup"]
        stack = setup.removeprefix("item replace block -8 64 17 container.24 with ").removesuffix(" 1")
        self.assertTrue(stack.startswith("hammer:resonant_hammer["))
        self.assertIn(self.TOKEN, stack)
        self.assertIn('hammer:multi_block_mining={shape:"flat_5x5",radius:2,', stack)
        self.assertIn("hammer:hammer_charge=17", stack)
        self.assertEqual(
            f"if items block -8 64 17 container.24 {stack[:-1]},minecraft:count~1]",
            fixture["checks"]["mining-mode-and-charge"],
        )
        self.assertEqual("unless items block -8 64 17 container.24 *", fixture["pre"]["unseeded"])

    def test_workshop_round_trips_the_real_preset_with_a_signed_seed(self):
        fixture = persistence_cases.case("builders-workshop", self.TOKEN)
        setup, = fixture["setup"]
        _, key, encoded = setup.partition("\"builders_workshop:brush_paint\":'")
        preset, _, _ = encoded.partition("'")
        settings = json.loads(preset)
        self.assertEqual("paint", settings["mode"])
        self.assertEqual(["minecraft:blue_wool"], settings["mix"])
        self.assertEqual(65, settings["intensity"])
        self.assertEqual(-1, settings["seed"])
        self.assertIn(f"{key}{preset}'", fixture["checks"]["paint-preset"])
        self.assertIn(self.TOKEN, fixture["checks"]["paint-preset"])

    def test_flora_fauna_checks_the_exact_anchor_and_one_persistent_link(self):
        fixture = persistence_cases.case("florafauna", self.TOKEN)
        anchor = "anchor_id:[I;-1,-1,0,-2147483648]"
        link = "{pos:[I;8,64,17],priority:100,linked:1b}"
        self.assertEqual(
            [
                "setblock 10 64 22 florafauna:storage_anchor",
                f"data merge block 10 64 22 {{{anchor},LinkedContainers:[{link}]}}",
            ],
            fixture["setup"],
        )
        self.assertIn(anchor, fixture["checks"]["anchor-identity"])
        self.assertEqual(f"if data block 10 64 22 LinkedContainers[{link}]", fixture["checks"]["manual-link"])
        self.assertEqual("unless data block 10 64 22 LinkedContainers[1]", fixture["checks"]["single-link"])

    def test_rejects_unknown_cases_and_non_hex_tokens(self):
        with self.assertRaisesRegex(ValueError, "Unknown persistence case"):
            persistence_cases.case("frenchies", self.TOKEN)
        with self.assertRaisesRegex(ValueError, "lowercase UUID hex"):
            persistence_cases.case("hammer", self.TOKEN.upper())
