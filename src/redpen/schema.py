from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["must_fix", "should_fix", "nice_to_have"]


class Finding(BaseModel):
    path: str
    line: int = Field(description="Line in the new version of the file where the problem starts")
    end_line: int | None = Field(None, description="Last line of the problem, if it spans lines")
    severity: Severity
    title: str = Field(description="Plain-English headline, under 10 words")
    problem: str = Field(
        description="A concrete case: this input or situation gives this wrong result"
    )
    fix: str = Field(description="The smallest fix, in one or two sentences")
    if_skipped: str = Field(description="What happens to users if this is not fixed")
    suggestion: str | None = Field(
        None, description="Exact replacement code for lines line..end_line, or null"
    )
    confidence: float = Field(ge=0, le=1, description="How sure you are this is a real problem")
    proof_test_path: str | None = Field(
        None, description="test_path of the prove_bug run that backs this finding, if any"
    )


class FileNote(BaseModel):
    path: str
    change: str = Field(description="What changed in this file, one plain sentence")


class Risk(BaseModel):
    area: str = Field(description="The part of the product that could break")
    why: str = Field(description="How this PR could break it, one plain sentence")
    level: Literal["low", "medium", "high"]


class Review(BaseModel):
    summary: str = Field(description="What this PR does and why, 2-3 sentences, no jargon")
    walkthrough: list[FileNote]
    risks: list[Risk]
    findings: list[Finding]
    diagram: str | None = Field(
        None, description="Optional mermaid flowchart of the changed flow, only if it helps"
    )
