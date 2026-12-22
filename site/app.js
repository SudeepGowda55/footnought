const D = window.DATA, $ = id => document.getElementById(id);
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;

// recorded text only ever goes in as text, never as HTML
function el(tag, props = {}, ...kids) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids.filter(k => k != null));
  return e;
}

const h1 = $("headline"), words = h1.textContent.split(" ");
h1.replaceChildren(...words.flatMap((w, i) => {
  const s = el("span", {}, w);
  s.style.animationDelay = i * 90 + "ms";
  return i ? [" ", s] : [s];
}));

/* ---- replay ---- */
const paper = D.papers.find(p => D.before.question.includes(p.doi));
const retracted = Object.entries(paper.retracted)[0];
const LOOP = "We need to break out.";
let run = D.before, at = 0, timer = 0;

// one hand-drawn ring; every further search on the same number is drawn a little wider
function ring(k) {
  const pts = [];
  for (let i = 0; i <= 26; i++) {
    const a = k * 2.1 + i / 24 * 2 * Math.PI, r = 33 + k * 5.2 + 1.6 * Math.sin(3 * a + k) + i * .12;
    pts.push([(r * 1.12 * Math.cos(a)).toFixed(1), (r * Math.sin(a)).toFixed(1)]);
  }
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p.setAttribute("d", "M" + pts.map((q, i) => i && i < 26 ? `Q${q} ${(+q[0] + +pts[i + 1][0]) / 2} ${(+q[1] + +pts[i + 1][1]) / 2}` : q).slice(0, 26).join(" "));
  p.setAttribute("pathLength", 1);
  p.setAttribute("transform", "translate(50 50)");
  return p;
}

const searches = (r, n, upTo) => r.frames.slice(0, upTo).flatMap(f => f.tools).filter(t => t.name === "find_doi" && t.refs.includes(n)).length;
const refs = run.refs.map((r, i) => {
  const b = el("button", { type: "button", className: "ref" + (r.doi ? "" : " nodoi"), tabIndex: i ? -1 : 0 }, el("b", {}, String(r.n)));
  b.style.setProperty("--n", i);
  b.setAttribute("aria-label", "Reference " + r.n);
  const most = Math.max(searches(D.before, r.n, 99), searches(D.after, r.n, 99));
  if (most) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 100 100");
    svg.setAttribute("aria-hidden", "true");
    for (let k = 0; k < most; k++) svg.append(ring(k));
    b.append(svg);
  }
  const tell = () => {
    const gone = r.doi && r.doi.toLowerCase() === retracted[0];
    $("note").replaceChildren(el("b", {}, `Reference ${r.n}: `), r.doi || `${r.text} (no DOI)`, gone ? `. Retraction notice dated ${retracted[1]}.` : "");
  };
  b.onpointerenter = b.onfocus = b.onclick = tell;
  b.onpointerleave = b.onblur = legend;
  return b;
});
$("field").append(...refs);
$("field").onkeydown = e => {
  const i = refs.indexOf(document.activeElement), cols = getComputedStyle($("field")).gridTemplateColumns.split(" ").length;
  const to = i + ({ ArrowRight: 1, ArrowLeft: -1, ArrowDown: cols, ArrowUp: -cols }[e.key] || 0);
  if (to === i || !refs[to]) return;
  e.preventDefault();
  refs[i].tabIndex = -1;
  refs[to].tabIndex = 0;
  refs[to].focus();
};
function legend() {
  $("note").replaceChildren("Hollow number: no DOI in the list. ", el("b", {}, "Pink ring: one search for it. "), "Green line: DOI sent to the status check. Dark block: retraction found.");
}

const p = (...kids) => el("p", {}, ...kids);
function foot(id, title, ...kids) {
  $("h" + id).textContent = title;
  $(id).replaceChildren(...kids.filter(Boolean));
  $(id).scrollTop = 0;
}
function withMark(text) {
  const i = text.indexOf(LOOP);
  return i < 0 ? [text] : [text.slice(0, i), el("mark", {}, LOOP), text.slice(i + LOOP.length)];
}

