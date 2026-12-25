"""Translate a question into a small, validated analysis plan."""

import json
import os
import re
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

METRICS = {
    "spend": {"amount": "支出", "count": "笔数"},
    "run": {"distance": "跑量", "minutes": "时长", "pace": "平均配速", "count": "跑步次数"},
    "api": {"cost": "费用", "tokens": "Token 用量", "count": "记录条数"},
}
DEFAULTS = {kind: next(iter(fields)) for kind, fields in METRICS.items()}


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    metric: str
    include: list[str] = Field(default_factory=list, max_length=50)
    exclude: list[str] = Field(default_factory=list, max_length=50)
    compare: bool = True
    focus: Literal["summary", "peak", "change"] = "summary"


def previous_month(month):
    year, number = map(int, month.split("-"))
    return f"{year - 1}-12" if number == 1 else f"{year}-{number-1:02d}"


def validate(plan, kind, months, groups):
    if plan.month not in months:
        raise ValueError(f"{plan.month} 没有记录，请选择表格中的月份。")
    if plan.metric not in METRICS[kind]:
        raise ValueError("这个指标不适用于当前表格，请换一个指标。")
    if set(plan.include + plan.exclude) - set(groups):
        raise ValueError("找不到指定的分类，请核对表格里的名称。")
    if set(plan.include) & set(plan.exclude):
        raise ValueError("同一分类不能同时包含和排除。")
    return plan


def resolve_month(q, months, base):
    if re.search(r"去年|今年|上周|这周|上个星期|本周|季度|半年|全年|最近\d+|过去\d+|下个?月|上上个?月", q):
        raise ValueError("目前按自然月统计，请指定月份，例如“6 月的情况”。")
    dates = re.findall(r"(?:(\d{4})年)?(\d{1,2})月", q)
    if len(dates) > 1:
        raise ValueError("请选择一个目标月份，环比会自动使用前一个自然月。")
    if dates:
        year, number = dates[0]
        suffix = f"-{int(number):02d}"
        if year:
            return year + suffix
        options = [m for m in months if m.endswith(suffix)]
        if len(options) > 1:
            raise ValueError("表里有多年的同月记录，请同时指定年份。")
        return options[0] if options else base[:4] + suffix
    if re.search(r"这个月|本月|这月|当月", q):
        return base
    # "上个月呢" moves the reporting month, "和上个月比" changes only the reference.
    if re.search("上个?月", q) and not re.search(r"(?:比|较|和|跟|与)上个?月|上个?月(?:对比|相比|比|比较)", q):
        return previous_month(base)
    return base


def metric_for(q, kind):
    if re.search(r"几次|多少次|几笔|多少笔|笔数|记录数|记录条数|次数|多少条", q):
        return "count"
    if kind == "run":
        if "配速" in q or "跑得" in q and ("快" in q or "慢" in q):
            return "pace"
        if re.search(r"分钟|时长|用时|多久|时间", q):
            return "minutes"
        if re.search(r"公里|距离|里程|跑量|跑了多远|跑得最远|跑了多少", q):
            return "distance"
    elif kind == "api":
        if re.search("token|用量", q):
            return "tokens"
        if re.search("费用|花费|钱|花了|贵|成本|开销|花得", q):
            return "cost"
    elif re.search("花了|花得|多花|少花|钱|支出|金额|开销|消费|花费|账单", q):
        return "amount"


def apply_filters(plan, q, groups):
    if re.search("全部|所有|取消筛选|恢复分类|都算|不限", q):
        plan.include, plan.exclude = [], []
        return True
    matches = [g for g in groups if re.sub(r"\s+", "", g.casefold()) in q]
    excluded = re.search(r"去掉|去除|扣除|除去|除了|不算|排除|不含|忽略|减去|不计|不看|剔除|除开", q)
    restored = re.search(r"加回|算上", q)
    if matches:
        if restored:
            plan.exclude = [name for name in plan.exclude if name not in matches]
            if plan.include:
                plan.include = list(dict.fromkeys(plan.include + matches))
        elif excluded:
            plan.include = []
            plan.exclude = list(dict.fromkeys(plan.exclude + matches))
        else:
            plan.include, plan.exclude = matches, []
        return True
    if excluded or restored or re.search(r"只看(?!本月|上个?月|这个月|\d+月|配速|费用|笔数|跑量|时长|支出|token)", q):
        raise ValueError("未识别筛选项，可以选用 " + "、".join(groups[:8]))
    return False


