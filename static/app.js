import {$, icon, escapeHTML, names, labelMonth, render, table} from "./view.js";

for (const el of document.querySelectorAll("[data-icon]"))
  el.insertAdjacentHTML("afterbegin", icon(el.dataset.icon));

const datasets = Object.fromEntries(Object.keys(names).map(kind=>[kind,{kind,history:[]}]));
let active = "spend";
let model = "";
let useModel = false;
let busy = false;

function button(text, glyph, onClick, className="") {
  const item = document.createElement("button");
  item.className = className;
  if (glyph) item.innerHTML = icon(glyph);
  const span = document.createElement("span");
  span.textContent = text;
  item.append(span);
  item.title = text;
  item.onclick = onClick;
  return item;
}

function closeNav() {
  document.body.classList.remove("open");
}
$("open-nav").onclick = () => {
  document.body.classList.remove("collapsed");
  document.body.classList.add("open");
};
$("hide-nav").onclick = () => {
  closeNav();
  if (matchMedia("(min-width:901px)").matches) document.body.classList.add("collapsed");
};
$("shade").onclick = closeNav;
document.addEventListener("keydown", e=>{ if (e.key==="Escape") closeNav(); });

function modal(title, html) {
  closeNav();
  $("modal").querySelector("h2").textContent = title;
  $("dialog-body").innerHTML = html;
  $("modal").showModal();
}
$("modal").querySelector("button").onclick = ()=>$("modal").close();
$("print").onclick = ()=>window.print();
$("help").onclick = ()=>modal("使用说明", `
  <h4>从一张表开始</h4><p>左侧三份示例是模拟数据。导入自己的 CSV 或 Excel 后，系统会根据表头识别类型。“本月”指顶部所选月份，默认取表格中最新的月份。</p>
  <h4>按月追问</h4><p>例如“只看餐饮”“上个月呢？”“哪天花得最多？”。历史问题会保留当时的条件。点击问题旁的重置按钮可回到默认分析。</p>
  <h4>统计口径</h4><p>环比使用上个自然月的相同筛选条件。平均配速按总用时除以总距离计算。累计图在无记录日沿用前一天的总量。示例 API 数据按模型和日期汇总。</p>
  <h4>导出</h4><p>点击“导出报告”，在打印窗口选择“另存为 PDF”。</p>`);
$("settings").onclick = () => {
  modal("分析设置", `
    <label class="option"><input type="radio" name="mode" value="local" ${!useModel?"checked":""}>本地规则</label>
    <p>用内置规则识别问题，在本机统计。表格和提问记录只在当前页面会话中使用。</p>
    <label class="option"><input type="radio" name="mode" value="model" ${useModel?"checked":""} ${!model?"disabled":""}>模型规划 ${escapeHTML(model)}</label>
    <p>${model ? "模型将收到本次问题、可选分组、月份、指标和上次的查询条件。明细计算留在本地。":"启动服务时配置 AGENT_MODEL 和 AGENT_BASE_URL 即可启用。"} </p>
    <button id="apply" class="primary">完成</button>`);
  $("apply").onclick = ()=>{
    useModel = document.querySelector('input[name="mode"]:checked').value==="model";
    $("mode").textContent = useModel ? "模型规划":"本地规则";
    $("modal").close();
  };
};
$("upload").onclick = ()=>{
  modal("导入个人数据", `
    <label class="drop" id="drop">${icon("FileSpreadsheet")}<strong>选择文件或拖放到此处</strong>
      <small>CSV 或 XLSX，最大 5 MB，最多 20,000 行</small>
      <input type="file" id="file" accept=".xlsx,.csv"></label>
    <p id="notice">只读取第一张工作表。上传后将替换本页上一次导入的表格。</p>
    <h4>下载示例表格</h4>
    ${[["spend","日期、类别、支出（元）"],["run","日期、运动类型、距离（公里）、时长（分钟）"],["api","日期、模型、费用（元）、Token 数"]].map(([kind,cols])=>
      `<a class="example" href="/examples/${kind}.csv" download>${icon(names[kind].icon)}<span>${names[kind].label}<small>${cols}</small></span>${icon("Download")}</a>`).join("")}`);
  const importFile = async file=>{
    if (!file || busy) return;
    if (file.size > 5*1024*1024) {
      $("notice").textContent = "文件超过 5 MB，请拆分后重试。";
      return;
    }
    $("notice").textContent = "正在读取表格…";
    const ok = await analyze("personal", "", null, file);
    if (ok) $("modal").close();
    else {
      $("notice").textContent = $("message").textContent;
      $("file").value = "";
    }
  };
  $("file").onchange = e=>importFile(e.target.files[0]);
  $("drop").ondragover = e=>e.preventDefault();
  $("drop").ondrop = e=>{e.preventDefault(); importFile(e.dataTransfer.files[0]);};
};