function show(i) {
  at = Math.max(0, Math.min(i, run.frames.length + 1));
  const before = run === D.before, last = at === run.frames.length + 1, f = run.frames[at - 1], done = run.frames.slice(0, at).flatMap(x => x.tools);
  refs.forEach((b, k) => {
    const n = run.refs[k].n, count = searches(run, n, at), seen = done.some(t => t.name === "check_status" && t.refs.includes(n));
    b.querySelectorAll("path").forEach((path, j) => path.classList.toggle("on", j < count));
    b.classList.toggle("checked", seen);
    b.classList.toggle("retracted", seen && run.refs[k].doi.toLowerCase() === retracted[0]);
  });

  if (at === 0) {
    foot("a", "The question", p(run.question));
    foot("b", "The paper", p("33 references. Three of them, numbers 5, 6 and 12, have no DOI, so the agent has to search for those."));
    foot("c", "The right answer", p(`One reference is retracted: number 7, ${retracted[0]}. The agent is not told this.`));
  } else if (last) {
    const again = el("button", { type: "button" }, before ? "Play the same paper after the fix" : "Play the first version again");
    again.onclick = () => { pick(before ? "after" : "before"); $("play").focus(); play(); };
    foot("a", "The answer it gave", run.answer ? p(run.answer) : p(el("mark", {}, "Empty."), " It ran out of steps and returned an empty string. The agent span still had status ok."));
    foot("b", before ? "Graded: no answer" : "Graded: right", p(before
      ? "It had already found the retracted reference, number 7, and never said so. It made the same search 12 times."
      : "It names the one retracted reference, and says that three references could not be checked. One search per missing DOI, no repeats."));
    foot("c", before ? "What to watch next" : "What changed", p(before
      ? `This took ${Math.round(run.seconds)} seconds and ${run.frames.length} model calls.`
      : `${Math.round(run.seconds)} seconds and ${run.frames.length} model calls, down from ${Math.round(D.before.seconds)} and ${D.before.frames.length}. The model got its own reasoning back at every step.`), again);
  } else {
    const t = f.tools[0], thought = f.said.filter(s => s.kind === "reasoning"), wrote = f.said.filter(s => s.kind === "text");
    foot("a", !t ? "What it thought, then the answer it wrote" : before ? "What it thought (thrown away before the next step)" : thought.length ? "What it thought (sent back at the next step)" : "What it wrote (sent back at the next step)",
      ...(t && thought.length ? thought : f.said).map(s => p(...withMark(s.text))));
    if (!t) foot("b", "What it called", p("Nothing more. It had what it needed and wrote the answer."));
    else {
      const count = t.name === "find_doi" ? searches(run, t.refs[0], at) : 0;
      const args = t.args.text ? `"${t.args.text}"` : t.args.doi || `${t.args.dois.length} DOIs`;
      foot("b", "What it called", p(el("strong", {}, t.name), " ", args),
        count > 1 ? el("p", { className: "again" }, `The same search again: ${count} times now.`) : null);
    }
    if (!t) foot("c", "What came back", p("No tool result at this step."));
    else if (t.name === "find_doi") foot("c", "What came back", p("The closest matches in Crossref:"), el("ul", {}, ...t.result.map(m => el("li", {}, `${m.title} (${m.published.slice(0, 4)})`))));
    else if (t.name === "check_status") foot("c", "What came back", p(`${t.result.checked} found in Crossref, one notice:`), el("ul", {}, ...t.result.notices.map(m => el("li", {}, el("strong", {}, `${m.type}, ${m.date}`), ` ${m.doi}`))));
    else foot("c", "What came back", p(`${t.result.references} references, ${t.result.without_doi} of them without a DOI.`));
  }

  const secs = last ? run.seconds : f ? f.at : 0;
  $("clock").textContent = `${Math.round(secs)} s of ${Math.round(run.seconds)} s`;
  const range = $("range");
  range.value = at;
  range.setAttribute("aria-valuetext", at === 0 ? "The question" : last ? "The answer" : `${Math.round(secs)} seconds in, ${f.tools[0] ? f.tools[0].name : "writing the answer"}`);
  [...$("ticks").children].forEach((x, k) => x.classList.toggle("done", k <= at));
  $("prev").disabled = at === 0;
  $("next").disabled = last;
}

function pick(name) {
  stop();
  run = D[name];
  document.querySelector(`[name=run][value=${name}]`).checked = true;
  $("range").max = run.frames.length + 1;
  const kind = { find_doi: "find", check_status: "check" };
  $("ticks").replaceChildren(...["", ...run.frames.map(f => kind[f.tools[0]?.name]), ""].map(k => el("i", { className: k || "other" })));
  size();
  $("source").textContent = `Recorded from a real run on ${run.date}, played faster than it happened. Not live. Batch ${run.batch}, Sentry trace ${run.trace}.`;
  show(0);
}
// the thumb is exactly one step wide, so it frames the step it is on
function size() { $("range").style.setProperty("--thumb", $("ticks").offsetWidth / (run.frames.length + 2) + "px"); }
addEventListener("resize", size);

