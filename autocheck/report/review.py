"""
Step 3 of a run: score summary + review page. Use it through the main command:

    python -m autocheck report pilot                 # prints the scores, writes outputs/autocheck/pilot/review.html
    python -m autocheck report pilot --embed         # crops inside the HTML (one file to share)
    python -m autocheck report pilot --corrections ~/Downloads/pilot_corrections.json

Reads:  <run>/answers.json, <run>/scores.json (made by `check`), <run>/crops/, the full images (link).
Writes: <run>/review.html; with --corrections: <run>/qwen_agreement.json.

In the page: each image shows its crop, its meta (verdict, model, seed...), its DSG score and every
question with Qwen's answer. Click "Qwen wrong" on a wrong answer, tick "Reviewed" when you have
checked an image, then "Export corrections". Give that file back with --corrections to get Qwen's
agreement with you (over reviewed images only), overall and by question type.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
from collections import defaultdict
from pathlib import Path


# ---------------------------------------------------------------- agreement from exported corrections
def agreement(answers: dict, corrections: dict) -> dict:
    reviewed = set(corrections.get("reviewed", []))
    marked = {k: set(v) for k, v in corrections.get("marked", {}).items()}
    unknown = sorted((reviewed | set(marked)) - set(answers["images"]))
    asked = wrong = 0
    by_type = defaultdict(lambda: [0, 0])
    wrong_list = []
    for image_id in sorted(reviewed & set(answers["images"])):
        for a in answers["images"][image_id]["answers"]:
            if a.get("skipped"):
                continue
            is_wrong = a["id"] in marked.get(image_id, set())
            asked += 1
            wrong += is_wrong
            by_type[a["type"]][0] += not is_wrong
            by_type[a["type"]][1] += 1
            if is_wrong:
                wrong_list.append(f"{image_id} q{a['id']} [{a['type']}] {a['text']} -> Qwen said {a['raw']!r}")
    pct = lambda ok, n: round(100 * ok / n, 1) if n else 0.0
    return {
        "reviewed_images": len(reviewed & set(answers["images"])),
        "questions_checked": asked, "qwen_wrong": wrong, "agreement": pct(asked - wrong, asked),
        "by_question_type": {t: {"agreement": pct(ok, n), "n": n} for t, (ok, n) in sorted(by_type.items())},
        "wrong_answers": wrong_list, "unknown_image_ids": unknown,
    }


# ---------------------------------------------------------------- HTML page
def _image_src(run_dir: Path, image_id: str, embed: bool) -> str | None:
    crop = run_dir / "crops" / f"{image_id}.png"
    if not crop.exists():
        return None
    if embed:
        return "data:image/png;base64," + base64.b64encode(crop.read_bytes()).decode()
    return f"crops/{image_id}.png"


def build_html(run_dir: Path, embed: bool = False) -> str:
    answers = json.load(open(run_dir / "answers.json"))
    cards = []
    for image_id, rec in sorted(answers["images"].items()):
        qs = rec["answers"]
        yes = sum(a["answer"] is True for a in qs)
        full = Path(rec["image"])
        cards.append({
            "id": image_id, "crop": _image_src(run_dir, image_id, embed),
            "full": None if embed or not full.exists() else os.path.relpath(full.resolve(), run_dir.resolve()),
            "meta": {k: v for k, v in rec.get("meta", {}).items() if k not in ("attributes",)},
            "score": round(100 * yes / len(qs), 1) if qs else 0.0,
            "questions": [{"id": a["id"], "type": a["type"], "text": a["text"], "answer": a["answer"],
                           "raw": a.get("raw", ""), "skipped": bool(a.get("skipped"))} for a in qs],
        })
    payload = {"run": run_dir.name, "meta": answers.get("meta", {}), "cards": cards}
    data = json.dumps(payload).replace("</", "<\\/")
    return PAGE.replace("__DATA__", data).replace("__TITLE__", f"DSG review: {run_dir.name}")


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>__TITLE__</title>
<style>
  :root { --ink:#1d2330; --muted:#6b7280; --line:#e5e7eb; --bg:#f7f7f5; --yes:#15803d; --no:#b91c1c;
          --unk:#b45309; --skip:#9ca3af; --mark:#fde68a; --accent:#2563eb; }
  * { box-sizing: border-box; }
  body { margin:0; font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif; color:var(--ink); background:var(--bg); }
  header { position:sticky; top:0; z-index:2; background:#fff; border-bottom:1px solid var(--line); padding:12px 20px; }
  h1 { font-size:17px; margin:0 0 6px; }
  .sub { color:var(--muted); font-size:13px; }
  .bar { display:flex; flex-wrap:wrap; gap:10px; align-items:center; margin-top:10px; }
  select, input[type=search], button { font:inherit; padding:5px 8px; border:1px solid var(--line); border-radius:6px; background:#fff; }
  button { cursor:pointer; }
  button.primary { background:var(--accent); color:#fff; border-color:var(--accent); }
  label.chk { display:flex; gap:5px; align-items:center; color:var(--muted); }
  .stats { display:flex; flex-wrap:wrap; gap:18px; margin-top:8px; font-size:13px; }
  .stats b { font-variant-numeric: tabular-nums; }
  table.v { border-collapse:collapse; font-size:13px; }
  table.v td, table.v th { padding:2px 10px 2px 0; text-align:left; font-variant-numeric: tabular-nums; }
  main { display:grid; grid-template-columns:repeat(auto-fill,minmax(600px,1fr)); gap:14px; padding:16px 20px 80px; }
  .card { background:#fff; border:1px solid var(--line); border-radius:10px; display:grid; grid-template-columns:280px 1fr; overflow:hidden; align-items:start; }
  .card.reviewed { border-color:#86efac; }
  .card img { width:280px; height:auto; display:block; cursor:zoom-in; border-right:1px solid var(--line); }
  .noimg { width:280px; min-height:200px; display:grid; place-items:center; color:var(--muted); background:#f3f4f6; font-size:12px; }
  .body { padding:10px 12px; }
  .top { display:flex; justify-content:space-between; gap:8px; align-items:baseline; }
  .id { font-weight:600; word-break:break-all; }
  .score { font-weight:700; font-variant-numeric: tabular-nums; }
  .chips { display:flex; flex-wrap:wrap; gap:4px; margin:6px 0; }
  .chip { font-size:11px; padding:1px 7px; border-radius:99px; background:#f3f4f6; color:#374151; }
  .chip.Pass { background:#dcfce7; } .chip.Partial { background:#fef3c7; } .chip.Fail { background:#fee2e2; }
  .prompt { font-size:12px; color:var(--muted); margin-bottom:6px; }
  ol { list-style:none; padding:0; margin:0; }
  li { display:grid; grid-template-columns:22px 1fr auto; gap:6px; align-items:start; padding:4px 4px; border-radius:6px; }
  li.marked { background:var(--mark); }
  li.skipped { color:var(--skip); }
  .ans { font-weight:700; text-align:center; }
  .yes { color:var(--yes); } .no { color:var(--no); } .unk { color:var(--unk); } .skip { color:var(--skip); }
  .type { font-size:11px; color:var(--muted); margin-right:4px; }
  .wrongbtn { font-size:11px; padding:1px 6px; }
  li.marked .wrongbtn { background:#f59e0b; color:#fff; border-color:#f59e0b; }
  .foot { display:flex; justify-content:space-between; align-items:center; margin-top:8px; }
  dialog { border:none; padding:0; background:transparent; }
  dialog img { max-width:92vw; max-height:92vh; display:block; }
  dialog::backdrop { background:rgba(0,0,0,.8); }
  .empty { padding:40px; color:var(--muted); }
</style>
</head>
<body>
<header>
  <h1>__TITLE__</h1>
  <div class="sub" id="sub"></div>
  <div class="bar" id="filters"></div>
  <div class="stats" id="stats"></div>
</header>
<main id="cards"></main>
<dialog id="zoom"><img alt=""></dialog>
<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const KEY = 'dsg-review:' + D.run;
let state = { marked: {}, reviewed: {} };
try { const s = JSON.parse(localStorage.getItem(KEY) || 'null'); if (s && s.marked) state = s; } catch (e) {}
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {} };
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const isMarked = (id, q) => (state.marked[id] || []).includes(q);

// filters: every meta field with a few distinct values
const SKIP_META = new Set(['prompt', 'room', 'pair_id', 'attributes']);
const fields = {};
D.cards.forEach(c => Object.entries(c.meta).forEach(([k, v]) => {
  if (SKIP_META.has(k) || v === null || typeof v === 'object') return;
  (fields[k] = fields[k] || new Set()).add(String(v));
}));
const filterKeys = Object.keys(fields).filter(k => fields[k].size > 1 && fields[k].size <= 15);
const F = { text: '', onlyNo: false, onlyMarked: false, hideReviewed: false };
const fbar = document.getElementById('filters');
filterKeys.forEach(k => {
  const sel = document.createElement('select');
  sel.innerHTML = `<option value="">${esc(k)}: all</option>` +
    [...fields[k]].sort().map(v => `<option value="${esc(v)}">${esc(k)}: ${esc(v)}</option>`).join('');
  sel.onchange = () => { F[k] = sel.value; render(); };
  fbar.appendChild(sel);
});
fbar.insertAdjacentHTML('beforeend', `
  <input type="search" id="q" placeholder="search image id or question">
  <label class="chk"><input type="checkbox" id="onlyNo"> has a "no"</label>
  <label class="chk"><input type="checkbox" id="onlyMarked"> marked wrong</label>
  <label class="chk"><input type="checkbox" id="hideReviewed"> hide reviewed</label>
  <button class="primary" id="export">Export corrections</button>
  <button id="import">Import…</button><input type="file" id="file" accept=".json" hidden>`);
document.getElementById('q').oninput = e => { F.text = e.target.value.toLowerCase(); render(); };
['onlyNo', 'onlyMarked', 'hideReviewed'].forEach(id =>
  document.getElementById(id).onchange = e => { F[id] = e.target.checked; render(); });

document.getElementById('export').onclick = () => {
  const out = { run: D.run, reviewed: Object.keys(state.reviewed).filter(k => state.reviewed[k]).sort(),
                marked: Object.fromEntries(Object.entries(state.marked).filter(([, v]) => v.length)) };
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(out, null, 2)], { type: 'application/json' }));
  a.download = D.run + '_corrections.json'; a.click();
};
document.getElementById('import').onclick = () => document.getElementById('file').click();
document.getElementById('file').onchange = async e => {
  const f = e.target.files[0]; if (!f) return;
  try {
    const j = JSON.parse(await f.text());
    state = { marked: j.marked || {}, reviewed: Object.fromEntries((j.reviewed || []).map(k => [k, true])) };
    save(); render();
  } catch (err) { alert('Could not read that file: ' + err); }
};

const zoom = document.getElementById('zoom');
zoom.onclick = () => zoom.close();

function visible(c) {
  for (const k of filterKeys) if (F[k] && String(c.meta[k]) !== F[k]) return false;
  if (F.onlyNo && !c.questions.some(q => q.answer !== true)) return false;
  if (F.onlyMarked && !(state.marked[c.id] || []).length) return false;
  if (F.hideReviewed && state.reviewed[c.id]) return false;
  if (F.text && !(c.id.toLowerCase().includes(F.text) ||
      c.questions.some(q => q.text.toLowerCase().includes(F.text)))) return false;
  return true;
}

function stats(shown) {
  const n = D.cards.length, mean = a => a.length ? (a.reduce((x, y) => x + y, 0) / a.length).toFixed(1) : '–';
  let checked = 0, wrong = 0, rev = 0;
  D.cards.forEach(c => { if (!state.reviewed[c.id]) return; rev++;
    c.questions.forEach(q => { if (q.skipped) return; checked++; if (isMarked(c.id, q.id)) wrong++; }); });
  let html = `<span>showing <b>${shown.length}</b> / ${n} images</span>
    <span>mean DSG score (shown) <b>${mean(shown.map(c => c.score))}%</b></span>
    <span>reviewed <b>${rev}</b> / ${n}</span>
    <span>Qwen agreement on reviewed <b>${checked ? (100 * (checked - wrong) / checked).toFixed(1) + '%' : '–'}</b>
      (${wrong} wrong of ${checked} answers)</span>`;
  if (fields.verdict) {
    const rows = ['Pass', 'Partial', 'Fail'].filter(v => fields.verdict.has(v)).map(v => {
      const s = D.cards.filter(c => c.meta.verdict === v).map(c => c.score);
      return `<tr><td>${v}</td><td><b>${mean(s)}%</b></td><td>n=${s.length}</td></tr>`; }).join('');
    html += `<table class="v"><tr><th colspan="3">mean DSG score by your verdict</th></tr>${rows}</table>`;
  }
  document.getElementById('stats').innerHTML = html;
}

function render() {
  const shown = D.cards.filter(visible);
  const main = document.getElementById('cards');
  main.innerHTML = shown.length ? '' : '<div class="empty">No images match the filters.</div>';
  shown.forEach(c => {
    const chips = Object.entries(c.meta).filter(([k, v]) => !SKIP_META.has(k) && v !== null && typeof v !== 'object')
      .map(([k, v]) => `<span class="chip ${k === 'verdict' ? esc(v) : ''}">${esc(k)}: ${esc(v)}</span>`).join('');
    const qs = c.questions.map(q => {
      const [sym, cls, word] = q.skipped ? ['–', 'skip', 'skipped'] : q.answer === true ? ['✓', 'yes', 'yes'] :
        q.answer === false ? ['✗', 'no', 'no'] : ['?', 'unk', 'unclear'];
      const btn = q.skipped ? '' :
        `<button class="wrongbtn" data-id="${esc(c.id)}" data-q="${q.id}">Qwen wrong</button>`;
      return `<li class="${q.skipped ? 'skipped' : ''} ${isMarked(c.id, q.id) ? 'marked' : ''}"
                  title="Qwen said: ${esc(q.raw || word)}">
        <span class="ans ${cls}">${sym}</span>
        <span><span class="type">${esc(q.type)}</span>${esc(q.text)}</span>${btn}</li>`;
    }).join('');
    const img = c.crop ? `<img src="${esc(c.crop)}" alt="${esc(c.id)}" data-full="${esc(c.full || c.crop)}">`
                       : '<div class="noimg">no crop saved</div>';
    main.insertAdjacentHTML('beforeend', `
      <section class="card ${state.reviewed[c.id] ? 'reviewed' : ''}">
        ${img}
        <div class="body">
          <div class="top"><span class="id">${esc(c.id)}</span><span class="score">${c.score}%</span></div>
          <div class="chips">${chips}</div>
          ${c.meta.prompt ? `<div class="prompt">${esc(c.meta.prompt)}</div>` : ''}
          <ol>${qs}</ol>
          <div class="foot">
            <label class="chk"><input type="checkbox" class="rev" data-id="${esc(c.id)}"
              ${state.reviewed[c.id] ? 'checked' : ''}> Reviewed</label>
            ${c.full ? `<a href="${esc(c.full)}" target="_blank">full image</a>` : ''}
          </div>
        </div>
      </section>`);
  });
  main.querySelectorAll('.wrongbtn').forEach(b => b.onclick = () => {
    const id = b.dataset.id, q = +b.dataset.q, list = state.marked[id] = state.marked[id] || [];
    const i = list.indexOf(q); i >= 0 ? list.splice(i, 1) : list.push(q);
    state.reviewed[id] = true; save(); render();
  });
  main.querySelectorAll('.rev').forEach(b => b.onchange = () => { state.reviewed[b.dataset.id] = b.checked; save(); render(); });
  main.querySelectorAll('img[data-full]').forEach(im => im.onclick = () => {
    zoom.querySelector('img').src = im.dataset.full; zoom.showModal(); });
  stats(shown);
}

const m = D.meta || {};
document.getElementById('sub').textContent =
  `${D.cards.length} images · checker: ${m.backend || '?'} ${m.model || ''} · crop margin ${m.crop_margin ?? '?'}` +
  ' · hover an answer to see Qwen\'s exact words · click a crop to zoom';
render();
</script>
</body>
</html>
"""


