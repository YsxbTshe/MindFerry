// Category editor and read-only routing preview use the same draft.
let categoryPick = null;
const topicExamples = [
  {
    name: "电路题讲解",
    base: "study",
    include: "运放，虚短，虚断，基尔霍夫",
    exclude: "写代码，Python，论文，仿真脚本",
    description: "解释模拟电路原理，分析电路图，推导或计算电压、电流和增益。编写程序、论文实验交给其他分类。",
    yes: "请一步步分析这个反相放大器的增益。",
    no: "用 Python 写代码模拟运放输出。",
    short: "虚短是什么意思？",
    mid: "对比运放的虚短与虚断。",
    hard: "请严格推导运放闭环增益并分析误差来源。",
  },
  {
    name: "英文论文精读",
    base: "paper",
    include: "逐句精读，论文精读，逐段解读",
    exclude: "复现代码，消融实验，写脚本",
    description: "阅读英文科研文献，拆解长句，翻译术语并讲清作者的论证。排除实验设计和代码实现。",
    yes: "逐段解读这篇英文论文的引言，标出每段论点。",
    no: "为这篇论文写复现代码。",
  },
  {
    name: "深度学习原理",
    base: "ml",
    include: "反向传播，梯度消失，注意力机制",
    exclude: "写代码，PyTorch，复现实验，论文",
    description: "用直观例子或数学推导解释模型、优化和神经网络原理。排除写代码及科研实验。",
    yes: "解释训练时误差是怎样从输出层传回第一层的。",
    no: "用 PyTorch 实现注意力机制。",
  },
  {
    name: "程序排错",
    base: "code",
    include: "报错，Traceback，编译失败，异常堆栈",
    exclude: "翻译错误信息，仅翻译",
    description: "定位程序运行错误、编译失败的原因，并给出修改建议。排除只要求翻译提示的任务。",
    yes: "这段程序运行时为什么会异常退出？",
    no: "仅翻译错误信息，保留原格式。",
  },
];
const baseSeed = {
  daily: ["吃饭，做菜，穿搭，家务", "日常生活安排、饮食、出行或闲聊。"],
  ml: ["神经网络，深度学习，机器学习", "理解机器学习的概念、模型原理和训练方法。"],
  paper: ["文献综述，论文润色，消融实验", "文献分析、科研实验设计、论文写作及修改。"],
  code: ["编程，调试，写代码", "实现程序、处理错误、审查代码或设计软件。"],
  study: ["课件，复习，习题", "课程知识、学科作业、解题和备考。"],
  other: ["", ""],
};
const routeLabel = (r) => r.label || cats[r.cat] || (r.source === "优先规则" ? "优先关键词" : "");
const topicName = (key) => (cfg.categories || []).find((x) => x.key === key && x.enabled)?.name || cats[key];
function topicButton() {
  if ($("mode").value) categoryPick = null;
  $("topicButton").classList.toggle("active", !!categoryPick);
  $("topicButton").textContent = categoryPick ? "已选分类" : "指定分类";
  $("topicButton").title = categoryPick ? "仅用于下一次提问，可点击修改" : "选一个分类，按分配表回答";
  $("topicChip").hidden = !categoryPick;
  if (categoryPick)
    $("topicChip").textContent =
      "本次 · " + topicName(categoryPick.key) + " · " + (levels[categoryPick.level] || "自动判断难度") + " ×";
}
function selectOnce() {
  if (!cfg.default) return rules();
  if (multi) return tip("请先关闭分任务，每道题分别指定分类。");
  const choices = [
    ...(cfg.categories || []).filter((x) => x.enabled),
    ...Object.keys(cats)
      .filter((k) => !(cfg.disabledBase || []).includes(k))
      .map((k) => ({ key: k, name: cats[k], route: cfg.routes[k] })),
  ];
  show(
    "指定本次分类",
    `<p class="note">按选中分类的分配表回答。本次发送成功后自动恢复。选择具体难度可跳过分类模型。</p>
    <div class="two"><label class="field">分类<select id="pickedCat">${choices.map((x) => opt(x.key, x.name, categoryPick?.key)).join("")}</select></label>
    <label class="field">难度<select id="pickedLevel">${levels.map((name, i) => opt(i, name || "自动判断", categoryPick?.level || 0)).join("")}</select></label></div>
    <div id="pickSummary" class="pickSummary"></div>
    <p class="note">指定分类会跳过优先关键词、匹配词和排除词。如果已在右上角指定模型，应用分类后将改回自动分流。</p>`,
    '<button class="link" id="unpick">恢复自动分类</button><div class="row"><button class="alt" onclick="rules(1)">管理分类</button><button class="btn" id="usePick">应用到本次</button></div>',
  );
  const refresh = () => {
    let item = choices.find((x) => x.key === $("pickedCat").value);
    $("pickSummary").innerHTML = item.route
      .map(
        (id, i) =>
          `<div class="${Number($("pickedLevel").value) === i + 1 ? "chosenCell" : ""}">${levels[i + 1]}<b>${esc(cfg.models[id || cfg.default]?.name || "待设置")}</b></div>`,
      )
      .join("");
  };
  $("pickedCat").onchange = $("pickedLevel").onchange = refresh;
  refresh();
  $("unpick").onclick = () => {
    categoryPick = null;
    closeUI();
    render();
    hint();
  };
  $("usePick").onclick = () => {
    categoryPick = { key: $("pickedCat").value, level: Number($("pickedLevel").value) };
    $("mode").value = "";
    closeUI();
    render();
    hint();
    $("query").focus();
  };
}

