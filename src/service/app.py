from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from src.core.checker import check_claim
from src.service.schemas import CheckRequest, CheckResponse

app = FastAPI(title="Wiki Fact-Check Agent")


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/docs")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/check", response_model=CheckResponse)
def check(req: CheckRequest):
    return check_claim(req.claim)