function hold() {
  if (run === D.after) return 3600;
  return at === 8 ? 6500 : at === 9 ? 4500 : at > 9 ? 1300 : at === 0 ? 3500 : 2300;
}
function stop() { clearTimeout(timer); timer = 0; $("play").textContent = "Play"; }
function play() {
  if (at > run.frames.length) show(0);
  $("play").textContent = "Pause";
  timer = setTimeout(() => { show(at + 1); at > run.frames.length ? stop() : play(); }, hold());
}
$("play").onclick = () => timer ? stop() : play();
$("prev").onclick = () => { stop(); show(at - 1); };
$("next").onclick = () => { stop(); show(at + 1); };
$("range").oninput = e => { stop(); show(+e.target.value); };
document.querySelectorAll("[name=run]").forEach(r => r.onchange = () => { pick(r.value); if (!still) play(); });
// someone reading a step should not have it change under them
$("feet").addEventListener("pointerdown", stop);
$("feet").addEventListener("focusin", stop);

legend();
pick("before");
if (still) show(8); else play();

/* ---- table ---- */
const names = { "1-before": "First version", "3b-control": "Control: new API, no reasoning", "3-reasoning-kept": "Reasoning kept", "4-final": "Status in lookups", "5-code-counts": "Code counts" };
const rows = [["right", "Right"], ["wrong", "Wrong"], ["no answer", "No answer"], ["crash", "Crashed"], ["model calls, mean", "Model calls per turn"], ["tools", "Tool calls"], ["repeats", "Repeated lookups"],
  ["in", "Input tokens"], ["out", "Output tokens"], ["seconds, median", "Median seconds"], ["seconds, max", "Slowest turn, seconds"], ["cost USD", "Cost, USD"]];
const th = (scope, ...kids) => { const e = el("th", {}, ...kids); e.scope = scope; return e; };
const mark = g => el("i", { className: "t " + g.replace(" ", "-") });
$("table").append(
  el("thead", {}, el("tr", {}, th("col", "Batch"), ...D.batches.map(b => {
    const dots = el("div", { className: "dots" }, ...D.turns[b].map(mark));
    dots.setAttribute("aria-hidden", "true");
    return th("col", names[b], el("small", {}, b), dots);
  }))),
  el("tbody", {}, ...rows.map(([k, label]) => el("tr", { className: k === "right" ? "main" : "" }, th("row", label), ...D.table[k].map(v => el("td", {}, v.toLocaleString("en-US", { maximumFractionDigits: 4 })))))));

/* ---- papers ---- */
const list = dois => dois.length ? dois.join(", ") : "none";
$("papers").append(...D.papers.map(x => {
  const all = Object.entries(x.retracted);
  const grade = (t, q) => el("span", { className: "grade" }, mark(t.grade), `${q}: ${t.grade}`);
  const answer = (t, q, want) => el("div", {}, el("h3", {}, q), el("p", { className: "said" }, t.answer || "Empty. The model ran out of tokens, and the turn is marked as an error in Sentry."),
    el("small", {}, `Graded ${t.grade}. Right answer: ${want}. Trace ${t.trace}`));
  return el("details", { open: x.turns[1].grade === "wrong" },
    el("summary", {}, el("span", { className: "doi" }, x.doi), el("span", { className: "meta" }, `${x.refs} references`), grade(x.turns[0], "Retracted"), grade(x.turns[1], "Already then")),
    el("p", { className: "truth" }, `Published ${x.published}. Retracted works it cites: ${all.length ? all.map(([d, when]) => `${d} (notice ${when})`).join(", ") : "none"}. `,
      el("a", { href: "https://doi.org/" + x.doi, target: "_blank", rel: "noreferrer" }, "Open the paper")),
    el("div", { className: "pair" }, answer(x.turns[0], "Which of the references have been retracted?", list(all.map(a => a[0]))),
      answer(x.turns[1], "Which of those were already retracted when this paper was published?", list(x.already))));
}));

$("copy").onclick = async () => {
  try { await navigator.clipboard.writeText($("cmd").textContent); $("copy").textContent = "Copied"; }
  catch { getSelection().selectAllChildren($("cmd")); $("copy").textContent = "Selected, now press copy"; }
  setTimeout(() => $("copy").textContent = "Copy the commands", 2000);
};