function sidebar() {
  $("datasets").replaceChildren();
  $("personal").replaceChildren();
  for (const [key,item] of Object.entries(datasets)) {
    const name = item.file?.name ?? names[item.kind].label;
    const el = button(name,names[item.kind].icon,()=>{
      if (busy) return;
      closeNav();
      if (item.last) show(key,item.last);
      else analyze(key);
    }, key===active ? "selected":"");
    $(item.file?"personal":"datasets").append(el);
  }
  const items = datasets[active].history;
  $("history").replaceChildren();
  $("clear").hidden = !items.length;
  if (!items.length) $("history").innerHTML = '<small>暂无提问记录</small>';
  for (const entry of items) {
    $("history").append(button(entry.title,"MessageSquareText",()=>{
      if (!busy) show(active,entry);
      closeNav();
    }));
  }
}
$("clear").onclick = () => {
  datasets[active].history = [];
  sidebar();
};

function suggestions(data) {
  const {kind,groups,plan} = data;
  const filtered = plan.include.length || plan.exclude.length;
  const other = filtered ? "恢复全部分类" : null;
  const prompts = {
    spend:[other || (groups.includes("房租") ? "去掉房租，和上个月比呢？":"哪个类别变化最大？"),
           "哪天花得最多？", "只看"+(groups.includes("餐饮")?"餐饮":groups[0])],
    run:[other || "哪天跑得最快？", "按配速看呢？","这个月跑了多少公里？"],
    api:[other || "哪个模型涨得最多？", "只看 "+(groups.includes("GPT")?"GPT":groups[0])+" 的 Token 用量", "哪天费用最高？"]
  }[kind];
  $("suggestions").replaceChildren(...prompts.map(q=>button(q,"ArrowUpRight",()=>analyze(active,q,plan))));
  $("question").placeholder = "继续提问，例如「"+prompts[0]+"」";
}

function show(key,entry) {
  active = key;
  const item = datasets[key];
  item.last = entry;
  const {data,title} = entry;
  $("source").textContent = item.file?.name ?? names[data.kind].label;
  $("tag").textContent = item.file?"个人":"模拟数据";
  $("month").replaceChildren(...data.months.map(month=>
    new Option(month.slice(0,4)+" 年 "+labelMonth(month),month,false,month===data.plan.month)));
  $("print").disabled = !data.current.count;
  sidebar();
  render(data,title);
  $("reset").onclick = ()=>analyze(active);
  if ($("all")) $("all").onclick = ()=>modal("分组对比",table(data));
  suggestions(data);
  $("message").textContent = data.mode.startsWith("模型请求")?data.mode:"";
  $("question").value = "";
}

async function analyze(key,question="",context=null,file=null) {
  if (busy) return false;
  busy = true;
  const form = new FormData();
  const source = file || datasets[key]?.file;
  if (source) form.set("file", source);
  else form.set("dataset",key);
  if (context) form.set("context",JSON.stringify(context));
  form.set("question",question);
  form.set("use_model",useModel && !!question);
  $("ask").querySelector("button").disabled = $("month").disabled = $("upload").disabled = true;
  $("message").textContent = "正在分析…";
  try {
    const response = await fetch("/api/analyze",{method:"POST",body:form});
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail==="string"?data.detail:"查询条件无效，请重新输入。");
    if (file) datasets[key] = {file,kind:data.kind,history:[]};
    const title = question || (context || file ? labelMonth(data.plan.month)+names[data.kind].label+"分析":names[data.kind].title);
    const entry = {data,title};
    if (question) {
      datasets[key].history.unshift(entry);
      datasets[key].history.length = Math.min(datasets[key].history.length,12);
    }
    show(key,entry);
    return true;
  } catch (error) {
    $("message").textContent = error instanceof TypeError || error instanceof SyntaxError ?
      "暂时无法完成分析，请检查本地服务后重试。" : error.message;
    const prior = datasets[active].last;
    if (prior) $("month").value = prior.data.plan.month;
    return false;
  } finally {
    busy = false;
    $("ask").querySelector("button").disabled = $("month").disabled = $("upload").disabled = false;
  }
}
$("ask").onsubmit = e=>{
  e.preventDefault();
  const q = $("question").value.trim();
  if (q) analyze(active,q,datasets[active].last?.data.plan);
};
$("month").onchange = ()=>analyze(active,"",{...datasets[active].last.data.plan,month:$("month").value});
sidebar();
fetch("/api/config").then(r=>r.json()).then(config=>{model=config.model;}).catch(()=>{});
analyze(active);
