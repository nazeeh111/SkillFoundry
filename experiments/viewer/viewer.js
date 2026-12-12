"use strict";

// All inputs are public artifacts included in the snapshot. No filesystem,
// storage, model or network access is needed when viewing the results.
(async () => {
  const $ = id => document.getElementById(id);
  const escape = value => String(value).replace(/[&<>"']/g, c => ({
    "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
  })[c]);
  const set = (id, text) => { $(id).textContent = text; };
  const html = (id, markup) => { $(id).innerHTML = markup; };
  const stageNames = {
    chronological:"Dated reports", recovery:"Recovery", reuse:"Frozen reuse",
    retention:"Later reports", hard:"New combinations", independent:"Independent"
  };
  const fields = {
    temp_max:"High temperature", temp_min:"Low temperature",
    precipitation:"Precipitation", wind:"Wind"
  };
  const I = "targeted";
  const outcomeNames = {
    own:"Learned only", other:"Comparison only", both:"Both correct", neither:"Neither correct"
  };
  const palette = ["Skill guide","Dialect","Glossary","Window","Merge"];
  const blank = "—";
  const sign = value => value > 0 ? "+" + value : String(value).replace("-", "−");
  const fixed = n => Number(n).toFixed(1).replace("-", "−");
  const size = mask => mask.toString(2).split("1").length - 1;

  let data, model, opponent, rows, matches, task;
  let filter = "all";
  let inspected = 0;

  function assert(ok, message) {
    if (!ok) throw new Error(message);
  }

  function options(id, entries, value) {
    const input = $(id);
    input.replaceChildren(...entries.map(([key, label]) => new Option(label, key)));
    if (value !== undefined) input.value = value;
  }

  function inPhase(key, stage) {
    return key === "chronological" ? stage !== "independent" : key === stage;
  }

  function taskName(uid) {
    const job = data.jobs[uid];
    if (job.stage === "independent") return `${uid} · ${fields[job.job.quantity]}`;
    return `${job.job.end} · ${uid.startsWith("new-york") ? "New York" : "Seattle"}`;
  }

  function assemble(id) {
    const record = model.records[id];
    const original = data.jobs[id];
    const winners = record.passed;
    const k = Math.min(...winners.map(size));
    const minimum = winners.filter(mask => size(mask) === k);
    const ok = key => winners.includes(record.predictions[key][0]);
    const group = ok(I) ? (ok(opponent) ? "both" : "own") : (ok(opponent) ? "other" : "neither");
    const failed = !winners.includes(0);
    return { id, ...record, ...original, minimum, k, ok, failed, group };
  }

  function compare(eligible, test) {
    const group = rows.filter(eligible);
    return {
      n: group.length,
      hits: [I, opponent].map(key => group.reduce((n,r) => n + Number(test(r,key)), 0))
    };
  }

  function measure(label, detail, {n, hits}) {
    const value = v => n ? `${v} / ${n}` : blank;
    const bars = hits.map(v => `<div class="lane"><b style="width:${n ? 100*v/n : 0}%"></b></div>`);
    const alt = n ? `${hits[0]} and ${hits[1]} out of ${n}` : "No eligible tasks";
    return `<div class="pair" role="group" aria-label="${label}. ${alt}">
      <div class="label">${label}<small>${n ? detail : "No eligible tasks"}</small></div>
      <div class="tracks" aria-hidden="true">${bars.join("")}</div>
      <div class="totals">${hits.map(v => `<span>${value(v)}</span>`).join("")}</div>
    </div>`;
  }

  function difference(n, what) {
    return n === 0 ? "the same number of " + what
      : `${Math.abs(n)} ${n > 0 ? "more" : "fewer"} ${what}`;
  }

  function refresh() {
    model = data.models[$("planner").value];
    opponent = $("opponent").value;
    const phase = $("subset").value;
    rows = data.order.filter(id => inPhase(phase, data.jobs[id].stage)).map(assemble);
    const exact = compare(() => true, (r,k) => r.ok(k));
    const min = compare(r => r.failed, (r,k) => r.minimum.includes(r.predictions[k][0]));
    const pairs = compare(r => r.k === 2, (r,k) => r.ok(k));
    const extra = exact.hits[0] - exact.hits[1];
    const saved = min.hits[0] - min.hits[1];
    const counts = {own:0,other:0,both:0,neither:0};
    for (const row of rows) counts[row.group]++;
    assert(counts.both + counts.own === exact.hits[0], "Learned count mismatch");
    assert(counts.both + counts.other === exact.hits[1], "Comparison count mismatch");
    assert(counts.own - counts.other === extra, "Paired differences disagree");
    const findings = `${difference(extra,"correct reports")}, ${difference(saved,"minimum repairs")}`;
    set("summary", "Learned policy · " + findings);
    html("key", `<span><i></i>Learned policy</span><span><i></i>${escape(data.arms[opponent])}</span>`);
    html("plot", [
      measure("Correct reports", "All selected jobs", exact),
      measure("Minimum repairs", "Original failures", min),
      measure("Pairs recovered", "Need two edits", pairs)
    ].join(""));
    const estimate = model.estimates[opponent];
    if (phase === "chronological") {
      assert(estimate.wins === counts.own && estimate.losses === counts.other, "Paired interval mismatch");
      const [lo, hi] = estimate.ci95;
      set("effect", `Accuracy gap ${estimate.points > 0 ? "+" : ""}${fixed(estimate.points)} pp · 95% CI ${fixed(lo)} to ${fixed(hi)} pp`);
    } else {
      set("effect", `${rows.filter(r => !r.passed.length).length} of ${rows.length} jobs have no successful change in the menu`);
    }
    set("count", `${rows.length} tasks`);
    html("buckets", Object.entries(outcomeNames).map(([key, name]) =>
      `<button type="button" class="group" data-group="${key}" ${counts[key] ? "" : "disabled"}>
        <span>${name}</span><strong>${counts[key]}</strong><svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16"><path d="M6 4l4 4-4 4" stroke="currentColor" fill="none" stroke-width="1.4" stroke-linejoin="round"/></svg></button>`
    ).join(""));
    set("all", "All " + rows.length + " tasks");
    const gate = model.controls;
    const atoms = model.components;
    const decision = atoms.selector_gate ? "Eligible for reuse" : "Withheld from deployment";
    set("gate", "Learned policy checks · " + decision);
    const dependency = atoms.blocked_by.length
      ? `Components that failed a check include ${atoms.blocked_by.map(escape).join(", ")}.`
      : "Every required component passed its own checks.";
    html("admission", `<p>${gate.transfer.wins.length} transfer wins on ${gate.transfer.total} tasks.
      ${gate.regression.baseline - gate.regression.losses.length} of ${gate.regression.baseline}
      correct controls preserved. ${dependency} The comparisons include experimental policies even when deployment was blocked.</p>
      <p>All decisions were fixed before grading. The SHA-256 digest of the 130 held-out decisions is
      <code>${escape(model.seal)}</code>.</p>`);
    selectGroup("all");
  }

  function selectGroup(name) {
    filter = name;
    $("search").value = "";
    for (const b of document.querySelectorAll("[data-group]"))
      b.setAttribute("aria-pressed", String(b.dataset.group === filter));
    $("all").setAttribute("aria-pressed", String(filter === "all"));
    find();
  }

  function find() {
    const query = $("search").value.trim().toLowerCase();
    matches = rows.filter(r => (filter === "all" || r.group === filter) &&
      [r.id, taskName(r.id), fields[r.job.quantity], r.job.quantity, r.job.request, r.job.start, r.job.end]
        .join(" ").toLowerCase().includes(query));
    options("task", matches.map(r => [r.id,taskName(r.id)]));
    $("task").disabled = !matches.length;
    $("empty").hidden = Boolean(matches.length);
    $("details").hidden = !matches.length;
    const different = !query && filter === "all"
      ? matches.findIndex(r => r.group === "own" || r.group === "other")
      : -1;
    chooseTask(Math.max(different, 0));
  }

  function result(mask) {
    return task.outputs[task.map[data.menu.indexOf(mask)]];
  }

  function label(mask) {
    return mask ? data.names[mask].split("+").join(" + ") : "Unchanged";
  }

  function statusMark(minimum, pass) {
    const path = minimum ? '<path d="M3 8l3 3 7-7"/>' :
      pass ? '<circle cx="8" cy="8" r="4.5"/>' : '<path d="M5 5l6 6M5 11l6-6"/>';
    return '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" ' +
      'stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5">' +
      path + '</svg>';
  }

  function chooseTask(index) {
    task = matches[index];
    $("prev").disabled = index <= 0;
    $("next").disabled = index >= matches.length - 1;
    set("position", `${task ? index + 1 : 0} / ${matches.length}`);
    if (!task) return;
    $("task").selectedIndex = index;
    const job = task.job;
    html("request",`<p>${escape(job.request)}</p>
      <div class="muted small">${escape(fields[job.quantity])} · ${escape(job.start)} to ${escape(job.end)} ·
      ${escape(stageNames[task.stage])} · Original output ${escape(task.symptom)}</div>`);
    const policies = Array.from(new Set([I,opponent,"native"]));
    html("decisions", policies.map(key => {
      const [mask,probes] = task.predictions[key];
      const transcript = probes.map(b => `${data.names[b]} ${sign(task.signs[data.bits.indexOf(b)])}`).join(" → ");
      return `<button type="button" class="pick" data-change="${mask}">
        <span class="who">${escape(data.arms[key])}<span>${task.ok(key) ? "Pass" : "Fail"}</span></span>
        <span>${escape(label(mask))}</span>
        <span class="muted small">${escape(transcript || "No diagnostics")}</span>
      </button>`;
    }).join(""));
    const answer = task.minimum.length ? task.minimum.map(label).join(" or ") : "No configuration passed";
    html("explain", `<p class="muted small">Smallest successful change</p><p>${escape(answer)}</p>`);
    const cell = mask => {
      const smallest = task.minimum.includes(mask);
      const pass = task.passed.includes(mask);
      const status = smallest ? "Minimum" : pass ? "Pass" : "Fail";
      const description = escape(`${label(mask)}. ${status}`);
      const symbol = statusMark(smallest, pass);
      return `<button type="button" class="${smallest ? "min" : pass ? "win" : ""} ${!mask ? "native" : ""}"
        aria-label="${description}" title="${description}" data-change="${mask}">${mask ? symbol : "Unchanged " + symbol}</button>`;
    };
    let grid = cell(0) + '<span aria-hidden="true"></span>';
    for (const s of palette) grid += `<span class="code">${s[0]}</span>`;
    data.bits.forEach((a,i) => {
      grid += `<span class="axis">${palette[i]}</span>`;
      data.bits.forEach((b,j) => { grid += j <= i ? cell(a|b) : "<span></span>"; });
    });
    html("matrix",grid);
    assert($("matrix").querySelectorAll("button").length === 16, "Unexpected grid size");
    html("legend", '<span>' + statusMark(true,true) + 'Minimum' + statusMark(false,true) +
      'Pass' + statusMark(false,false) + 'Fail</span>Diagonal cells test one change. Off-diagonal cells combine two.');
    const signs = data.bits.map((b,i) => `<tr><td>${palette[i]}</td><td>${sign(task.signs[i])}</td></tr>`).join("");
    html("raw", job.pages.map((page,i) =>
      `<div><h3>Page ${i+1}</h3><pre>${escape(page)}</pre></div>`).join("") +
      `<div><h3>Full diagnostic audit</h3><table><tbody>${signs}</tbody></table>
        <p class="small muted">Only the signs shown in each decision were available at selection time.</p></div>`);
    inspect(task.predictions[I][0]);
  }

  function inspect(mask) {
    assert(data.menu.includes(mask),"Unknown action");
    inspected = mask;
    const outcome = result(mask);
    const report = outcome.report;
    const key = task.key;
    set("choice",label(mask));
    set("verdict", task.minimum.includes(mask) ? "Minimum" :
      task.passed.includes(mask) ? "Correct" : `${outcome.corrections} ${outcome.corrections===1 ? "edit" : "edits"}`);
    for (const b of document.querySelectorAll("[data-change]"))
      b.setAttribute("aria-pressed", String(Number(b.dataset.change) === inspected));
    const line = (name,a,b) => {
      const state = a === undefined || a === null ? "missing" : a !== b ? "changed" : "";
      return `<tr><td>${escape(name)}</td><td class="${state}">${escape(a ?? blank)}</td><td>${escape(b ?? blank)}</td></tr>`;
    };
    const actual = new Map(report.entries);
    const expected = new Map(key.entries);
    const keys = Array.from(new Set([...actual.keys(), ...expected.keys()])).sort();
    html("report",`<table aria-label="Recorded output and independent reference">
      <thead><tr><th>Field</th><th>Output</th><th>Expected</th></tr></thead><tbody>
      ${line("Operation",report.operation,key.operation)}
      ${line("Value",report.value,key.value)}
      ${keys.map(d => line(d,actual.get(d),expected.get(d))).join("")}
      </tbody></table>`);
  }

  try {
    const raw = Uint8Array.from(atob($("dataset").textContent), c => c.charCodeAt(0));
    const stream = new Blob([raw]).stream().pipeThrough(new DecompressionStream("gzip"));
    data = await new Response(stream).json();
    set("version", `v${data.version} · Offline`);
    options("planner",Object.entries(data.models).map(([k,m])=>[k,m.label]),"compact");
    options("subset",Object.entries(stageNames).map(([k,label])=>[k,label+" · "+
      data.order.filter(uid=>inPhase(k,data.jobs[uid].stage)).length]),"chronological");
    options("opponent",Object.entries(data.arms).filter(([key])=>key!==I),"random");
    for (const id of ["planner","subset","opponent"]) $(id).addEventListener("change",refresh);
    $("buckets").addEventListener("click",event=>{
      const b = event.target.closest("[data-group]");
      if (b) selectGroup(b.dataset.group);
    });
    for (const id of ["all","clear"]) $(id).addEventListener("click",()=>selectGroup("all"));
    $("task").addEventListener("change",()=>chooseTask($("task").selectedIndex));
    $("prev").addEventListener("click",()=>chooseTask($("task").selectedIndex-1));
    $("next").addEventListener("click",()=>chooseTask($("task").selectedIndex+1));
    $("search").addEventListener("input", find);
    $("details").addEventListener("click",event=>{
      const b = event.target.closest("[data-change]");
      if (b) inspect(Number(b.dataset.change));
    });
    $("guide").addEventListener("click",()=>$("help").showModal());
    $("close").addEventListener("click",()=>$("help").close());
    refresh();
    document.documentElement.dataset.ready = "true";
  } catch (error) {
    $("error").hidden = false;
    set("error","The evidence could not be read. Use a browser that supports gzip decompression or rebuild the file.");
    throw error;
  }
})();
