const token = location.hash.slice(1);
history.replaceState(null, "", "/");
const $ = id => document.getElementById(id);
const editor = $("editor");
let readFailed = false;
let current, busy = false, conflict = false;

const theme = $("theme");
theme.value = document.documentElement.dataset.theme;
theme.disabled = !token;
let pending = Promise.resolve();
theme.onchange = () => {
  const choice = theme.value;
  document.documentElement.dataset.theme = choice;
  pending = pending.then(async () => {
    try {
      const response = await fetch("/theme", {
        method: "POST", headers: {"Content-Type": "application/json", Authorization: "Bearer " + token},
        body: JSON.stringify(choice), redirect: "error", credentials: "omit", keepalive: true
      });
      if (!response.ok) throw Error();
      $("theme-error").textContent = "";
    } catch {
      $("theme-error").textContent = "Theme changed for this tab only.";
    }
  });
};

function node(tag, text) {
  const item = document.createElement(tag);
  item.textContent = text;
  return item;
}

function status(text, warn = false) {
  $("status").textContent = text;
  $("status").classList.toggle("warn", warn);
}

function clearSelection() {
  document.querySelectorAll(".selected").forEach(item => item.classList.remove("selected"));
  for (const run of document.querySelectorAll("#source .run")) {
    while (run.firstChild) run.before(run.firstChild);
    run.remove();
  }
}

function jump(target) {
  target.scrollIntoView({block: "center"});
  target.focus({preventScroll: true});
  // Defer unwrapping until the next jump so blur never moves a click or Tab target.
  const selection = document.querySelectorAll(".selected");
  target.onblur = () => {
    if (!document.hasFocus()) return;
    selection.forEach(item => item.classList.remove("selected"));
    target.onblur = null;
  };
}

// Wrap each continuous run once. Inline outlines follow wrapping and resizing.
function selectRanges(parts, ranges) {
  clearSelection();
  let run, last;
  // Passage members are ordered by start, even when one encloses another.
  for (const {start, end} of ranges) {
    if (last === undefined || start > last) {
      run = node("span", "");
      run.className = "run selected";
      parts.get(start).before(run);
      last = start;
    }
    if (end <= last) continue;
    const stop = parts.get(end - 1);
    const range = document.createRange();
    range.setStartAfter(run);
    range.setEndAfter(stop);
    run.append(range.extractContents());
    last = end;
  }
  jump(parts.get(ranges[0].start));
}

// Group for presentation only. Every jump still uses the original finding ID.
const wording = new Set(["slop_word", "slop_phrase", "cliche_phrase", "pretentious_word",
  "verbose_phrase", "redundant_pair", "ecstatic_adjective", "setup_resolution"]);

function passages(points, findings, paragraphs) {
  const groups = [];
  const ordered = findings.map((item, id) => ({...item, id}))
    .sort((a, b) => (a.start ?? Infinity) - (b.start ?? Infinity));
  let p = 0;
  for (const {id, start, end, rule} of ordered) {
    if (start === null || start >= end) {
      groups.push({ids: [id]});
      continue;
    }
    while (p < paragraphs.length && paragraphs[p].end <= start) p++;
    const within = paragraphs[p]?.start <= start && end <= paragraphs[p].end;
    const last = groups.at(-1);
    const family = wording.has(rule) ? "wording" : rule;
    if (within && last?.within && last.paragraph === p && (
      start < last.end ||
      (family === last.family && start - last.end <= 32 &&
        !/[.!?;。！？\r\n]/u.test(points.slice(last.end, start).join("")))
    )) {
      last.ids.push(id);
      last.end = Math.max(end, last.end);
      if (family !== last.family) last.family = null;
    } else {
      groups.push({ids: [id], end, family, paragraph: paragraphs[p]?.start <= start ? p : null, within});
    }
  }
  return groups;
}

// Only classify known aggregate checks. A missing range alone proves no scope.
const wide = new Map([
  ["bullet_density", "This compares bulleted lines with all nonempty lines."],
  ["blockquote_density", "This counts quoted lines across the draft."],
  ["horizontal_rules", "This counts section dividers across the draft."],
  ["paragraph_balance", "The shortest and longest body paragraphs are similar in length."],
  ["paragraph_cv", "Paragraph lengths vary little across the draft."],
  ["rhythm", "Sentence lengths vary little across the draft."],
  ["exclamation_density", "This measures how often exclamation marks appear."],
  ["colon_density", "This measures how often colons appear."],
  ["em_dash", "This measures how often em dashes appear."],
  ["copula_chain", "This compares linking verbs across sentences."],
  ["phrase_reuse", "This checks repetition across the draft."]
]);

