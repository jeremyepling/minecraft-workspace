# Workbench dashboard

Workbench owns the shared dashboard. Edit worker/view.html, worker/map.js and worker/map.css. The compiler emits separate local and owner-only views. Sections marked /*@local*/ hold local data and controls. A /*@hosted*/ alternative is optional. End each section with /*@end*/. Keep engineering records, filesystem paths, logs and private configuration out of the hosted page.

Run `python -B tools/workbench_dashboard.py` from the Workbench workspace, then run `node scripts/test.mjs`, `node scripts/test-map.mjs`, `node scripts/test-coordinator.mjs`, `node scripts/test-playtest.mjs` and `node scripts/test-general.mjs` here with jsdom 26.1.0 on NODE_PATH. The generated worker/index.js is a build output. Use the [Workbench dashboard delivery guide](../docs/dashboard.md) for playtest enrollment, service changes and recovery. The hosting service retains the private identity, storage bindings and generated release copy.
