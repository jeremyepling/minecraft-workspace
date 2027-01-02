// Only published Workbench snapshots supply code. Profile paths supply data only.
import {createHash} from "node:crypto";
import {readFile, readdir, realpath} from "node:fs/promises";
import {dirname, join, resolve} from "node:path";
import {pathToFileURL} from "node:url";
import {setTimeout as sleep} from "node:timers/promises";

const revision = /^[0-9a-f]{40}$/;
const scripts = ["pack-voice.mjs", "brine-voice.mjs", "brine-supplies.mjs", "codex-runtime.mjs",
                 "voice/WindowsVoiceHost.cs", "voice/WindowsAudio.cs"];
const hash = async path => createHash("sha512").update(await readFile(path)).digest("hex");
const json = async path => JSON.parse((await readFile(path, "utf8")).replace(/^\uFEFF/, ""));

async function checkedHost(base, id, release) {
  if (!revision.test(id) || release.revision !== id) throw Error("Invalid Brine snapshot");
  for (const name of scripts) {
    const file = join(base, id, "scripts", name);
    if (await realpath(file) !== file || await hash(file) !== release.scripts[name])
      throw Error("Changed Brine host " + id);
  }
  return import(pathToFileURL(join(base, id, "scripts/pack-voice.mjs")));
}

export async function routes(base, current, profiles) {
  const releases = new Map();
  for (const id of [current, ...await readdir(base)]) {
    if (!revision.test(id) || releases.has(id)) continue;
    try {
      const data = await json(join(base, id, "release.json"));
      if (data.revision === id) releases.set(id, data);
    } catch { /* Pre-migration snapshots have no release receipt. */ }
  }
  const groups = new Map();
  for (const [key, root] of Object.entries(profiles)) {
    try {
      const folder = join(root, "mods");
      const jars = (await readdir(folder)).filter(name => /^brine.*\.jar$/i.test(name));
      if (jars.length !== 1) continue;
      const digest = await hash(join(folder, jars[0]));
      for (const [id, release] of releases) {
        if (!Object.values(release.clients).includes(digest)) continue;
        if (!groups.has(id)) groups.set(id, {release, paths: {}, clients: {}});
        groups.get(id).paths[key] = root;
        groups.get(id).clients[key] = Object.keys(release.clients).find(name => release.clients[name] === digest);
        break;
      }
    } catch { /* Missing or inaccessible profiles must not interrupt another pack. */ }
  }
  return groups;
}

async function listen(config) {
  const base = await realpath(dirname(dirname(config))), current = process.env.BRINE_REVISION;
  const profiles = await json(config);
  const stop = new AbortController();
  for (const event of ["SIGINT", "SIGTERM"]) process.on(event, () => stop.abort());
  // Switch only after closing the previous session. A promoted pack can catch up
  // independently, even when the latest main and the current pack pin differ.
  const active = new Map();
  try {
    while (!stop.signal.aborted &&
           (await readFile(join(base, "installed.txt"), "utf8")).trim() === current) {
      const next = await routes(base, current, profiles);
      for (const [key, session] of active) {
        if (next.get(session.id)?.clients[key] !== session.client || session.done) {
          session.stop.abort();
          await session.work;
          active.delete(key);
        }
      }
      for (const [id, group] of next) {
        for (const [key, root] of Object.entries(group.paths)) {
          if (active.has(key)) continue;
          try {
            const host = await checkedHost(base, id, group.release);
            const session = {id, client: group.clients[key], stop: new AbortController()};
            const accept = (_, pulse) => {
              const c = pulse.context;
              return c && group.clients[key] === 'brine-' + c.minecraft + '-' + c.loader + '-' + c.version + '.jar';
            };
            session.work = host.watch({[key]: root}, session.stop.signal, undefined, {accept})
              .catch(() => console.error("Brine watch failed", id)).finally(() => { session.done = true; });
            active.set(key, session);
          } catch { console.error("Invalid Brine host snapshot", id); }
        }
      }
      await sleep(2500);
    }
  } finally {
    for (const session of active.values()) session.stop.abort();
    await Promise.all([...active.values()].map(s => s.work));
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  if (process.argv[3] === "--check") {
    const config = process.argv[2], base = await realpath(dirname(dirname(config)));
    const profiles = await json(config);
    const groups = await routes(base, process.env.BRINE_REVISION, profiles);
    const missing = Object.keys(profiles).filter(key => ![...groups.values()].some(g => g.paths[key]));
    if (missing.length || !groups.size) throw Error("Unmatched Brine clients: " + missing.join(", "));
    for (const [id, group] of groups) {
      await checkedHost(base, id, group.release);
      console.log(id, Object.keys(group.paths).join(", "));
    }
  } else await listen(process.argv[2]);
}
