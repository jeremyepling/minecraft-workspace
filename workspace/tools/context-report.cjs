// Read-only daily context audit. Node 24 supports both active and Zstandard archives.
// No transcript text, command lines, paths, feature titles or thread IDs leave this process.
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const zlib = require('node:zlib');
const {createHash} = require('node:crypto');
const {parseArgs} = require('node:util');

const day = 86400000;
const digest = value => createHash('sha256').update(value).digest('hex');
const ratio = (x, n, scale = 1) => n ? Math.round(100 * scale * x / n) / 100 : null;
function median(values) {
  const a = values.slice().sort((a,b) => a-b);
  return a.length ? Math.round((a[Math.floor((a.length-1)/2)] + a[Math.floor(a.length/2)])/2) : null;
}

function bucket(from, to) {
  return {from, to, threads: new Set(), turns: new Set(), calls: 0, input: 0, cached: 0, output: 0,
    tools: 0, chars: 0, large: 0, truncated: 0, events: {}, models: {}, durations: [], first: [],
    next: [], repeats: 0, commands: 0, compactions: 0};
}

function summary(b) {
  return {
    from: new Date(b.from).toISOString(), until: new Date(b.to).toISOString(),
    threads: b.threads.size, turns: b.turns.size, calls: b.calls, models: b.models,
    uncachedInput: b.input-b.cached, output: b.output, cachePct: ratio(b.cached,b.input,100),
    uncachedPerTurn: ratio(b.input-b.cached,b.turns.size), outputPerTurn: ratio(b.output,b.turns.size),
    tools: b.tools, charactersPerReply: ratio(b.chars,b.tools), largeReplyPct: ratio(b.large,b.tools,100),
    truncationMarkerPct: ratio(b.truncated,b.tools,100), compactions: b.compactions,
    per1000Calls: ratio(b.compactions,b.calls,1000), medianCompactMs: median(b.durations),
    firstPostSamples: b.first.length, medianFirstPostUncached: median(b.first),
    medianFirstPostMs: median(b.next), repeatsAfter: b.repeats, sampledCommands: b.commands,
    events: b.events,
  };
}

function inside(folder, root) {
  const rel = path.relative(root, folder);
  return !rel || (!path.isAbsolute(rel) && rel !== '..' && !rel.startsWith('..' + path.sep));
}

async function scan(file, root, excluded, windows, gaps) {
  const id = path.basename(file).split('.jsonl')[0].slice(-36);
  if (id === excluded) return;
  const source = fs.createReadStream(file, {highWaterMark: 128*1024});
  const stream = file.endsWith('.zst') ? source.pipe(zlib.createZstdDecompress({chunkSize: 128*1024})) : source;
  if (source !== stream) source.on('error', err => stream.destroy(err));
  stream.setEncoding('utf8');
  const seen = new Set(), history = [];
  let own = false, turn = false, post = null, buffer = '';
  function consume(line) {
    const prefix = line.slice(0,160);
    if (!own) {
      const meta = JSON.parse(line).payload;
      if (meta.id !== id || meta.thread_source !== 'user' || !meta.cwd || !inside(meta.cwd,root)) return false;
      own = true;
      return;
    }
    if (!/"type":"(task_started|token_usage_record|compacted|custom_tool_call_output|function_call_output)"/.test(prefix)
        && !(prefix.includes('"item_completed"') && /"type":"(ContextCompaction|CommandExecution)"/.test(line.slice(0,550)))) return;
    const x = JSON.parse(line), p = x.payload, time = Date.parse(x.timestamp);
    const active = windows.filter(b => time >= b.from && time < b.to);
    if (x.type === 'event_msg' && p.type === 'task_started') turn = true;
    if (!turn) return; // skip inherited snapshots in forked history
    if (x.type === 'compacted') {
      post = {at:time, left:10, first:true, windows:active};
      for (const b of active) b.compactions++;
    } else if (x.type === 'token_usage_record' && p.thread_id === id && !seen.has(p.response_id)) {
      seen.add(p.response_id);
      const u = p.usage;
      if (!u || ![u.input_tokens,u.cached_input_tokens,u.output_tokens].every(Number.isFinite)) {
        gaps.usage++; return;
      }
      for (const b of active) {
        b.threads.add(id); b.turns.add(id+p.turn_id); b.calls++;
        b.input += u.input_tokens; b.cached += u.cached_input_tokens; b.output += u.output_tokens;
        const model = p.model || 'unspecified';
        b.models[model] = (b.models[model] || 0) + 1;
        if (post?.first && post.windows.includes(b)) {
          b.first.push(u.input_tokens-u.cached_input_tokens);
          b.next.push(time-post.at);
        }
      }
      if (post) post.first = false;
    } else if (x.type === 'response_item' && p.type.endsWith('call_output')) {
      const text = typeof p.output === 'string' ? p.output :
        p.output?.filter(i => i.type === 'input_text').map(i => i.text).join('\n');
      if (!text) return;
      for (const b of active) {
        b.tools++; b.chars += text.length;
        if (text.length >= 10000) b.large++;
        if (/original token count:|truncated output|tokens truncated|output was truncated/i.test(text)) b.truncated++;
      }
    } else if (p.type === 'item_completed' && p.item.type === 'ContextCompaction') {
      if (p.completed_at_ms > p.started_at_ms && p.started_at_ms > 0)
        for (const b of active) b.durations.push(p.completed_at_ms-p.started_at_ms);
    } else if (p.type === 'item_completed' && p.item.type === 'CommandExecution'
               && p.item.status === 'completed' && p.item.exit_code === 0) {
      const item = p.item, output = item.aggregated_output || '';
      const key = digest(JSON.stringify([item.cwd,item.command,output]));
      if (post && post.left > 0) {
        post.left--;
        for (const b of active) {
          if (!post.windows.includes(b)) continue;
          b.commands++;
          if (output.length >= 200 && history.includes(key)) b.repeats++;
        }
      }
      history.push(key);
      if (history.length > 50) history.shift();
    }
  }
  try {
    for await (const chunk of stream) {
      let start = 0, end;
      while ((end = chunk.indexOf('\n',start)) !== -1) {
        if (consume(buffer + chunk.slice(start,end)) === false) return;
        start = end+1;
        buffer = '';
      }
      buffer += chunk.slice(start);
    }
    if (buffer) consume(buffer);
  } finally {
    source.destroy();
    stream.destroy();
  }
}

