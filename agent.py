"""A bounded analysis graph. Each branch calls a typed, local tool."""
from time import perf_counter
from typing import TypedDict

import pandas as pd
from langgraph.graph import END, START, StateGraph

from analytics_tools import compare, summarize
from planning import DEFAULTS, METRICS, Plan, make_plan, previous_month


class State(TypedDict, total=False):
    frame: pd.DataFrame
    kind: str
    question: str
    context: Plan | None
    use_model: bool
    months: list[str]
    groups: list[str]
    plan: Plan
    mode: str
    tokens: int | None
    current: dict
    previous: dict
    comparison: dict
    peak: dict
    steps: list[dict]


def step(state, title, result):
    return [*state.get("steps", []), {"title": title, "result": result}]


def plan_analysis(state: State):
    df = state["frame"]
    kind = state["kind"]
    months = sorted(df.date.dt.strftime("%Y-%m").unique().tolist())
    groups = df.group.unique().tolist()
    prior = state.get("context") or Plan(month=months[-1], metric=DEFAULTS[kind])
    plan, mode, tokens = make_plan(state["question"], kind, months, groups, prior, state["use_model"])
    if plan.focus == "change":
        plan.compare = True
    steps = step(state, "识别表格", f"{len(df):,} 条有效记录，{len(months)} 个月，{len(groups)} 个分组")
    steps.append({"title": "选择分析条件", "result": f"{mode} · {plan.month} · {METRICS[kind][plan.metric]}"})
    return dict(plan=plan, months=months, groups=groups, mode=mode, tokens=tokens, steps=steps)


def monthly(state: State):
    p = state["plan"]
    data = summarize(state["frame"], p.metric, p.month, p.include, p.exclude)
    detail = f"{data['count']} 条记录，按天和分组汇总"
    return {"current": data, "steps": step(state, "汇总当月数据", detail)}


def month_change(state: State):
    p = state["plan"]
    month = previous_month(p.month)
    prior = summarize(state["frame"], p.metric, month, p.include, p.exclude)
    change = compare(state["current"], prior)
    info = f"{month} · 相同条件下有 {prior['count']} 条记录" if prior["count"] else f"{month} 没有匹配的记录"
    return {"previous": prior, "comparison": change, "steps": step(state, "对比上个自然月", info)}


def peak_day(state: State):
    fastest = state["plan"].metric == "pace"
    records = [item for item in state["current"]["daily"] if item["value"] is not None]
    peak = (min if fastest else max)(records, key=lambda item: item["value"])
    return {"peak": peak, "steps": step(state, "查找最快配速" if fastest else "查找单日峰值", peak["date"])}


def next_tool(state: State):
    if state["current"]["count"]:
        if state["plan"].compare and "previous" not in state:
            return "compare"
        if state["plan"].focus == "peak":
            return "peak"
    return END


def build_graph():
    graph = StateGraph(State)
    graph.add_node("plan_query", plan_analysis)
    graph.add_node("summarize", monthly)
    graph.add_node("compare", month_change)
    graph.add_node("peak", peak_day)
    graph.add_edge(START, "plan_query")
    graph.add_edge("plan_query", "summarize")
    graph.add_conditional_edges("summarize", next_tool, ["compare", "peak", END])
    graph.add_conditional_edges("compare", next_tool, ["peak", END])
    graph.add_edge("peak", END)
    return graph.compile()


analysis = build_graph()


def analyze(frame, kind, question="", context=None, use_model=False):
    start = perf_counter()
    state = analysis.invoke(dict(frame=frame, kind=kind, question=question, context=context, use_model=use_model))
    # Keep the original table and user prompts out of the API response.
    keys = ("kind", "months", "groups", "plan", "mode", "tokens", "current", "previous", "comparison", "peak", "steps")
    return {**{key: state[key] for key in keys if key in state}, "metrics": METRICS[kind],
            "elapsed_ms": round((perf_counter()-start)*1000), "records": len(frame)}
