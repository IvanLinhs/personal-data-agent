import unittest
from datetime import datetime
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook

from data import MAX_BYTES, MAX_ROWS, load_file


class DataTests(unittest.TestCase):
    def test_examples_cover_four_months_and_omit_notes(self):
        cases = {
            "spend": (["amount"], 5527.66),
            "run": (["distance", "minutes"], 99.9),
            "api": (["cost", "tokens"], 165.37),
        }
        for kind, (metrics, june_total) in cases.items():
            with self.subTest(kind=kind):
                path = Path(__file__).resolve().parents[1] / "examples" / f"{kind}.csv"
                detected, frame = load_file(path.read_bytes(), path.name)
                self.assertEqual(detected, kind)
                self.assertEqual(frame.columns.tolist(), ["date", "group", *metrics])
                self.assertEqual(frame.date.dt.month.unique().tolist(), [3, 4, 5, 6])
                self.assertAlmostEqual(frame.loc[frame.date.dt.month == 6, metrics[0]].sum(), june_total)

    def test_gb18030_reordered_columns_extra_data_and_whitespace(self):
        raw = " 分类 ,账号,金额(元),日期\n房租,1234,0,2026年6月1日\n 购物 ,1234,17.5,2026/5/25"
        kind, frame = load_file(raw.encode("gb18030"), "消费.CSV")
        self.assertEqual(kind, "spend")
        self.assertEqual(frame.group.tolist(), ["购物", "房租"])
        self.assertEqual(frame.amount.tolist(), [17.5, 0])
        self.assertNotIn("账号", frame)

    def test_xlsx_native_date_and_ignored_columns(self):
        book = Workbook()
        book.active.append(["日期", "模型", "Token 数", "费用", "备注"])
        book.active.append([datetime(2026, 3, 31, 8, 30), "Qwen", 123, 0, "private"])
        book.create_sheet().append(["无关"])
        buffer = BytesIO()
        book.save(buffer)
        kind, frame = load_file(buffer.getvalue(), "data.xlsx")
        self.assertEqual(kind, "api")
        self.assertEqual(frame.iloc[0].date, datetime(2026, 3, 31))
        self.assertEqual(frame.tokens.dtype.kind, "i")
        self.assertEqual(frame.columns.tolist(), ["date", "group", "cost", "tokens"])

    def test_invalid_rows_have_line_numbers(self):
        for line in (
            "日期,类别,支出\n2026-04-31,餐饮,12",
            "日期,类别,支出\n2026-04-30,,12",
            "日期,类别,支出\n2026-04-30,餐饮,-1",
            "日期,类别,支出\n2026-04-30,餐饮,NaN",
            "日期,类别,支出\n2026-04-30,餐饮,inf",
            "日期,类别,支出\n2026-04-30,餐饮,",
            "日期,类别,支出\n2026-04-30,餐饮",
            "日期,运动类型,距离,时长\n2026-05-31,慢跑,0,15",
            "日期,运动类型,距离,时长\n2026-05-31,慢跑,3,-15",
            "日期,模型,费用,tokens\n2026-05-31,GPT,0,0.5",
        ):
            with self.subTest(source=line), self.assertRaisesRegex(ValueError, "第 2 行"):
                load_file(line.encode(), "bad.csv")

    def test_unsupported_and_oversized_files(self):
        for raw, name in (
            (b"", "empty.csv"), (b"test", "bad.xlsx"), (b"x", "file.xls"),
            (b"0" * (MAX_BYTES + 1), "huge.csv"),
            ("日期,分类,类别,金额\n2026-05-31,交通,娱乐,13".encode(), "ambiguous.csv"),
            ("日期,模型,费用,tokens".encode(), "empty.csv"),
            (("日期,类别,支出\n" + "2026-05-31,购物,1\n" * (MAX_ROWS + 1)).encode(), "many.csv"),
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                load_file(raw, name)
