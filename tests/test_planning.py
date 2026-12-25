import unittest

from planning import DEFAULTS, Plan, make_plan


MONTHS = ["2026-04", "2026-05", "2026-06"]
GROUPS = {
    "spend": ["房租", "餐饮", "交通"],
    "run": ["慢跑", "长跑", "间歇跑"],
    "api": ["DeepSeek", "GPT", "Qwen"],
}


def ask(question, prior=None, kind="spend"):
    prior = prior or Plan(month=MONTHS[-1], metric=DEFAULTS[kind])
    return make_plan(question, kind, MONTHS, GROUPS[kind], prior, False)[0]


class PlanningTests(unittest.TestCase):
    def test_followup_filters_and_peak_day(self):
        first = ask("这个月钱花哪了？")
        self.assertEqual(first, Plan(month="2026-06", metric="amount"))
        compared = ask("去掉房租，和上个月比呢？", first)
        self.assertEqual(compared, Plan(month="2026-06", metric="amount", exclude=["房租"]))
        self.assertEqual(first.exclude, [])
        self.assertEqual(ask("去掉房租再看看", compared), compared)
        peak = ask("哪天花得最多？", compared)
        self.assertEqual(peak.focus, "peak")
        self.assertEqual(peak.exclude, ["房租"])
        older = ask("上个月呢？", peak)
        self.assertEqual(older, peak.model_copy(update={"month": "2026-05"}))
        food = ask("只看餐饮", older)
        self.assertEqual(food, Plan(month="2026-05", metric="amount", include=["餐饮"]))
        self.assertEqual(ask("恢复全部分类", food), Plan(month="2026-05", metric="amount"))
        self.assertEqual(ask("重置", food), first)

    def test_comparisons_and_calendar_months(self):
        previous = ask("上个月花了多少？")
        self.assertEqual(previous.month, "2026-05")
        alone = ask("不用比较", previous)
        self.assertFalse(alone.compare)
        for question in ("和上个月比呢？", "哪个类别变化最大？", "和上月对比"):
            with self.subTest(question=question):
                result = ask(question, alone)
                self.assertEqual(result.month, "2026-05")
                self.assertTrue(result.compare)
        self.assertEqual(ask("哪个类别变化最大？").focus, "change")
        self.assertEqual(ask("上个月的变化").month, "2026-05")
        self.assertEqual(ask("2026-04 账单").month, "2026-04")
        self.assertEqual(ask("2026 年 5 月呢？").month, "2026-05")

    def test_running_metrics(self):
        miles = ask("这个月跑了多少公里？", kind="run")
        self.assertEqual(miles.metric, "distance")
        pace = ask("按配速看呢？", miles, "run")
        self.assertEqual(pace.metric, "pace")
        fastest = ask("哪天跑得最快？", miles, "run")
        self.assertEqual(fastest.focus, "peak")
        self.assertEqual(fastest.metric, "pace")
        self.assertEqual(ask("跑了多少次？", pace, "run").metric, "count")
        self.assertEqual(ask("时长呢？", pace, "run").metric, "minutes")

    def test_model_usage(self):
        change = ask("哪个模型涨得最多？", kind="api")
        self.assertEqual(change.focus, "change")
        self.assertEqual(change.metric, "cost")
        only = ask("只看 GPT 的 Token 用量", change, "api")
        self.assertEqual(only.include, ["GPT"])
        self.assertEqual(only.metric, "tokens")
        overview = ask("恢复全部分类", only, "api")
        self.assertEqual(overview.include, [])
        self.assertEqual(overview.metric, "tokens")
        self.assertEqual(ask("哪个模型最贵？", overview, "api").metric, "cost")

    def test_unknown_request_or_missing_data(self):
        for text in ("这个月天气怎么样？", "写一首诗", "上个月气温变化", "上周的消费", "9月消费", "只看宠物"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                ask(text)