def local_plan(question, kind, months, groups, prior):
    q = re.sub(r"\s+", "", question.casefold()).strip("。，！？?!")
    q = re.sub(r"(\d{4})[-/](\d{1,2})(?!\d)", r"\1年\2月", q)
    if q in {"重置", "全部重置", "恢复默认", "重新开始"}:
        return Plan(month=months[-1], metric=DEFAULTS[kind])
    plan = prior.model_copy(deep=True)
    plan.month = resolve_month(q, months, prior.month)
    month = r"(?:这个?月|当月|本月|上个?月|(?:\d{4}年)?\d{1,2}月)"
    if re.fullmatch(rf"(?:换成|看看|看下|那)?{month}(?:呢|的呢)?", q):
        return plan
    metric = metric_for(q, kind)
    if metric:
        plan.metric = metric
    filtered = apply_filters(plan, q, groups)
    plan.focus = "summary"
    if re.search(r"峰值|哪天|哪一天|最高的一天|单日|最贵的一天", q):
        plan.focus = "peak"
    elif re.search("增长|增幅|变化|涨|多花|少花|多了|少了|差异|下降|减少|增加|降幅", q) or q in {"为什么", "原因呢"}:
        plan.focus = "change"
    no_compare = re.search("不用比|不比较|不对比|只看本月|不做对比|关闭对比", q)
    compare = re.search(r"相比|对比|环比|比上|比较|比呢|上个?月比|较上", q)
    if no_compare:
        plan.compare = False
        plan.focus = "summary" if plan.focus == "change" else plan.focus
    elif plan.focus == "change" or compare:
        plan.compare = True
    # Time words alone inside an unrelated question must not trigger an analysis.
    generic = re.fullmatch(
        rf"(?:帮我|请)?(?:分析|总结|统计|看看|只看)?{month}?的?"
        r"(?:情况|趋势|分布|总结|报告|概览|哪项最多|怎么样|为什么|原因|哪天最多|变化|变化情况|峰值|哪天|单日)呢?", q,
    )
    subject = {"spend": r"类别|分类|哪类", "run": r"跑步|跑了|运动类型", "api": r"模型|api"}[kind]
    by_group = re.search(subject, q) and re.search("哪|最|变化|增长|增幅|对比|分布|趋势|涨|多少", q)
    if not (metric or filtered or no_compare or compare or by_group or generic):
        raise ValueError("请试试按月统计、筛选分类或比较上月。")
    return plan


def model_name():
    return os.getenv("AGENT_MODEL", "").strip()


def model_plan(question, kind, months, groups, prior):
    # Only the question and the choices needed to plan go to the model.
    task = dict(question=question, previous=prior.model_dump(), months=months,
                groups=groups, metrics=METRICS[kind])
    instruction = (
        "你是个人数据分析的查询规划器。根据用户问题和上一轮参数返回单个 JSON 对象，"
        "仅含 month (YYYY-MM)、metric（metrics 的键）、include、exclude（两者为 groups 原名数组）、"
        "compare（是否比较上一个自然月，布尔值）、focus（summary、peak 单日峰值、change 分组变化）。"
        "默认沿用筛选，明确只看某个类别时覆盖原筛选，全部或重置时清空筛选。"
        "本月指当前选择的月份。上月对比需保持当前月份并将 compare 设为 true。"
        "分组变化需 compare=true。只生成查询参数。无法回答时返回空对象。"
    )
    headers = {}
    if key := os.getenv("AGENT_API_KEY"):
        headers["Authorization"] = f"Bearer {key}"
    base = os.getenv("AGENT_BASE_URL", "http://127.0.0.1:11434/v1").rstrip("/")
    response = httpx.post(
        base + "/chat/completions", headers=headers, timeout=20,
        json={"model": model_name(), "temperature": 0, "max_tokens": 256,
              "response_format": {"type": "json_object"},
              "messages": [{"role": "system", "content": instruction},
                           {"role": "user", "content": json.dumps(task, ensure_ascii=False)}]},
    )
    response.raise_for_status()
    reply = response.json()
    content = reply["choices"][0]["message"]["content"]
    plan = Plan.model_validate_json(content, strict=True)
    usage = reply.get("usage") or {}
    tokens = usage.get("total_tokens")
    return plan, tokens if type(tokens) is int and tokens >= 0 else None


def make_plan(question, kind, months, groups, prior, use_model):
    validate(prior, kind, months, groups)
    if not question:
        return prior, "直接使用所选条件", None
    reason = "本地规则"
    if use_model:
        if not model_name():
            raise ValueError("请先配置 AGENT_MODEL，或切换到本地规则。")
        try:
            plan, tokens = model_plan(question, kind, months, groups, prior)
            return validate(plan, kind, months, groups), "模型规划", tokens
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
            reason = "模型请求失败或参数无效，已切换至本地规则"
    plan = local_plan(question, kind, months, groups, prior)
    return validate(plan, kind, months, groups), reason, None