function rules(initial = 0) {
  const rows = structuredClone(cfg.categories || []);
  const disabled = cfg.disabledBase || [];
  let editing = -1,
    tab = -1,
    dirty = false,
    working = false,
    activePreview = null;
  const desc = (t) => `<p class="note">${esc(t)}</p>`;
  const baseGrid = Object.keys(cats)
    .map(
      (k) => `<div class="baseRow">
    <label title="${k === "other" ? "未匹配时使用这一行" : "取消勾选后，这类问题将使用其他问题的分配"}"><input type="checkbox" id="use_${k}"${checked(!disabled.includes(k))}${k === "other" ? " disabled" : ""}>${cats[k]}</label>
    ${cfg.routes[k].map((id, i) => `<select id="${k}${i}" aria-label="${cats[k]} · ${levels[i + 1]}">${opts(id, "跟随默认")}</select>`).join("")}
    ${k === "other" ? "<span></span>" : `<button class="link" data-clone="${k}" title="复制模型分配，按自己的标准新建分类">复制</button>`}
    </div>`,
    )
    .join("");
  show(
    "分流设置",
    `<div class="routesPanel">
    <div class="flowTabs" id="flowTabs">
      <button data-tab="0">分配表</button><button data-tab="1">自定义分类 <span id="catCount"></span></button>
      <button data-tab="2">试分问题</button><button data-tab="3">${icon("book")} 设置教程</button>
    </div>
    <section id="flow0">
      <div class="two"><label class="field">分类方式<select id="judge">${judgeOpts()}</select></label>
      <label class="field">默认回答模型<select id="fallback">${opts(cfg.default, "请选择回答模型", true)}</select></label></div>
      <div class="guide">
      <div class="between"><label><input id="confirm" type="checkbox"${checked(cfg.confirm)}> 回答前确认</label>
      <label><input id="autoRecover" type="checkbox"${checked(cfg.autoRecover !== false)}> 自动分流遇到异常时继续</label></div>
      <p class="small">不勾选「回答前确认」时，普通文字问题直接发送。开启异常接替后，分类失败时按本地规则分配，目标未就绪时可用已设置的备用模型。项目和协作等任务在原对话等待核对。</p></div>
      <div class="between sectionTitle"><h3>按类型和难度分配</h3><button class="link" id="firstAdd">＋ 新建分类</button></div>
      <div class="baseRow headings"><b>启用分类</b><b>简单</b><b>中等</b><b>困难</b><span></span></div>
      <div id="assignedCustom"></div>${baseGrid}
      <p class="small">取消勾选后，相应的内置题型使用「其他问题」。点「复制」可沿用这一行的分配，另写分类标准。</p>
      <details class="guide" id="advancedRules"><summary>优先关键词与对话选项</summary>
        <div class="between"><h3>优先关键词</h3><button class="link" id="newFastRule">＋ 添加规则</button></div>
        <p class="small">多个词用逗号分开。按从上到下顺序匹配，首个命中词直接指定模型，跳过所有自动分类和难度判断。</p>
        <div id="custom"></div>
        <div class="between" style="margin-top:14px">
        <label>带入同一模型历史 <select style="width:90px" id="context">${[0, 1, 2, 4].map((n) => opt(n, n + " 轮", cfg.context)).join("")}</select></label></div>
      </details>
      ${desc("模型分类时会发送问题开头、文件名、技能名、上轮类型，以及参与语义判断的分类名称、说明和示例。请选择可信的分类服务。Muse 使用独立分类旁聊。")}
    </section>
    <section id="flow1"><div id="categoryPane"></div></section>
    <section id="flow2">
      <div class="between sectionTitle"><h3>提前看这道题交给谁</h3><span class="small">按当前草稿试分，不调用回答模型</span></div>
      <label class="field">测试问题<textarea id="testQ" rows="3" maxlength="1600" placeholder="例如，请严格推导运放闭环增益并分析误差来源。"></textarea></label>
      <div id="exampleCases" class="caseRow"></div>
      <div class="row testActions"><button id="runLocal" class="btn">本地试分</button><button id="runJudge" class="alt">按实际设置试分</button><button id="cancelJudge" class="trialStop" hidden title="停止本次试分，保留草稿">停止试分 <kbd>Esc</kbd></button></div>
      <p class="note" id="realNotice"></p>
      <div id="testResult" role="status"></div>

    </section>
    <section id="flow3"><div class="between sectionTitle"><h3>跟着做一个「电路题讲解」分类</h3><button class="alt" id="learnByDoing">载入示例</button></div><div id="manualContent"></div></section>
    </div>`,
    '<button class="link" id="flowBack">关闭</button><div class="row"><span class="small" id="dirtyStatus"></span><button class="alt" id="flowNext">试分问题</button><button class="btn" id="saveRoute">保存设置</button></div>',
  );
  $("manualContent").appendChild($("categoryGuide").content.cloneNode(true));
  const panel = $("flowTabs").parentElement;
  function changed() {
    dirty = true;
    $("dirtyStatus").textContent = "有未保存的修改";
    $("testResult").replaceChildren();
  }
  panel.addEventListener("input", (e) => {
    if (e.target.id === "testQ") {
      stopPreview(false);
      $("testResult").replaceChildren();
    } else changed();
  });
  function closeRouter() {
    if (working) return tip("正在处理，请稍候。");
    if (!dirty || confirm("放弃这次尚未保存的分流修改？")) {
      stopPreview(false);
      closeUI();
    }
  }
  modal.querySelector(".head button").onclick = $("flowBack").onclick = closeRouter;
  modal.oncancel = (e) => {
    e.preventDefault();
    if (activePreview) {
      stopPreview();
      return;
    }
    closeRouter();
  };
  const getBase = (k) => [0, 1, 2].map((i) => $(k + i).value);
  function draft() {
    return {
      default: $("fallback").value,
      judge: $("judge").value,
      confirm: $("confirm").checked,
      autoRecover: $("autoRecover").checked,
      context: Number($("context").value),
      routes: Object.fromEntries(Object.keys(cats).map((k) => [k, getBase(k)])),
      disabledBase: Object.keys(cats).filter((k) => !$("use_" + k).checked),
      extras: [...$("custom").querySelectorAll(".rule")].map((e) => ({
        words: e.querySelector("input").value.trim(),
        id: e.querySelector("select").value,
      })),
      categories: rows,
    };
  }
  function addFast(x = {}) {
    const el = document.createElement("div");
    el.className = "row rule";
    el.innerHTML = `<input aria-label="优先关键词" placeholder="如 会议纪要，周报" value="${esc(x.words)}"><select aria-label="直接回答模型">${opts(x.id, "选择模型")}</select><button aria-label="删除关键词规则">${icon("x")}</button>`;
    el.querySelector("button").onclick = () => {
      el.remove();
      changed();
    };
    $("custom").appendChild(el);
  }
  cfg.extras.forEach((x) => addFast(x));
  $("newFastRule").onclick = () => {
    addFast();
    changed();
  };
  const accountName = (id) => (id ? cfg.models[id]?.name || "模型已移除" : "跟随默认");
  function edit(i) {
    editing = i;
    go(1);
  }
  function create(data = {}) {
    if (rows.length >= 24) return tip("最多可设置 24 个自定义分类。");
    const x = {
      name: "",
      description: "",
      include: "",
      exclude: "",
      yes: "",
      no: "",
      enabled: true,
      route: ["", "", ""],
      ...structuredClone(data),
    };
    if (x.base) x.route = getBase(x.base);
    delete x.base;
    delete x.key;
    if (x.name) {
      const original = x.name;
      let n = 2;
      while (rows.some((y) => y.name === x.name)) x.name = original.slice(0, 26) + " " + n++;
    }
    rows.push(x);
    changed();
    edit(rows.length - 1);
    $("catName").focus();
  }
  $("learnByDoing").onclick = () => create(topicExamples[0]);
  $("firstAdd").onclick = () => create();
  panel.querySelectorAll("[data-clone]").forEach(
    (btn) =>
      (btn.onclick = () => {
        const base = btn.dataset.clone;
        create({ name: cats[base] + "细分", base, include: baseSeed[base][0], description: baseSeed[base][1] });
      }),
  );
  function summarize() {
    $("catCount").textContent = rows.length || "";
    $("assignedCustom").innerHTML = rows
      .map(
        (r, i) => `<div class="baseRow customSum ${r.enabled ? "" : "pausedCat"}">
      <button class="link cut" data-edit="${i}" title="${esc(r.name)}">${esc(r.name || "未命名")}</button>
      ${r.route.map((id) => `<span class="cut" title="${esc(accountName(id))}">${esc(accountName(id))}</span>`).join("")}
      <button data-edit="${i}" class="link">${r.enabled ? "编辑" : "停用"}</button></div>`,
      )
      .join("");
    $("assignedCustom")
      .querySelectorAll("button")
      .forEach((b) => (b.onclick = () => edit(Number(b.dataset.edit))));
  }

  function categoryList() {
    const box = $("categoryPane");
    box.innerHTML = `<div class="between sectionTitle"><h3>让专门的模型回答一类问题</h3>
      <button class="btn" id="blankCat">＋ 新建分类</button></div>
      <p class="note">匹配词命中多类时优先使用上方分类。没有匹配词命中时，分类模型再按说明和示例判断。</p>
      <div id="savedCats">${rows
        .map(
          (x, i) => `<div class="customCard">
        <div class="categoryRank">${i + 1}</div><button data-op="edit" data-i="${i}" class="grow cardText">
          <b>${esc(x.name || "未命名分类")}</b>
          <span>${esc(x.description || x.include || "等待填写分类标准")}</span>
          <small>${esc(new Set(x.route).size === 1 ? "全部难度 · " + accountName(x.route[0]) : x.route.map((v, j) => levels[j + 1] + " → " + accountName(v)).join("　"))}</small></button>
        <div class="row categoryActions">
          <label><input data-i="${i}" type="checkbox"${checked(x.enabled)}>${x.enabled ? "启用" : "停用"}</label>
          <button data-op="up" data-i="${i}" title="提高优先级" ${i ? "" : "disabled"}>↑</button><button data-op="down" data-i="${i}" title="降低优先级" ${i === rows.length - 1 ? "disabled" : ""}>↓</button>
          <button data-op="edit" data-i="${i}" class="link">编辑</button><button data-op="copy" data-i="${i}">复制</button><button data-op="remove" aria-label="删除分类" title="删除" data-i="${i}">${icon("trash")}</button></div></div>`,
        )
        .join("")}</div>
      <div class="between sectionTitle"><h3>从一个例子开始</h3><button id="howTo" class="link">查看详细教程 →</button></div>
      <p class="small">示例会沿用对应内置分类的模型分配。你可以修改全部内容，保存后才会生效。</p>
      <div class="starterGrid">${topicExamples.map((t, i) => `<button class="starter" data-template="${i}"><span>${esc(t.name)}<small>沿用${cats[t.base]}的分配</small></span><span>＋</span></button>`).join("")}</div>`;
    $("howTo").onclick = () => go(3);
    $("blankCat").onclick = () => create();
    box
      .querySelectorAll("[data-template]")
      .forEach((b) => (b.onclick = () => create(topicExamples[Number(b.dataset.template)])));
    box.querySelectorAll("input").forEach(
      (b) =>
        (b.onchange = () => {
          rows[Number(b.dataset.i)].enabled = b.checked;
          changed();
          categoryList();
          summarize();
        }),
    );
    box.querySelectorAll("[data-op]").forEach(
      (b) =>
        (b.onclick = () => {
          const i = Number(b.dataset.i),
            op = b.dataset.op;
          if (op === "edit") return edit(i);
          if (op === "copy") return create({ ...rows[i], name: rows[i].name.slice(0, 26) + " 副本" });
          if (op === "remove") {
            if (!confirm("从分流设置删除「" + (rows[i].name || "未命名分类") + "」？保存后生效。已有历史会保留。"))
              return;
            rows.splice(i, 1);
          } else {
            const target = i + (op === "up" ? -1 : 1);
            if (target < 0 || target >= rows.length) return;
            [rows[i], rows[target]] = [rows[target], rows[i]];
          }
          changed();
          categoryList();
          summarize();
        }),
    );
  }

  function categoryEditor() {
    const r = rows[editing];
    const field = (key, title, example, max, id = "", area = false) =>
      `<label class="field">${title}${area ? `<textarea rows="2" data-attr="${key}" maxlength="${max}" placeholder="${esc(example)}">${esc(r[key])}</textarea>` : `<input ${id ? 'id="' + id + '"' : ""} data-attr="${key}" maxlength="${max}" placeholder="${esc(example)}" value="${esc(r[key])}">`}</label>`;
    const box = $("categoryPane");
    box.innerHTML = `<div class="between editorTop"><button class="link" id="backCat">‹ 全部分类</button>
      <label><input id="enableCat" type="checkbox"${checked(r.enabled)}> 启用这个分类</label></div>
      ${field("name", "分类名称", "例如，电路题讲解", 32, "catName")}
      <div class="two">
        ${field("include", "匹配词 · 任一命中即可", "运放，虚短，基尔霍夫", 200)}
        ${field("exclude", "排除词 · 优先于本类匹配词", "Python，写代码，论文", 200)}
      </div>
      <div class="between sectionTitle"><h3>交给谁回答</h3><button class="link" id="sameAsFirst">三档都用简单档模型</button></div>
      <div class="modelRow">${r.route.map((v, i) => `<label class="field">${levels[i + 1]}<select data-level="${i}" aria-label="${levels[i + 1]}问题的回答模型">${opts(v, "跟随默认", true)}</select></label>`).join("")}</div>
      ${field("description", "分类说明 · 让分类模型理解不同说法", "例如，解释电路工作原理，分析电路图或求解电压、电流。编写仿真程序交给其他分类。", 240, "", true)}
      <p class="note">匹配词和说明至少填一项。逗号分隔，英文忽略大小写。排除词会让这类问题继续匹配其他分类。</p>
      <details class="guide"><summary>补充正例和反例（可选）</summary>
        <div class="two">
        ${field("yes", "正例 · 应归到这里", "为什么反相放大器的输出是负的？", 160, "", true)}
        ${field("no", "反例 · 应交给其他分类", "写一个程序画出放大器响应曲线。", 160, "", true)}
        </div>
        <p class="small">例子辅助模型理解分类说明。需要严格排除时请填写排除词。请勿填写隐私或密钥。</p>
      </details>
      <p id="editorAdvice" class="small"></p>`;
    function advice() {
      let hints = [];
      if (!$("judge").value && r.description) hints.push("当前仅用本地规则，自动匹配依靠匹配词。");
      if (!r.description && (r.yes || r.no)) hints.push("写上分类说明后，正反例才会参与模型判断。");
      const terms = (t) =>
        t
          .toLowerCase()
          .split(/[,，、;；\n]/)
          .map((w) => w.trim())
          .filter(Boolean);
      const overlap = terms(r.include).filter((w) => terms(r.exclude).some((v) => w.includes(v)));
      if (overlap.length) hints.push("「" + overlap.join("、") + "」也会命中排除词，请检查。");
      const dup = rows
        .slice(0, editing)
        .find((t) => t.enabled && terms(t.include).some((v) => terms(r.include).some((w) => w.includes(v))));
      if (dup) hints.push("前面的「" + dup.name + "」也能匹配部分词。可回到全部分类调整顺序。");
      const same = new Set(r.route.map((id) => id || $("fallback").value)).size === 1;
      hints.push(
        same ? "三档使用同一个模型。命中匹配词时可以省去分类调用。" : "选择「试分问题」可在保存前检查各档分配。",
      );
      $("editorAdvice").textContent = hints.join(" ");
    }
    box.querySelectorAll("[data-attr]").forEach(
      (e) =>
        (e.oninput = () => {
          r[e.dataset.attr] = e.value;
          advice();
        }),
    );
    box.querySelectorAll("[data-level]").forEach((e) => {
      if (r.route[e.dataset.level] && !cfg.models[r.route[e.dataset.level]]?.ready) {
        e.innerHTML = opts(r.route[e.dataset.level], "跟随默认");
      }
      e.onchange = () => {
        r.route[e.dataset.level] = e.value;
        changed();
        advice();
      };
    });
    $("sameAsFirst").onclick = () => {
      r.route.fill(r.route[0]);
      box.querySelectorAll("[data-level]").forEach((e) => {
        e.value = r.route[0];
      });
      changed();
      advice();
    };
    $("enableCat").onchange = () => {
      r.enabled = $("enableCat").checked;
      changed();
    };
    $("backCat").onclick = () => edit(-1);
    advice();
  }
  function tryCases() {
    const r = rows[editing] || rows.find((x) => x.enabled) || topicExamples[0];
    const ex = topicExamples.find((e) => e.name === r.name);
    const values = [
      ["简单", ex?.short],
      ["中等", ex?.mid],
      ["困难", ex?.hard],
      ["正例", r.yes],
      ["反例", r.no],
    ].filter((a) => !!a[1]);
    $("exampleCases").innerHTML = values
      .map(
        ([name], i) =>
          `<button class="alt" data-case="${i}">${name.endsWith("例") ? name : name + "示例"}</button>`,
      )
      .join("");
    $("exampleCases")
      .querySelectorAll("button")
      .forEach(
        (b) =>
          (b.onclick = () => {
            stopPreview(false);
            $("testQ").value = values[Number(b.dataset.case)][1];
            $("testResult").replaceChildren();
            $("testQ").focus();
          }),
      );
    const m = cfg.models[$("judge").value];
    $("runJudge").disabled = !m;
    $("realNotice").textContent = m
      ? "本地试分不联网。按实际设置试分最多调用一次「" +
        m.name +
        "」，可能发送测试问题和分类说明、示例并消耗额度。"
      : "本地试分按匹配词和估计难度分配。仅靠语义的分类需要先指定分类模型。";
  }
  function waitForUI(state) {
    working = state;
    for (const el of modal.querySelectorAll("button,input,textarea,select")) {
      if (state) {
        el.dataset.lockedBefore = el.disabled ? "1" : "0";
        el.disabled = true;
      } else if (el.dataset.lockedBefore !== undefined) {
        el.disabled = el.dataset.lockedBefore === "1";
        delete el.dataset.lockedBefore;
      }
    }
    $("dirtyStatus").textContent = working ? "处理中…" : dirty ? "有未保存的修改" : "";
  }
  // The modal can be closed or reused while a native call is still returning.
  // Retain this pane, never look up an old result by a global ID after awaiting.
  const trialResult = $("testResult");
  const runJudge = $("runJudge"),
    runLocal = $("runLocal"),
    stopButton = $("cancelJudge");
  function current(job) {
    return activePreview === job && panel.isConnected;
  }
  function finishPreview(job) {
    if (activePreview !== job) return;
    activePreview = null;
    clearTimeout(job.timer);
    stopButton.hidden = true;
    runJudge.hidden = false;
    runLocal.disabled = false;
    trialResult.removeAttribute("aria-busy");
  }
  function stopPreview(notify = true) {
    const job = activePreview;
    if (!job) return;
    finishPreview(job);
    if (job.ticket) api.cancel_preview(job.ticket).catch(() => {});
    if (notify) {
      trialResult.textContent =
        "试分已停止，问题和设置草稿已保留。" + (job.real ? "已提交的请求可能仍由服务商处理或计费。" : "");
    }
  }
  modal.stopTrial = () => stopPreview(false);
  function showProgress(job, status) {
    const wait = status.waiting;
    const phase = wait?.until ? wait.reason + "，" + dateLabel(wait.until) + " 自动复查" : status.phase;
    const duration = wait?.until ? "等待额度恢复" : status.elapsed + " 秒";
    trialResult.innerHTML = `<div class="trialProgress"><strong><span class="spin"></span>${esc(phase)}</strong><span>${esc(duration)}</span></div>
      ${job.estimate ? `<div class="preliminary">本地预估　${esc(job.estimate)}</div>` : ""}
      <div class="small">${esc(job.name)} · ${wait?.until ? "可随时停止等待" : "限时 60 秒，等待额度的时间另计"}。改题或切换页面会停止试分。</div>`;
  }
  async function pollPreview(job) {
    if (!current(job)) return;
    try {
      const status = await api.preview_status(job.ticket);
      if (!current(job)) return;
      if (status.state === "running") {
        showProgress(job, status);
        job.timer = setTimeout(() => pollPreview(job), 500);
        return;
      }
      if (status.state === "done") return displayDecision(job, status.result);
      finishPreview(job);
      trialResult.textContent =
        status.error ||
        (status.state === "timeout"
          ? "试分超过 " +
            status.timeout +
            " 秒，已自动停止。可以重试或选择本地试分。" +
            (status.sent ? "已发出的请求仍可能计费。" : "")
          : "本次试分已停止。");
    } catch {
      if (!current(job)) return;
      stopPreview(false);
      trialResult.textContent = "无法读取试分进度，请重试或使用本地试分。";
    }
  }
  async function previewRule(real) {
    const q = $("testQ").value.trim();
    if (!q) return tip("请先输入一道测试题，或点示例填入。");
    if (working) return;
    stopPreview(false);
    const data = draft();
    const job = { data, real, name: cfg.models[data.judge]?.name || "分类模型" };
    activePreview = job;
    trialResult.setAttribute("aria-busy", "true");
    runJudge.hidden = real;
    runLocal.disabled = !real;
    stopButton.hidden = !real;
    try {
      if (!real) {
        trialResult.textContent = "正在本地试分…";
        const d = await api.preview_route(data, q, false);
        if (current(job)) displayDecision(job, d);
        return;
      }
      showProgress(job, { phase: "正在准备试分", elapsed: 0 });
      const estimate = await api.preview_route(data, q, false);
      if (!current(job)) return;
      if (estimate.error) return displayDecision(job, estimate);
      job.estimate = [routeLabel(estimate), levels[estimate.level], estimate.model].filter(Boolean).join(" → ");
      showProgress(job, { phase: "正在准备试分", elapsed: 0 });
      const started = await api.start_preview(data, q);
      if (!current(job)) {
        if (started.ticket) api.cancel_preview(started.ticket).catch(() => {});
        return;
      }
      if (!started.ticket) {
        finishPreview(job);
        trialResult.textContent = started.error || "无法启动试分，请重试。";
        return;
      }
      job.ticket = started.ticket;
      await pollPreview(job);
    } catch {
      if (!current(job)) return;
      stopPreview(false);
      trialResult.textContent = "试分未完成，请检查模型和设置。";
    }
  }
  function displayDecision(job, d) {
    const data = job.data,
      result = trialResult;
    try {
      if (d.error) {
        result.textContent = d.error;
        return;
      }
      const custom = rows.find((x) => x.name.trim() === d.label);
      const route = custom?.route || data.routes[d.cat];
      result.innerHTML = `<div class="small">${d.failed ? "分类服务异常 · 本地预估" : d.usedJudge ? "分类模型返回的结果" : job.real ? "按实际设置试分 · 规则直接匹配" : "本地试分结果"}</div><div class="testLine"><b>${esc(routeLabel(d))}</b><span>→</span><b>${levels[d.level] || "跳过难度判断"}</b><span>→</span><b>${esc(d.model)}</b></div>
        <p>${esc(d.why)} · ${esc(d.source)}${d.followDefault ? " · 跟随默认" : ""}</p>
        ${d.failed ? '<p class="red">分类服务异常，已按本地规则估计。是否自动继续取决于分配表中的确认和异常接替设置。</p>' : ""}
        ${!d.id ? '<p class="red">先在「分配表」选择默认回答模型，再保存设置。</p>' : !d.ready ? '<p class="red">此回答模型尚未准备好，请先检查模型管理。</p>' : ""}
        ${route ? '<div class="pickSummary">' + route.map((id, i) => `<div class="${d.level === i + 1 ? "chosenCell" : ""}">${levels[i + 1]}<b>${esc(accountName(id || data.default))}</b></div>`).join("") + "</div>" : ""}
        ${d.notes.map((t) => `<div class="small">${esc(t)}</div>`).join("")}
        <div class="small">${d.usedJudge ? "已请求分类模型" : "未调用任何模型"} · 未请求回答 · 未生成聊天记录</div>`;
      result.scrollIntoView({ block: "nearest" });
    } catch {
      result.textContent = "试分未完成，请检查模型和设置。";
    } finally {
      finishPreview(job);
    }
  }
  runJudge.onclick = () => previewRule(true);
  runLocal.onclick = () => previewRule(false);
  stopButton.onclick = () => stopPreview();
  function go(index) {
    if (working) return;
    if (index !== 2) stopPreview();
    tab = index;
    panel.querySelectorAll(".flowTabs button").forEach((b) => {
      const on = Number(b.dataset.tab) === index;
      b.classList.toggle("active", on);
      b.setAttribute("aria-pressed", String(on));
    });
    for (let j = 0; j < 4; j++) $("flow" + j).hidden = j !== index;
    if (index === 1) {
      if (editing === -1) categoryList();
      else categoryEditor();
    }
    if (index === 2) tryCases();
    $("flowNext").textContent = index === 2 || index === 3 ? "编辑分类" : "试分问题";
    summarize();
    modal.querySelector(".content").scrollTop = 0;
  }
  for (const btn of $("flowTabs").children) btn.onclick = () => go(Number(btn.dataset.tab));
  $("flowNext").onclick = () => go(tab === 2 || tab === 3 ? 1 : 2);
  $("saveRoute").onclick = async () => {
    if (working) return;
    stopPreview();
    const d = draft();
    if (!d.default || d.judge === "unset") {
      go(0);
      return tip("请先选择分类方式和默认回答模型。");
    }
    if (d.extras.some((x) => !x.id || !x.words)) {
      go(0);
      $("advancedRules").open = true;
      return tip("请补全优先关键词，或移除空行。");
    }
    const names = new Set([...Object.values(cats), "日常", "代码", "其他", "学科"]);
    for (let i = 0; i < rows.length; i++) {
      const x = rows[i],
        n = x.name.trim().toLowerCase();
      if (!n || names.has(n) || (!x.description.trim() && !x.include.replace(/[\s,，;；、]/g, ""))) {
        edit(i);
        tip(!n || names.has(n) ? "请输入不重复的分类名。" : "匹配词和分类说明至少填一项。");
        return;
      }
      names.add(n);
    }
    if (
      !d.judge &&
      rows.some((x) => x.enabled && !x.include.trim()) &&
      !confirm("仅用本地规则时，没有匹配词的分类只能手动指定。仍要保存吗？")
    )
      return;
    waitForUI(true);
    try {
      const r = await api.rules(d);
      if (r.error) {
        tip(r.error);
        return;
      }
      cfg = r;
      categoryPick = null;
      closeUI();
      $("mode").value = "";
      update();
      tip("分流设置已保存 · " + rows.filter((x) => x.enabled).length + " 个自定义分类已启用");
    } catch {
      tip("保存未完成，草稿仍保留在窗口中。");
    } finally {
      if ($("dirtyStatus")) waitForUI(false);
    }
  };
  go(initial);
}
