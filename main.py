"""Local web interface and API for 小计."""

from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from agent import analyze
from data import MAX_BYTES, load_file
from planning import Plan, model_name

ROOT = Path(__file__).resolve().parent
Dataset = Literal["spend", "run", "api"]
app = FastAPI(title="小计 · 个人数据助手")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config():
    return {"model": model_name()}


@app.get("/examples/{name}.csv")
def example(name: Dataset):
    return FileResponse(ROOT / "examples" / f"{name}.csv", filename=f"{name}.csv")


@app.post("/api/analyze")
def query(
    dataset: Annotated[Dataset, Form()] = "spend",
    question: Annotated[str, Form(max_length=400)] = "",
    context: Annotated[str, Form(max_length=16000)] = "",
    use_model: Annotated[bool, Form()] = False,
    file: Annotated[UploadFile | None, File()] = None,
):
    if file is not None:
        raw = file.file.read(MAX_BYTES + 1)
        filename = file.filename or ""
    else:
        path = ROOT / "examples" / f"{dataset}.csv"
        raw, filename = path.read_bytes(), path.name
    try:
        prior = Plan.model_validate_json(context, strict=True) if context else None
        kind, frame = load_file(raw, filename)
        return analyze(frame, kind, question.strip(), prior, use_model)
    except ValidationError as exc:
        raise HTTPException(422, "上次的查询条件无效，请重置后再试。") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
