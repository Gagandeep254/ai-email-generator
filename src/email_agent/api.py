"""REST API: POST /generate returns ready-to-send email variations with their reports."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException

from email_agent import __version__
from email_agent.agent import EmailAgent
from email_agent.llm import LLM, LLMError, build_llm
from email_agent.models import EmailRequest, EmailSet

app = FastAPI(
    title="AI Email Generator",
    version=__version__,
    description="Writes clear, ready-to-send emails from a few bullet points, checked for "
                "completeness, tone and length and reviewed by an AI editor.",
)


@lru_cache
def get_llm() -> LLM:
    return build_llm()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.post("/generate", response_model=EmailSet)
def generate(req: EmailRequest, llm: Annotated[LLM, Depends(get_llm)]) -> EmailSet:
    try:
        return EmailAgent(llm).run(req)
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def main() -> None:
    import uvicorn

    uvicorn.run("email_agent.api:app", host="0.0.0.0", port=8000)