async function report(root, home, since, until, excluded) {
  const dir = path.join(root,'workspace','.workbench','context');
  const state = path.join(dir,'enabled.json');
  if (!fs.existsSync(state)) return {enabled:false};
  const pilot = JSON.parse(fs.readFileSync(state,'utf8'));
  const started = Date.parse(pilot.started);
  if (![started,since,until].every(Number.isFinite) || since >= until || until < started)
    throw Error('Expected an ordered review window ending after pilot activation');
  const baseline = bucket(started-14*day,started);
  const trial = bucket(started,until);
  const daily = bucket(Math.max(since,started),until);
  const windows = [baseline,trial,daily];
  const gaps = {files:0,usage:0,events:0,roots:0};
  const visited = new Set();
  for (const area of ['sessions','archived_sessions']) {
    const parent = path.join(home,area);
    if (!fs.existsSync(parent)) {gaps.roots++; continue;}
    for (const name of fs.readdirSync(parent,{recursive:true})) {
      if (!/^rollout-.*\.jsonl(\.zst)?$/.test(path.basename(name))) continue;
      const file = path.join(parent,name);
      try {
        const id = path.basename(name).split('.jsonl')[0].slice(-36);
        if (fs.statSync(file).mtimeMs < baseline.from || visited.has(id)) continue;
        await scan(file, root, excluded, windows, gaps);
        visited.add(id);
      } catch {gaps.files++;}
    }
  }
  // Pair at most one lookup to a reminder in the same thread within ten
  // minutes. A candidate selection may take a second command. This measures
  // use only, not whether the coordinator acted on the right information.
  const pending = new Map();
  for (const name of fs.readdirSync(dir).sort()) {
    if (!/^\d{4}-\d{2}-\d{2}\.jsonl$/.test(name)) continue;
    for (const line of fs.readFileSync(path.join(dir,name),'utf8').split('\n')) {
      if (!line) continue;
      try {
        const e = JSON.parse(line);
        if (e.thread === excluded) continue;
        const time = Date.parse(e.at);
        if (time < started || time >= until) continue;
        if (e.event === 'compact' || e.event === 'resume') {
          pending.delete(e.thread);
          if (e.matches) pending.set(e.thread, e);
        }
        const reminder = pending.get(e.thread);
        if (e.event === 'read' && reminder) {
          pending.delete(e.thread);
          const at = Date.parse(reminder.at);
          if (time >= at && time - at <= 600000) {
            for (const b of [trial,daily]) {
              if (at >= b.from) {
                const key = reminder.event + '.followedByRead';
                b.events[key] = (b.events[key] || 0) + 1;
              }
            }
          }
        }
        for (const b of [trial,daily]) {
          if (!(time >= b.from && time < b.to)) continue;
          const label = e.state ? e.event+'.'+e.state :
            e.matches == null ? e.event : e.event+'.'+(e.matches > 1 ? 'multiple' : e.matches);
          b.events[label] = (b.events[label] || 0)+1;
        }
      } catch {gaps.events++;}
    }
  }
  const config = path.join(root,'.codex','config.toml');
  const configured = fs.existsSync(config) && fs.readFileSync(config,'utf8').replace(/^\uFEFF/,'').startsWith(pilot.config);
  const n = trial.events;
  const reads = Object.keys(n).filter(k=>k.startsWith('read.')).reduce((s,k)=>s+n[k],0);
  const compactHooks = (n['compact.0'] || 0) + (n['compact.1'] || 0) + (n['compact.multiple'] || 0);
  const warnings = [];
  if (!configured) warnings.push('Project settings differ from the pilot.');
  if (trial.compactions && !compactHooks) warnings.push('No compact hook observed. Check trust and session reload.');
  if (n['wrong-task']) warnings.push('Wrong task reported. Recommend pausing recovery for investigation.');
  if (n['hook-error'] || n['save-error']) warnings.push('Investigate checkpoint errors.');
  if (Object.values(gaps).some(Boolean)) warnings.push('Partial inputs. Inspect gaps before comparing.');
  if (!baseline.calls || !trial.calls) warnings.push('Insufficient before/after usage records.');
  return {enabled:true, configured, gaps, warnings, reads, compactHooks, baseline:summary(baseline),
          pilot:summary(trial), review:summary(daily)};
}

if (require.main === module) {
  const {values} = parseArgs({options:{since:{type:'string'},until:{type:'string'}}});
  const until = values.until ? Date.parse(values.until) : Date.now();
  const since = values.since ? Date.parse(values.since) : until-day;
  const home = process.env.CODEX_HOME || path.join(os.homedir(),'.codex');
  report(path.resolve(__dirname,'../..'),home,since,until,process.env.CODEX_THREAD_ID)
    .then(result=>console.log(JSON.stringify(result,null,2)))
    .catch(error=>{console.error(error.message); process.exitCode=1;});
}
module.exports = {report};