function renderFindings(points, findings, paragraphs, parts) {
  function excerpt({start, end}) {
    return points.slice(start, Math.min(end, start + 48)).join("") + (end - start > 48 ? "…" : "");
  }
  const cards = [];
  const list = $("findings");
  list.replaceChildren();
  const sections = paragraphs.map((item, id) => {
    const section = document.createElement("section");
    const heading = node("h4", "");
    const button = paragraphButton(item, id);
    button.onclick = () => selectRanges(parts, [item]);
    heading.append(button);
    section.append(heading);
    return section;
  });
  const documentWide = node("section", "");
  const uncertain = node("section", "");
  const outside = node("section", "");
  for (const {ids, paragraph, family} of passages(points, findings, paragraphs)) {
    const first = findings[ids[0]];
    const section = sections[paragraph] ?? (first.start !== null ? outside :
      wide.has(first.rule) ? documentWide : uncertain);
    let parent = section;
    if (ids.length > 1) {
      parent = document.createElement("details");
      const summary = node("summary", ids.length + " related findings");
      const rules = new Set(ids.map(id => findings[id].rule));
      let advice = findings[ids[0]].advice;
      if (family === "wording") {
        advice = rules.has("setup_resolution")
          ? "Lead with what changed and replace stock expressions with specifics."
          : "Replace wording like “" + excerpt(findings[ids[0]]) + "” with a specific action or result.";
      } else if (rules.size > 1) {
        advice = "These checks overlap. " + advice;
      }
      summary.append(node("span", advice));
      const together = node("button", "Show together");
      together.onclick = () => selectRanges(parts, ids.map(id => findings[id]));
      parent.append(summary, together);
      section.append(parent);
    }
    for (const id of ids) {
      const {rule, penalty, advice, start, end} = findings[id];
      const located = start !== null && start < end;
      const card = document.createElement(located ? "button" : "div");
      const label = rule === "paragraph_cv" ? "paragraph CV" : rule.replaceAll("_", " ");
      card.append(node("strong", label + " · " + penalty));
      if (section === documentWide) card.append(wide.get(rule) + " ");
      if (located) {
        card.append(node("q", excerpt(findings[id])));
        card.onclick = () => selectRanges(parts, [findings[id]]);
      }
      card.append(advice);
      parent.append(card);
      cards[id] = card;
    }
  }
  function extra(section, title, explanation) {
    if (!section.childElementCount) return;
    section.prepend(node("h4", title), node("p", explanation));
    list.append(section);
  }
  extra(documentWide, "Document-wide", "These checks measure patterns across the draft. No single passage accounts for them.");
  extra(uncertain, "No exact location", "The analyzer supplied no verified text range for these findings.");
  const other = node("details", "");
  other.append(node("summary", "Paragraphs without a match"));
  for (const section of sections) {
    if (section.childElementCount > 1) list.append(section);
    else other.append(section);
  }
  extra(outside, "Other passages", "These matches start outside the numbered paragraphs.");
  if (other.childElementCount > 1) list.append(other);
  return cards;
}

function paragraphButton({penalty, density, word_count}, id) {
  const bar = document.createElement("button");
  const number = node("b", "Paragraph " + (id + 1));
  const raw = node("span", "Penalty points: " + penalty);
  const rate = node("span", density === null ? "Fewer than 20 words*" : "Per 100 words: " + density.toFixed(1));
  if (density === null) bar.setAttribute("aria-describedby", "threshold");
  bar.append(number, node("span", word_count + (word_count === 1 ? " word" : " words")), raw, rate);
  bar.className = density === null || density === 0 ? "quiet" : density < 10 ? "mild" : "hot";
  return bar;
}

// Slice in Unicode code points. Split at every edge so an overlap never loses a finding.
function annotate(text, {findings, paragraphs}) {
  const points = Array.from(text);
  const events = new Map();
  function edge(at) {
    if (!events.has(at)) events.set(at, {starts: [], ends: [], paragraph: false});
    return events.get(at);
  }
  findings.forEach(({start, end}, id) => {
    if (start === null || start >= end) return;
    edge(start).starts.push(id);
    edge(end).ends.push(id);
  });
  paragraphs.forEach(({start, end}) => {
    edge(start).paragraph = true;
    edge(end);
  });
  const source = $("source");
  source.replaceChildren();
  const active = new Set(), parts = new Map();
  const cards = renderFindings(points, findings, paragraphs, parts);
  const edges = [...new Set([0, ...events.keys(), points.length])].sort((a,b) => a - b);
  for (let i = 0; i < edges.length - 1; i++) {
    const at = edges[i], event = events.get(at);
    event?.ends.forEach(id => active.delete(id));
    event?.starts.forEach(id => active.add(id));
    const part = node(active.size ? "mark" : "span", points.slice(at, edges[i+1]).join(""));
    // Index both ends so a jump selects every segment of this match, and no gaps.
    parts.set(at, part);
    parts.set(edges[i+1] - 1, part);
    if (event?.paragraph) part.tabIndex = -1;
    if (active.size) {
      const ids = [...active];
      if (ids.length > 1) part.className = "layered";
      part.title = ids.map(id => findings[id].advice).join("\n");
      let next = 0;
      part.tabIndex = 0;
      part.setAttribute("role", "button");
      part.onclick = () => {
        const card = cards[ids[next++ % ids.length]];
        const group = card.closest("details");
        if (group) group.open = true;
        clearSelection();
        card.classList.add("selected");
        jump(card);
      };
      part.onkeydown = event => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          part.click();
        }
      };
    }
    source.append(part);
  }
}

