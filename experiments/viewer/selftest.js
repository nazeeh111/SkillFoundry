    let checks = 0;
    const test = (ok, label) => {checks++; if (!ok) throw new Error(label);};
    function update(id,value) {
      $(id).value=value;
      $(id).dispatchEvent(new Event(id==="search"?"input":"change",{bubbles:true}));
    }
    test(rows.length===110 && matches.length===110,"dated roster");
    test(task.group==="own" || task.group==="other","unfavorable and favorable disagreements accessible");
    for (const key of ["own","other","neither","both"]) {
      document.querySelector('[data-group="'+key+'"]').click();
      test(matches.length>0 && matches.every(t=>t.group===key),key+" selection");
    }
    $("next").click();
    test($("task").selectedIndex===1,"next");
    $("prev").click();
    test($("task").selectedIndex===0,"previous");
    update("search","nonesuch-absent-input");
    test(!task && !$("empty").hidden && $("task").disabled && $("next").disabled,"empty view");
    $("clear").click();
    test(Boolean(task) && $("empty").hidden,"clear");
    update("search","Seattle");
    test(matches.length===86,"Seattle count");
    $("all").click();
    for(const cell of $("matrix").querySelectorAll("button")){
      cell.click();
      test(inspected===Number(cell.dataset.change),"wrong cell");
      test(cell.getAttribute("aria-pressed")==="true","trial focus");
      test($("report").textContent.includes(result(inspected).report.value ?? "—"),"report value");
    }
    for(const key of Object.keys(data.arms)){
      if (key===I) continue;
      update("opponent",key);
      test(opponent===key && rows.length===110,"control "+key);
    }
    update("opponent","random");
    for (const [slug,n] of Object.entries({"compact":65,"qwen":21,"qwen-first":46,"qwen-words":91})) {
      update("planner",slug);
      update("subset","chronological");
      test(rows.filter(r=>r.ok(I)).length===n,"accuracy "+slug);
      test($("plot").textContent.includes(n+" / 110"),"display "+slug);
      for (const [stage,count] of Object.entries({recovery:24,reuse:24,retention:14,hard:48,independent:20})){
        update("subset",stage);
        test(rows.length===count && rows.every(r=>r.stage===stage),"stage "+stage);
        test($("matrix").querySelectorAll("button").length===16,"matrix");
      }
    }
    $("guide").click();
    test($("help").open,"help");
    $("close").click();
    test(!$("help").open,"close");
    update("planner","compact");update("subset","chronological");
    test(document.documentElement.scrollWidth<=innerWidth+1,"horizontal scroll");
    const txt="Viewer checks passed: "+checks;
    document.querySelector(".brand").textContent=checks+" checks passed";
    console.log(txt);
