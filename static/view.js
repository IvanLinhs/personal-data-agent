export const $ = id => document.getElementById(id);
export const escapeHTML = value => String(value).replace(/[&<>"']/g, c =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c]));
export const icon = name => `<svg aria-hidden="true" class="icon"><use href="/static/icons.svg#${name}"></use></svg>`;
export const labelMonth = month => Number(month.slice(5)) + " 月";
export const names = {
  spend: {label:"日常开销", icon:"Wallet", unit:"笔", group:"消费类别", title:"钱都花在哪了？"},
  run: {label:"跑步记录", icon:"Footprints", unit:"次", group:"运动类型", title:"这个月跑了多少公里？"},
  api: {label:"API 用量", icon:"Cpu", unit:"条", group:"模型", title:"哪个模型花费最多？"}
};

const colors = ["#198772","#659af3","#f0ac50","#9b84da","#ea846b","#6fbfcc","#9da6a5"];
const number = n => n.toLocaleString("zh-CN",{maximumFractionDigits:2});
const percent = n => n.toLocaleString("zh-CN",{maximumFractionDigits:1}) + "%";

export function amount(n, metric) {
  if (n == null) return "—";
  if (["amount","cost"].includes(metric))
    return "¥" + n.toLocaleString("zh-CN",{minimumFractionDigits:2,maximumFractionDigits:2});
  if (metric === "pace") {
    const seconds = Math.round(n*60);
    return `${Math.floor(seconds/60)}′${String(seconds%60).padStart(2,"0")}″/km`;
  }
  return number(n) + ({distance:" km", minutes:" 分钟",tokens:" Tokens",count:""}[metric] ?? "");
}

function deltaText(n, metric) {
  return n == null ? "—" : (n > 0 ? "+" : n < 0 ? "−" : "") + amount(Math.abs(n), metric);
}

function explain(data, title) {
  const {current, previous, plan, comparison, peak} = data;
  const {metric} = plan;
  const lead = current.groups[0];
  const group = escapeHTML(lead.name);
  const subject = data.metrics[metric];
  const label = metric === "pace" ? "配速最快" : subject + "最高";
  let headline = `<b>${group}</b>${label}，为 <b>${amount(lead.value,metric)}</b>`;
  if (metric !== "pace" && current.total && current.groups.length > 1)
    headline += `，占比 <b>${percent(100*lead.value/current.total)}</b>`;
  if (current.groups.length === 1)
    headline = `<b>${group}</b>的${subject}为 <b>${amount(lead.value,metric)}</b>`;
  if (peak)
    headline = `<b>${Number(peak.date.slice(5,7))} 月 ${Number(peak.date.slice(8))} 日</b>${label}，为 <b>${amount(peak.value,metric)}</b>`;
  if (!previous) return headline + "。";
  if (previous.total == null) return headline + "。上月没有匹配的记录，无法计算环比。";
  const {delta, changes} = comparison;
  let trend = delta === 0 ? "与上月持平" :
    `比上月${delta > 0 ? "增加" : "减少"} <b>${amount(Math.abs(delta),metric)}</b>`;
  if (metric === "pace" && delta !== 0)
    trend = `每公里比上月${delta < 0 ? "快" : "慢"} ${number(Math.abs(delta)*60)} 秒`;
  if (changes.length > 1 && changes[0].delta !== 0) {
    const direction = /涨得最多|增加最多|增长最多/.test(title) ? 1 : /降得最多|减少最多/.test(title) ? -1 : 0;
    const change = direction ? changes.find(g=>g.delta*direction>0) : changes[0];
    const ranking = direction>0 ? "增加最多" : direction<0 ? "减少最多" : "变化最大";
    if (!change) return trend + (direction>0 ? "，没有分组增长。" : "，没有分组减少。");
    const verb = metric === "pace" ? (change.delta < 0 ? "加快" : "放慢") :
      (change.delta > 0 ? "增加" : "减少");
    trend += `，${ranking}的是<b>${escapeHTML(change.name)}</b>（${verb} ${amount(Math.abs(change.delta),metric)}）`;
  }
  if (plan.focus === "change") return subject + trend + "。" + headline + "。";
  return headline + "。" + subject + trend + "。";
}

function series(summary, cumulative) {
  let sum = 0;
  return (summary?.daily || []).map(day => cumulative ? (sum += day.value ?? 0) : day.value);
}

export function chart(data, cumulative) {
  const {current, previous, plan} = data;
  const a = series(current,cumulative), b = series(previous,cumulative);
  const high = Math.max(...a, ...b, 0.01);
  const factor = 10 ** Math.floor(Math.log10(high / 4));
  const step = Math.ceil(high / 4 / factor) * factor;
  const days = Math.max(a.length,b.length);
  const x = i => (i / (days-1))*500;
  const y = v => 180 - 180*v/(4*step);
  const path = values => {
    let d = "";
    values.forEach((v,i) => {
      if (v != null) d += `${i && values[i-1]!=null ? "L":"M"}${x(i)} ${y(v)} `;
    });
    return d;
  };
  const dots = (values, color) => values.map((v,i) => v == null ? "" :
    `<circle cx="${x(i)}" cy="${y(v)}" r="3.5" stroke="white" stroke-width="1.5" fill="${color}"/>`).join("");
  let grid = "", ticks = "";
  for (let i=0; i<=4; i++) {
    const n = step*i;
    const value = n >= 1e6 ? number(n/1e6)+"M" : n>=10000 ? number(n/1000)+"k" : number(n);
    grid += `<div class="gridline" style="bottom:${i*25}%"><span>${value}</span></div>`;
  }
  for (const d of [1,6,12,18,24,days])
    ticks += `<span class="tick" style="left:${x(d-1)/5}%">${d}日</span>`;
  const plot = $("plot");
  plot.innerHTML = `${grid}${ticks}
    <svg aria-label="每日趋势" role="img" viewBox="0 0 500 180" preserveAspectRatio="none">
      <defs><linearGradient id="area" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="#2ca989" stop-opacity=".22"/>
        <stop offset="100%" stop-color="#2ca989" stop-opacity=".015"/>
      </linearGradient></defs>
      ${cumulative ? `<path d="${path(a)}L${x(a.length-1)} 180 L0 180 Z" fill="url(#area)"/>` : ""}
      <path d="${path(b)}" fill="none" stroke="#a3acba" stroke-width="2.1" stroke-dasharray="5 5"/>
      <path d="${path(a)}" fill="none" stroke="#14836c" stroke-width="2.6"/>
      ${!cumulative ? dots(b,"#a3acba")+dots(a,"#14836c") :
        `<circle cx="${x(a.length-1)}" cy="${y(a.at(-1))}" r="4.5" fill="#14836c" stroke="white" stroke-width="2"/>`}
    </svg>
    <div id="guide" hidden></div><div id="tooltip" hidden></div>`;
  plot.onpointermove = e => {
    const rect = plot.getBoundingClientRect();
    const i = Math.max(0,Math.min(days-1,Math.round((e.clientX-rect.left)/rect.width*(days-1))));
    $("guide").hidden = $("tooltip").hidden = false;
    $("guide").style.left = x(i)/5+"%";
    $("tooltip").style.left = Math.max(0,Math.min(rect.width-148,rect.width*x(i)/500-64))+"px";
    const value = (m,v) => v===undefined ? "" : `<div>${labelMonth(m)} ${i+1} 日　${amount(v,plan.metric)}</div>`;
    $("tooltip").innerHTML = value(current.month,a[i]) + (b.length ? value(previous.month,b[i]) : "");
  };
  plot.onpointerleave = () => { $("guide").hidden = $("tooltip").hidden = true; };
}

export function table(data) {
  const {current,previous,plan} = data;
  const before = new Map(previous?.groups.map(g=>[g.name,g.value]));
  const now = new Map(current.groups.map(g=>[g.name,g.value]));
  const groupNames = [...new Set([...now.keys(),...before.keys()])];
  return `<table><thead><tr><th>${names[data.kind].group}</th><th>${labelMonth(current.month)}</th>
    ${previous ? `<th>${labelMonth(previous.month)}</th><th>变化</th>` : ""}</tr></thead><tbody>` +
    groupNames.map(name=>{
      const a = now.get(name), b = before.get(name);
      const diff = previous?.total == null || (plan.metric === "pace" && (a==null || b==null)) ? null : (a??0)-(b??0);
      return `<tr><td>${escapeHTML(name)}</td><td>${amount(a,plan.metric)}</td>
        ${previous ? `<td>${amount(b,plan.metric)}</td><td>${deltaText(diff,plan.metric)}</td>`:""}</tr>`;
    }).join("") + "</tbody></table>";
}

export function render(data, title) {
  const {plan,current,previous,comparison,mode} = data;
  const conf = names[data.kind], metric = plan.metric;
  const cumulative = metric !== "pace" && plan.focus !== "peak";
  const filter = plan.include.length ? "只看 " + plan.include.join("、") :
    plan.exclude.length ? "排除 " + plan.exclude.join("、") : "全部" + conf.group;
  const steps = data.steps.map(step=>`<li>${icon("Check")}<b>${escapeHTML(step.title)}</b><span>${escapeHTML(step.result)}</span></li>`).join("");
  const intro = `<div class="heading"><h1>${escapeHTML(title)}</h1>
    <button id="reset" title="恢复默认分析" aria-label="恢复默认分析" class="icon-button">${icon("RotateCcw")}</button></div>
    <div class="meta"><details><summary>${icon("CircleCheck")} 已完成 ${data.steps.length} 步分析 ${icon("ChevronDown")}</summary>
    <ol>${steps}<li>${icon("Clock3")}<b>${data.elapsed_ms} ms</b><span>${escapeHTML(mode)} ${data.tokens!=null ? number(data.tokens)+" tokens":""}</span></li></ol></details>
    <span>${current.count} ${conf.unit}记录</span><span>${escapeHTML(filter)}</span></div>`;
  if (!current.count) {
    $("output").innerHTML = intro + '<p class="empty">这个月没有符合条件的记录。请切换月份，或恢复默认分析。</p>';
    return;
  }
  const pct = comparison?.pct;
  const kpi = pct == null ? "" : `<span class="change">${pct>0 ? "↑" : pct<0 ? "↓" : ""} ${percent(Math.abs(pct))}</span>`;
  const byDay = current.groups.length===1;
  const ranked = byDay ? current.daily.filter(d=>d.value!=null)
    .sort((a,b)=>metric==="pace" ? a.value-b.value : b.value-a.value)
    .map(day=>({name:Number(day.date.slice(8))+" 日",value:day.value})) : current.groups;
  const rows = ranked.slice(0,6).map((item,i)=>{
    const share = current.total ? item.value/current.total*100 : 0;
    const width = metric==="pace" ? item.value/ranked.at(-1).value*100 : share;
    return `<div class="category" style="--color:${colors[i]}">
      <span class="name" title="${escapeHTML(item.name)}">${escapeHTML(item.name)}</span>
      <span class="track"><i style="width:${Math.min(width,100)}%"></i></span>
      <span>${amount(item.value,metric)}</span>
      <small>${metric==="pace" ? (byDay ? "" : item.count + "次") : percent(share)}</small></div>`;
  }).join("");
  const chartTitle = metric==="pace" ? "每日配速（分钟 / 公里）" : data.metrics[metric]+"趋势";
  $("output").innerHTML = intro + `
    <div class="summary"><span>${icon("Sparkles")}</span><p>${explain(data,title)}</p></div>
    <div class="results">
      <div class="trend panel">
        <div class="panel-head"><h2>${labelMonth(current.month)}${data.metrics[metric]}</h2>
          ${metric!=="pace" ? `<div class="switch"><button id="sum" aria-pressed="${cumulative}">累计</button><button id="day" aria-pressed="${!cumulative}">每日</button></div>` : ""}</div>
        <div class="total">${amount(current.total,metric)} ${kpi}</div>
        <div class="legend">${chartTitle}<span>${labelMonth(current.month)}</span>${previous?.count ? `<span>${labelMonth(previous.month)}</span>` : ""}</div>
        <div id="plot"></div>
      </div>
      <div class="breakdown panel">
        <div class="panel-head"><h2>${byDay?"单日排名":conf.group+"明细"}</h2>
        <button id="all" class="text-button">${icon("Table2")} 查看表格</button></div>
        <div class="categories">${rows}</div>
        <div class="foot">${ranked.length>6 ? "显示前 6 项，" : ""}共 ${ranked.length} 项
        ${previous?.count ? `<span>上月${data.metrics[metric]}　<b>${amount(previous.total,metric)}</b></span>` : ""}</div>
      </div>
    </div><div class="print-only">${table(data)}</div>`;
  chart(data,cumulative);
  for (const id of ["sum","day"]) {
    if ($(id)) $(id).onclick = () => {
      $("sum").setAttribute("aria-pressed",id==="sum");
      $("day").setAttribute("aria-pressed",id==="day");
      chart(data,id==="sum");
    };
  }
}