function render(snapshot) {
  const {text, report, signal} = snapshot;
  annotate(text, report);
  $("words").textContent = report.word_count + (report.word_count === 1 ? " word" : " words");
  $("profile").textContent = "Profile · " + report.preset;
  const raw = report.findings.reduce((sum, item) => sum + Math.abs(item.penalty), 0);
  $("points").textContent = report.skipped ? "Skipped" : raw;
  $("rate").textContent = report.skipped ? "Skipped" : report.word_count < 20
    ? "Fewer than 20 words*" : (100 * raw / report.word_count).toFixed(1);
  $("threshold").hidden = (report.skipped || report.word_count >= 20) &&
    report.paragraphs.every(item => item.density !== null);
  $("score").textContent = report.skipped ? "Skipped" : report.score + "/100";
  $("count").textContent = "Findings · " + report.findings.length;
  $("signal").hidden = signal === null;
  $("signal").replaceChildren(node("h3", "Experimental model"), node("p", signal));
  $("review").replaceChildren(...report.review_requirements.map(review => {
    const box = node("details", "");
    box.append(node("summary", "Pending review · " + review.rule), node("p", review.reason),
      ...review.criteria.map(item => node("p", item.instruction)));
    return box;
  }));
  current = snapshot;
  document.querySelector("main").hidden = false;
  editing(false);
}

function editing(enabled) {
  $("editor").hidden = $("save").hidden = $("cancel").hidden = !enabled;
  $("source").hidden = document.querySelector("aside").hidden = enabled;
  $("edit").hidden = enabled || !current.edit;
  editor.value = enabled ? current.text : "";
  conflict = false;
  readFailed = false;
  if (enabled) editor.focus();
  showMode();
}

function showMode() {
  const enabled = !editor.hidden;
  $("mode").textContent = enabled ? "Editing draft" : current.watch ? "Live updates from source" : "Snapshot";
  status(enabled ? "No autosave" : current.edit ? "Ready to edit" : "Read only");
}

async function refresh(save = false) {
  if (busy || (!save && conflict)) return;
  busy = true;
  if (save) editor.readOnly = true;
  $("save").disabled = true;
  try {
    const body = {revision: current ? current.report.text_sha256 : "", edit: current?.edit};
    if (save) body.text = editor.value;
    const response = await fetch(save ? "/save" : "/read", {
      method: "POST", headers: {"Content-Type": "application/json", Authorization: "Bearer " + token},
      body: JSON.stringify(body), redirect: "error", credentials: "omit"
    });
    if (response.status === 204) {
      if (readFailed) showMode();
      readFailed = false;
      return;
    }
    if (!editor.hidden && response.status === 409) return changed();
    if (!response.ok) throw Error();
    const snapshot = await response.json();
    const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(snapshot.text));
    const hex = Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, "0")).join("");
    if (snapshot.report.offset_unit !== "unicode_codepoint" || hex !== snapshot.report.text_sha256) throw Error();
    if (!save && !editor.hidden) return changed();
    render(snapshot);
    if (save) status("Saved");
  } catch {
    readFailed = !save;
    if (current?.watch && editor.hidden) $("mode").textContent = "Updates interrupted";
    if (save) conflict = true;
    status(save ? "Save not confirmed. Check the file and copy edits before cancelling." : "Cannot read draft. Check the file or restart the reader.", true);
  } finally {
    busy = false;
    editor.readOnly = false;
    $("save").disabled = conflict;
  }
}

function changed() {
  conflict = true;
  status("File changed. Copy your edits, then cancel to reload.", true);
}

$("edit").onclick = () => editing(true);
$("cancel").onclick = () => {
  if (busy || !confirm("Discard your edits and reload from disk?")) return;
  editing(false);
  refresh();
};
$("save").onclick = () => refresh(true);
if (token) {
  await refresh();
  if (current?.watch) setInterval(() => refresh(), 1000);
} else status("Session closed. Launch the reader again.", true);
