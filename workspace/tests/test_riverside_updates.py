import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.playtest import riverside_delivery as d, riverside_updates as u


class UpdateTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "Riverside"
        self.state = self.home / "gameplay-updates"
        self.state.mkdir(parents=True)
        self.profile = self.root / "My instance"
        self.mods = self.profile / "mods"
        self.mods.mkdir(parents=True)
        self.receipts = self.profile / ".playtest-builds"
        self.receipts.mkdir()
        self.files = self.root / "extracted"
        self.files.mkdir()
        env = patch.dict(os.environ, LOCALAPPDATA=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        with patch.object(Path, "is_dir", return_value=True):
            self.cache = d.sync.repair_directory(self.profile)
        self.cache.mkdir(parents=True)
        self.before = dict(name=d.NAME, game=d.GAME, loader="neoforge-21.1.268", mods=[])
        self.after = dict(self.before, mods=[])
        self.versions = {}
        for mod in d.IDS:
            latest = "0.0.11" if mod in ("hammer", "block_and_brush") else "0.0.9"
            self.versions[mod] = dict(revision="a" * 40, version=latest)
            self.before["mods"].append(self.jar(self.mods, mod, "0.0.9"))
            self.after["mods"].append(self.jar(self.files, mod, latest))
        self.changes = d.upgrades(self.before, self.after)
        self.request = dict(version="0.7.12", loader=self.after["loader"], changes=self.changes)
        self.archive = self.home / "Riverside-0.7.12.mrpack"
        with ZipFile(self.archive, "w") as archive:
            archive.writestr("modrinth.index.json", json.dumps(dict(
                versionId="0.7.12", name=d.NAME, dependencies=dict(minecraft=d.GAME, neoforge="21.1.268"))))
            for source in self.files.iterdir():
                archive.write(source, "overrides/mods/" + source.name)
        self.request["archiveSha256"] = d.checksum(self.archive)

    def jar(self, directory, mod, version):
        path = directory / f"{mod}-1.21.1-neoforge-{version}.jar"
        with ZipFile(path, "w") as jar:
            jar.writestr(ZipInfo("META-INF/neoforge.mods.toml"), f'[[mods]]\nmodId="{mod}"\nversion="{version}"\n'
                         f'[[dependencies.{mod}]]\nmodId="minecraft"\nversionRange="[1.21.1]"')
        return dict(local=True, name=path.name, sha256=d.checksum(path))

    def test_release_selection_is_numeric_and_version_only(self):
        with patch.object(u, "manifest", return_value=json.dumps(self.before).encode()):
            request = u.plan("a"*40, self.versions)
            self.assertEqual(set(request["updates"]), {"hammer", "block_and_brush"})
            self.assertIn("brine", d.IDS)
        with patch.object(u, "manifest", return_value=json.dumps(self.after).encode()):
            self.assertFalse(u.plan("b"*40, self.versions)["updates"])

    def test_only_approved_brine_bytes_reach_cache_and_profile(self):
        new = self.jar(self.files, "brine", "0.0.10")
        old = d.pins(self.before)["brine"]
        changes = {"brine": dict(old=old, new=dict(new, version="0.0.10"))}
        source = self.files / new["name"]
        previous = source.read_bytes()
        with ZipFile(source, "a") as jar:
            jar.writestr("extra", "changed")
        with self.assertRaisesRegex(ValueError, "pin changed"):
            d.apply(self.profile, self.cache, changes, self.files, lambda: True)
        self.assertTrue((self.mods / old["name"]).exists())
        source.write_bytes(previous)
        self.assertEqual(d.apply(self.profile, self.cache, changes, self.files, lambda: True), "installed")
        self.assertEqual((self.cache / "brine.jar").read_bytes(), previous)
        self.assertEqual((self.mods / new["name"]).read_bytes(), previous)

    def test_reject_downgrades_and_wider_change(self):
        with self.assertRaisesRegex(ValueError, "Not an upgrade"):
            d.upgrades(self.after, self.before)
        self.after["mods"].append(dict(name="third-party.jar"))
        with self.assertRaisesRegex(ValueError, "broader"):
            d.upgrades(self.before, self.after)

    def test_changed_archive_or_mislabeled_bytes_stop(self):
        with tempfile.TemporaryDirectory() as folder:
            d.extract(self.archive, self.request, Path(folder))
            self.changes["hammer"]["new"]["sha256"] = "1" * 64
            with self.assertRaisesRegex(ValueError, "Wrong archive build"):
                d.extract(self.archive, self.request, Path(folder))
            self.archive.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "pack changed"):
                d.extract(self.archive, self.request, Path(folder))

    def test_unknown_duplicate_or_disabled_never_replaced(self):
        old = self.mods / self.changes["hammer"]["old"]["name"]
        other = self.mods / "old.jar.disabled"
        shutil.copyfile(old, other)
        with self.assertRaisesRegex(ValueError, "disabled"):
            d.preflight(self.profile, self.changes, self.cache)
        other.rename(self.mods / "copy.jar")
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            d.preflight(self.profile, self.changes, self.cache)
        (self.mods / "copy.jar").unlink()
        with ZipFile(old, "a") as jar:
            jar.writestr("extra", "unknown")
        with self.assertRaisesRegex(ValueError, "Unknown"):
            d.preflight(self.profile, self.changes, self.cache)

    def test_busy_unchanged_then_one_per_id_and_repair_copy(self):
        prior = sorted(self.mods.iterdir())
        self.assertEqual(d.apply(self.profile, self.cache, self.changes, self.files, lambda: False), "waiting")
        self.assertEqual(sorted(self.mods.iterdir()), prior)
        for _ in range(2):
            self.assertEqual(d.apply(self.profile, self.cache, self.changes, self.files, lambda: True), "installed")
        self.assertEqual(sorted(p.name for p in self.mods.iterdir()), sorted(v["name"] for v in self.after["mods"]))
        for mod, info in self.changes.items():
            self.assertEqual(d.checksum(self.cache / (mod + ".jar")), info["new"]["sha256"])
            self.assertEqual((self.receipts / (mod + ".sha512")).read_text().strip(),
                             d.sync.digest(self.mods / info["new"]["name"]))

    def test_rollback_includes_old_repair_history(self):
        source = self.mods / self.changes["hammer"]["old"]["name"]
        d.sync.write_receipt(self.receipts, "hammer", d.sync.digest(source), installed=source)
        original = d.sync.write_receipt
        def fail(receipts, mod, digest, **kwargs):
            original(receipts, mod, digest, **kwargs)
            if mod == "block_and_brush":
                raise OSError("simulated write failure")
        with patch.object(d.sync, "write_receipt", side_effect=fail), self.assertRaisesRegex(OSError, "simulated"):
            d.apply(self.profile, self.cache, self.changes, self.files, lambda: True)
        self.assertEqual(len(list(self.mods.iterdir())), len(d.IDS))
        for entry in self.before["mods"]:
            self.assertEqual(d.checksum(self.mods / entry["name"]), entry["sha256"])
        self.assertEqual(d.sync.digest(source), (self.receipts / "hammer.sha512").read_text())
        self.assertEqual(d.sync.digest(source), d.sync.digest(self.cache / "hammer.jar"))
        self.assertFalse((self.cache / "block_and_brush.jar").exists())
        self.assertFalse((self.receipts / "block_and_brush.sha512").exists())

    def test_pass_requires_exact_revision_manifest_and_build(self):
        db = self.root / "history.db"
        con = sqlite3.connect(db)
        source = self.files / self.changes["hammer"]["new"]["name"]
        spec = dict(scope="Full", dirty=None, revision="a"*40)
        with con:
            con.execute("create table queue (id,state,detail)")
            con.execute("insert into queue values ('pack','PASS',?)", (json.dumps(dict(
                spec=dict(spec, mod="riverside", kind="project", pack=dict(manifestSha256="ok")))),))
            con.execute("insert into queue values ('build','PASS',?)", (json.dumps(dict(
                spec=dict(spec, mod="hammer", modId="hammer", kind="parity"),
                artifacts={"1.21.1-neoforge": dict(name=source.name, sha512=d.sync.digest(source))})),))
            con.execute("insert into queue values ('child','PASS',?)", (json.dumps(dict(
                spec=dict(kind="prepare", revision="a"*40))),))
        con.close()
        self.assertEqual(d.checked_job(db, "a"*40, "ok"), "pack")
        self.assertEqual(d.checked_jar(db, "hammer", "a"*40, source), "build")
        source.write_bytes(b"unverified")
        with self.assertRaises(ValueError):
            d.checked_jar(db, "hammer", "a"*40, source)
        for rev, sha in [("b"*40, "ok"), ("a"*40, "wrong")]:
            with self.assertRaises(ValueError):
                d.checked_job(db, rev, sha)

    def test_defer_pause_retry_and_recover_after_push(self):
        with patch.object(u, "heads", return_value=("a"*40, self.versions)) as heads, \
                patch.object(u, "local_main"), patch.object(u, "agent") as agent, \
                patch.object(u, "manifest", return_value=json.dumps(self.before).encode()) as manifest:
            pause = self.home / "Pause.txt"
            pause.touch()
            self.assertEqual(u.watch(self.home, self.state)["state"], "paused")
            heads.assert_not_called()
            pause.unlink()
            self.assertEqual(u.watch(self.home, self.state)["state"], "blocked")
            self.assertEqual([set(c.args[1]["updates"]) for c in agent.call_args_list],
                             [{"hammer"}, {"block_and_brush"}])
            self.assertEqual(u.watch(self.home, self.state)["state"], "retry scheduled")
            self.assertEqual(agent.call_count, 2)
            # Simulate a previous process dying between push and queue.
            u.write(self.state / "attempt.json", {"request": u.plan("a"*40, self.versions)})
            manifest.side_effect = lambda base: json.dumps(self.before if base == "a"*40 else self.after).encode()
            heads.return_value = ("b"*40, self.versions)
            with patch.object(u.time, "time", return_value=10**11):
                self.assertEqual(u.watch(self.home, self.state)["state"], "blocked")
            request = agent.call_args.args[1]
            self.assertEqual(request["base"], "a"*40)
            self.assertEqual(request["currentRiverside"], "b"*40)
            self.assertEqual(set(request["updates"]), set(self.changes))
            u.write(self.state / "pending.json", dict(base="a"*40, revision="b"*40, changes=self.changes, sources=self.versions))
            with patch.object(u, "install", return_value=dict(state="waiting")):
                self.assertEqual(u.watch(self.home, self.state)["state"], "waiting")
            self.assertEqual(agent.call_count, 3)

    def test_failed_mod_cannot_starve_another_or_reset_its_retry(self):
        current = "a"*40
        promoted = json.loads(json.dumps(self.before))
        def attempt(state, request):
            nonlocal current
            if request["selected"] == ["hammer"]:
                raise ValueError("Hammer broke")
            self.assertEqual(set(request["updates"]), {"block_and_brush"})
            current = "b"*40
            for i, row in enumerate(promoted["mods"]):
                if row["name"].startswith("block_and_brush-"):
                    promoted["mods"][i] = self.after["mods"][i]
            u.write(state / "pending.json", dict(base="a"*40, revision=current,
                    changes={"block_and_brush": self.changes["block_and_brush"]}, sources=self.versions))
        def install(home, state, head):
            self.assertEqual(head, "b"*40)
            (state / "pending.json").unlink()
            (state / "attempt.json").unlink()
            return dict(state="installed")
        with patch.object(u, "heads", side_effect=lambda: (current, self.versions)), \
                patch.object(u, "local_main"), patch.object(u, "agent", side_effect=attempt) as agent, \
                patch.object(u, "install", side_effect=install), \
                patch.object(u, "manifest", side_effect=lambda rev: json.dumps(
                    self.before if rev == "a"*40 else promoted).encode()):
            self.assertEqual(u.watch(self.home, self.state)["state"], "installed")
            rows = u.read(self.state / "promotions.json")
            self.assertEqual(rows["hammer"]["state"], "blocked")
            self.assertEqual(rows["block_and_brush"]["state"], "current")
            self.assertEqual(u.watch(self.home, self.state)["state"], "retry scheduled")
            self.assertEqual(agent.call_count, 2)
            self.versions["hammer"]["revision"] = "d"*40
            self.assertEqual(u.watch(self.home, self.state)["state"], "blocked")
            self.assertEqual(agent.call_count, 3)

    def test_busy_pack_can_be_extended_and_failed_extension_keeps_approval(self):
        approved = dict(base="a"*40, revision="b"*40, changes=self.changes, sources={m: dict(self.versions[m]) for m in self.changes})
        u.write(self.state / "pending.json", approved)
        self.versions["frenchies"]["version"] = "0.0.10"
        with patch.object(u, "heads", return_value=("b"*40, self.versions)), \
                patch.object(u, "local_main"), patch.object(u, "agent") as agent, \
                patch.object(u, "install", return_value=dict(state="waiting")), \
                patch.object(u, "manifest", side_effect=lambda ref: json.dumps(
                    self.before if ref == "a"*40 else self.after).encode()):
            u.watch(self.home, self.state)
            self.assertEqual(agent.call_args.args[1]["selected"], ["frenchies"])
            self.assertEqual(set(agent.call_args.args[1]["updates"]), set(self.changes) | {"frenchies"})
            self.assertEqual(u.read(self.state / "pending.json"), approved)
            self.assertEqual(u.read(self.state / "promotions.json")["frenchies"]["state"], "blocked")

    def test_pending_pins_survive_a_newer_version_and_missing_source(self):
        approved = dict(base="a"*40, revision="b"*40, changes=self.changes,
                        sources={mod: dict(revision="a"*40) for mod in self.changes})
        u.write(self.state / "pending.json", approved)
        self.versions["hammer"].update(version="0.0.12", revision="d"*40)
        del self.versions["block_and_brush"]
        self.versions["florafauna"]["version"] = "0.0.10"
        with patch.object(u, "heads", return_value=("b"*40, self.versions)), \
                patch.object(u, "local_main"), patch.object(u, "agent") as agent, \
                patch.object(u, "install", return_value=dict(state="waiting")), \
                patch.object(u, "manifest", side_effect=lambda ref: json.dumps(
                    self.before if ref == "a"*40 else self.after).encode()):
            u.watch(self.home, self.state)
            request = agent.call_args.args[1]
            self.assertEqual(request["selected"], ["florafauna"])
            self.assertEqual(request["updates"]["hammer"]["version"], "0.0.11")
            self.assertEqual(request["updates"]["hammer"]["revision"], "a"*40)
            self.assertEqual(u.read(self.state / "pending.json"), approved)

    def test_cannot_queue_an_unselected_pin_or_rewrite_approved_bytes(self):
        active = dict(request=dict(base="a"*40, updates={"hammer": self.versions["hammer"]}),
                      started=1, currentRiverside="b"*40)
        u.write(self.state / "attempt.json", active)
        with patch.object(u, "heads", return_value=("c"*40, self.versions)), \
                patch.object(u, "local_main"), patch.object(u, "vetted", return_value=self.request):
            with self.assertRaisesRegex(ValueError, "outside this attempt"):
                u.enqueue(self.home, self.state, "a"*40, "c"*40, self.root)
            prior = dict(base="a"*40, revision="b"*40, changes={"hammer": self.changes["hammer"]},
                         sources={"hammer": self.versions["hammer"]})
            u.write(self.state / "pending.json", prior)
            self.request["changes"]["hammer"]["new"]["sha256"] = "1"*64
            with self.assertRaisesRegex(ValueError, "Pending pin changed"):
                u.enqueue(self.home, self.state, "a"*40, "c"*40, self.root)
            self.assertNotEqual(u.read(self.state / "pending.json")["changes"]["hammer"]["new"]["sha256"], "1"*64)

    def test_interrupted_agent_yields_next_turn_to_other_mod(self):
        with patch.object(u, "heads", return_value=("a"*40, self.versions)), \
                patch.object(u, "local_main"), patch.object(u, "agent") as agent, \
                patch.object(u, "manifest", return_value=json.dumps(self.before).encode()):
            request = u.plan("a"*40, self.versions)
            request["updates"].pop("block_and_brush")
            u.write(self.state / "attempt.json", dict(request=request, started=1))
            u.write(self.state / "promotions.json", {"hammer": dict(self.versions["hammer"], state="verifying")})
            u.watch(self.home, self.state)
            agent.assert_called_once()
            self.assertEqual(agent.call_args.args[1]["selected"], ["block_and_brush"])
            hammer = u.read(self.state / "promotions.json")["hammer"]
            self.assertEqual(hammer["diagnosis"], "needs-review")
            self.assertGreater(hammer["retryAfter"], 1)

    def test_missing_source_does_not_hide_healthy_head(self):
        def remote(project):
            if project["key"] == "riverside":
                return "a"*40
            if project["key"] == "hammer":
                raise ValueError("bad version")
            return self.versions[project["modId"]]
        with patch.object(u, "published", side_effect=remote):
            head, versions = u.heads()
        self.assertEqual(head, "a"*40)
        self.assertEqual(set(versions), set(d.IDS) - {"hammer"})

    def test_rollback_preserves_unrelated_collision(self):
        target = self.mods / self.changes["hammer"]["new"]["name"]
        def collision(*args, **kwargs):
            target.write_bytes(b"another process")
            raise FileExistsError(target)
        with patch.object(d.sync, "replace_enrolled", side_effect=collision), self.assertRaises(FileExistsError):
            d.apply(self.profile, self.cache, self.changes, self.files, lambda: True)
        self.assertEqual(target.read_bytes(), b"another process")
        self.assertTrue((self.mods / self.changes["hammer"]["old"]["name"]).is_file())

    def test_new_release_during_deferral_keeps_earlier_upgrades(self):
        self.versions["frenchies"]["version"] = "0.0.10"
        u.write(self.state / "pending.json", dict(base="a"*40, revision="b"*40, changes=self.changes, sources=self.versions))
        with patch.object(u, "heads", return_value=("c"*40, self.versions)), \
                patch.object(u, "local_main"), patch.object(u, "agent") as agent, \
                patch.object(u, "manifest", side_effect=lambda ref: json.dumps(
                    self.before if ref == "a"*40 else self.after).encode()):
            self.assertEqual(u.watch(self.home, self.state)["state"], "blocked")
        request = agent.call_args.args[1]
        self.assertEqual(request["base"], "a"*40)
        self.assertEqual(set(request["updates"]), {"hammer", "block_and_brush"})
        self.assertEqual(u.read(self.state / "promotions.json")["frenchies"]["state"], "queued")
        self.assertTrue((self.state / "superseded.json").exists())

    def test_clean_current_and_unchanged_recheck(self):
        with patch.object(u, "heads", return_value=("b"*40, self.versions)), \
                patch.object(u, "manifest", return_value=json.dumps(self.after).encode()), \
                patch.object(u, "agent") as agent:
            self.assertEqual(u.watch(self.home, self.state)["state"], "current")
            agent.assert_not_called()
        req = dict(base="a"*40, revision="b"*40, changes=self.changes, version="0.7.12")
        u.write(self.state / "pending.json", dict(req, job="old"))
        from contextlib import nullcontext
        with patch.object(u, "local_main"), patch.object(u, "vetted", return_value=dict(req, job="rerun")), \
                patch.object(u, "pinned_tools", return_value=nullcontext()), \
                patch.object(d, "deliver", return_value="installed"):
            self.assertEqual(u.install(self.home, self.state, "b"*40)["state"], "installed")
        self.assertFalse((self.state / "pending.json").exists())
        self.assertTrue((self.state / "installed.json").is_file())
