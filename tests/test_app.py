import json
import os
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from main import app


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def query(self, **fields):
        response = self.client.post("/api/analyze", data=fields)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_follow_up(self):
        original = self.query()
        self.assertEqual(original["current"]["total"], 5527.66)
        second = self.query(question="去掉房租，和上个月比呢？", context=json.dumps(original["plan"]))
        self.assertEqual(second["current"]["total"], 3177.66)
        self.assertEqual(second["previous"]["total"], 2825.69)
        self.assertEqual(second["comparison"]["delta"], 351.97)
        third = self.query(question="哪天花得最多？", context=json.dumps(second["plan"]))
        self.assertEqual(third["peak"], {"date": "2026-06-18", "value": 751.26})
        self.assertEqual(len(third["steps"]), 5)

    def test_examples(self):
        run = self.query(question="哪天跑得最快？", dataset="run")
        self.assertEqual(run["peak"]["date"], "2026-06-11")
        api = self.query(question="只看 GPT 的 Token 用量", dataset="api")
        self.assertEqual(api["current"]["total"], 6176121)
        response = self.client.post("/api/analyze", data={"dataset":"spend", "context":json.dumps(api["plan"])})
        self.assertEqual(response.status_code, 422)

    def test_file(self):
        file = ("example.csv", "日期,类别,支出,私人备注\n2026-06-12,食物,5.5,用户手机".encode())
        result = self.client.post("/api/analyze", files={"file":file})
        self.assertEqual(result.json()["current"]["total"], 5.5)
        self.assertNotIn("用户手机", result.text)
        self.assertIsNone(result.json()["comparison"]["pct"])

    @patch.dict(os.environ, AGENT_MODEL="demo")
    @patch("planning.httpx.post")
    def test_model_selects_tools(self, post):
        plan = {"month":"2026-04","metric":"amount","include":["购物"],"compare":False,"focus":"peak"}
        post.return_value = httpx.Response(200, request=httpx.Request("POST", "http://localhost"),
            json={"choices":[{"message":{"content":json.dumps(plan)}}], "usage":{"total_tokens":80}})
        result = self.query(question="四月份买东西单日最高多少？", use_model="true")
        self.assertEqual(result["mode"], "模型规划")
        self.assertEqual(result["tokens"], 80)
        self.assertNotIn("comparison",result)
        self.assertEqual(result["current"]["groups"][0]["name"],"购物")
        self.assertIn("peak",result)
        sent = json.loads(post.call_args.kwargs["json"]["messages"][1]["content"])
        self.assertEqual(set(sent), {"question","previous","months","groups","metrics"})

    @patch.dict(os.environ, AGENT_MODEL="demo")
    @patch("planning.httpx.post")
    def test_bad_model_response_uses_local_rules(self, post):
        post.return_value = httpx.Response(200, request=httpx.Request("POST","http://localhost"),
            json={"choices":[{"message":{"content":'{"month":"2026-06","metric":"invalid"}'}}]})
        for error in (None, httpx.ReadTimeout("slow")):
            post.side_effect = error
            result = self.query(question="只看餐饮",use_model="true")
            self.assertIn("切换至本地规则",result["mode"])
            self.assertEqual(result["current"]["total"],1355.41)