def report_run(paths, embed: bool = False, corrections: str | None = None, log=print) -> None:
    from autocheck.check.score import print_summary, score_run

    if not paths.answers.exists():
        raise SystemExit(f"{paths.answers} not found. Run `python -m autocheck check <run>` first.")
    if corrections:
        result = agreement(json.load(open(paths.answers)), json.load(open(corrections)))
        paths.agreement.write_text(json.dumps(result, indent=2) + "\n")
        log(f"Reviewed images: {result['reviewed_images']}  answers checked: {result['questions_checked']}")
        log(f"Qwen agreement with you: {result['agreement']}%  ({result['qwen_wrong']} wrong)")
        for t, v in result["by_question_type"].items():
            log(f"  {t:<10} {v['agreement']:>5}%  (n={v['n']})")
        if result["unknown_image_ids"]:
            log(f"WARNING: not in this run: {', '.join(result['unknown_image_ids'])}")
        for line in result["wrong_answers"]:
            log("  wrong: " + line)
        log(f"Saved {paths.agreement}")
        return
    scores = json.load(open(paths.scores)) if paths.scores.exists() else score_run(paths, log=lambda *a: None)
    print_summary(scores)
    paths.review.write_text(build_html(paths.root, embed))
    log(f"\nReview page: {paths.review}  (open it in a browser)")


def main(argv=None) -> int:
    """Low-level form for any folder with answers.json (the main command is `python -m autocheck report`)."""
    from autocheck.core.paths import RunPaths

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir", help="folder that contains answers.json (and crops/)")
    ap.add_argument("--embed", action="store_true", help="put the crops inside the HTML (one file you can share)")
    ap.add_argument("--corrections", help="file exported from the review page: print Qwen's agreement with you")
    args = ap.parse_args(argv)
    report_run(RunPaths(Path(args.run_dir)), args.embed, args.corrections)
    return 0


if __name__ == "__main__":
    sys.exit(main())
