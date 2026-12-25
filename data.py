"""Read personal logs locally, retaining only the fields used for analysis."""
import csv
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile

import pandas as pd
from openpyxl import load_workbook


MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 20_000
SCHEMAS = {
    "spend": ("date", "category", "amount"),
    "run": ("date", "activity", "distance", "minutes"),
    "api": ("date", "model", "cost", "tokens"),
}
LABELS = {
    "date": ("日期", "时间", "交易日期", "交易时间"),
    "category": ("类别", "分类", "支出类别", "消费类别"),
    "activity": ("运动类型", "类型", "跑步类型"),
    "model": ("模型", "模型名", "模型名称"),
    "amount": ("支出", "金额", "支出金额", "消费金额"),
    "distance": ("距离", "里程", "公里", "公里数", "跑步距离"),
    "minutes": ("时长", "用时", "分钟", "分钟数", "运动时长"),
    "cost": ("费用", "花费", "成本", "调用费用"),
    "tokens": ("token数", "token", "token用量", "总token数", "总tokens"),
}
ALIASES = {alias: key for key, labels in LABELS.items() for alias in (key, *labels)}


def _field(value):
    label = str(value).casefold().replace(" ", "").replace("（", "(").replace("）", ")")
    for suffix in ("(元)", "(公里)", "(km)", "(分钟)", "(min)"):
        label = label.removesuffix(suffix)
    return ALIASES.get(label, label)


def _records(rows):
    header = [_field(cell) for cell in next(rows, ())]
    matches = [kind for kind, fields in SCHEMAS.items() if set(fields).issubset(header)]
    if len(matches) != 1:
        raise ValueError("请按示例填写一组表头：日期、类别、支出；日期、运动类型、距离、时长；或日期、模型、费用、Token 数。")
    kind = matches[0]
    fields = SCHEMAS[kind]
    if any(header.count(field) != 1 for field in fields):
        raise ValueError("必填列有重名，请为每个字段保留一列。")
    indices = [header.index(field) for field in fields]
    records = []
    for line, row in enumerate(rows, 2):
        if not any(value is not None and str(value).strip() for value in row):
            continue
        if len(records) >= MAX_ROWS:
            raise ValueError("每次最多导入 20,000 条记录。")
        if len(row) != len(header):
            raise ValueError(f"第 {line} 行的列数与表头不一致，请检查分隔符。")
        records.append([line, *(row[i] for i in indices)])
    if not records:
        raise ValueError("请在表头下方填写至少一条记录。")
    return kind, pd.DataFrame(records, columns=["line", *fields]).set_index("line")


def _read_csv(raw):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("gb18030")
        except UnicodeDecodeError as exc:
            raise ValueError("请将 CSV 保存为 UTF-8 或 GB18030 编码。") from exc
    try:
        return _records(csv.reader(StringIO(text, newline=""), strict=True))
    except csv.Error as exc:
        raise ValueError("CSV 格式错误，请检查引号与分隔符。") from exc


def _read_xlsx(raw):
    try:
        with ZipFile(BytesIO(raw)) as archive:
            size = sum(entry.file_size for entry in archive.infolist())
    except Exception as exc:
        raise ValueError("无法打开 Excel，请上传有效的 XLSX 文件。") from exc
    if size > 64 * 1024 * 1024:
        raise ValueError("Excel 解压后超过 64 MB，请精简后上传。")
    try:
        book = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
        try:
            return _records(book.worksheets[0].values)
        finally:
            book.close()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("无法读取 Excel，请检查第一张工作表。") from exc


def _check(invalid, reason):
    if invalid.any():
        raise ValueError(f"第 {invalid.idxmax()} 行{reason}")


def load_file(raw: bytes, filename: str) -> tuple[str, pd.DataFrame]:
    """Return the table kind and a chronologically sorted, validated data frame."""
    if not raw:
        raise ValueError("文件为空，请重新选择。")
    if len(raw) > MAX_BYTES:
        raise ValueError("文件超过 5 MB，请拆分后上传。")
    suffix = Path(filename).suffix.lower()
    if suffix not in (".csv", ".xlsx"):
        raise ValueError("请上传 CSV 或 XLSX 文件。")
    kind, frame = _read_csv(raw) if suffix == ".csv" else _read_xlsx(raw)
    dates = frame.date.astype("string").str.strip()
    dates = dates.str.replace("年", "-").str.replace("月", "-").str.replace("日", "")
    _check(~dates.str.match(r"^\d{4}(?:[-/]\d{1,2}[-/]\d{1,2}|\d{4})(?:[ T]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?$",
                            na=False), "日期格式无效，请使用 YYYY-MM-DD。")
    frame["date"] = pd.to_datetime(dates, format="mixed", errors="coerce").dt.normalize()
    _check(frame.date.isna(), "日期无效，请检查年月日。")
    _, group, *metrics = SCHEMAS[kind]
    labels = frame[group].fillna("").astype(str).str.strip()
    _check(~labels.str.fullmatch(r"[^\x00-\x1f]{1,80}"), f"的{LABELS[group][0]}需为 1 至 80 个字符。")
    frame[group] = labels
    for metric in metrics:
        values = pd.to_numeric(frame[metric].astype(str).str.strip(), errors="coerce")
        label = LABELS[metric][0]
        _check(~values.between(0, 1e12), f"的{label}需填写有效的非负数。")
        if kind == "run":
            _check(values == 0, f"的{label}需大于零。")
        if metric == "tokens":
            _check(values % 1 != 0, "的 Token 数需为整数。")
            frame[metric] = values.astype("int64")
        else:
            frame[metric] = values.astype("float64")
    frame = frame.rename(columns={group: "group"})
    return kind, frame.sort_values("date", kind="stable").reset_index(drop=True)
