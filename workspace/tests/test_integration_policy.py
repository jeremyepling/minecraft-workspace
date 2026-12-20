import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ecosystem


class IntegrationPolicyTests(unittest.TestCase):
    def test_official_targets_and_compiler_fallback(self):
        policy = ecosystem.integration_policy()
        self.assertEqual(set(policy["providerTargets"]), set(policy["officialProviders"]))
        for game in ecosystem.supported_games():
            for loader in ("fabric", "neoforge"):
                target = game + "-" + loader
                expected = ecosystem.supported_providers(policy, target)
                self.assertEqual("farmersdelight" in expected, target == "1.21.1-neoforge")
                self.assertEqual("trinkets" in expected, target == "1.21.1-fabric")
                self.assertEqual("sophisticatedbackpacks" in expected,
                                 loader == "neoforge" and game != "26.4.1")
        suite = policy["integrations"]["workshop-storage"]
        self.assertEqual(ecosystem.expected_providers(policy, suite, "26.4.1-neoforge"), {"ae2"})
        self.assertFalse(ecosystem.expected_providers(policy, suite, "26.3-fabric"))

    def test_managed_packs_require_official_compatible_projects(self):
        manifests = ecosystem.WORKSPACE / "skills/minecraft-playtest-profile"
        for path in manifests.glob("addons*.json"):
            ecosystem.validate_profile(json.loads(path.read_bytes()))
        for name in ("farmers-delight-neoforged", "trinkets-updated", "lambdynamiclights",
                     "sophisticated-backpacks", "sodium"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                ecosystem.validate_profile(dict(minecraft="26.4.1", loader="fabric",
                                                modrinth=[dict(project=name, url="https://example.org/port.jar")]))

    def test_optional_features_cannot_become_dependencies_or_leak_resources(self):
        with tempfile.TemporaryDirectory() as tmp:
            jar = Path(tmp) / "standalone.jar"
            for dep in ("waystones", "lambdynlights", "hammer", None):
                with ZipFile(jar, "w") as z:
                    z.writestr("fabric.mod.json", json.dumps(dict(depends={dep: "*"} if dep else {})))
                if dep:
                    with self.assertRaises(ValueError):
                        ecosystem.validate_standalone_jar(jar, "frenchies", "26.3-fabric")
                else:
                    ecosystem.validate_standalone_jar(jar, "frenchies", "26.3-fabric")
            with ZipFile(jar, "a") as z:
                z.writestr("data/frenchies/recipe/chicken_training_treat.json", "{}")
            with self.assertRaisesRegex(ValueError, "chicken_training_treat"):
                ecosystem.validate_standalone_jar(jar, "frenchies", "26.3-fabric")

    def test_supported_recipes_still_need_mod_loaded_condition(self):
        with tempfile.TemporaryDirectory() as tmp:
            jar = Path(tmp) / "frenchies.jar"
            with ZipFile(jar, "w") as z:
                z.writestr("META-INF/neoforge.mods.toml", '[[mods]]\nmodId="frenchies"')
                z.writestr("data/frenchies/recipe/exercise_wheel.json", "{}")
            with self.assertRaisesRegex(ValueError, "unconditional"):
                ecosystem.validate_standalone_jar(jar, "frenchies", "1.21.1-neoforge")
