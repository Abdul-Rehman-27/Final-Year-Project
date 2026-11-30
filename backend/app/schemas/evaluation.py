from pydantic import BaseModel, Field


class BenchmarkQueryIn(BaseModel):
    lang: str = Field(pattern="^(en|ur)$")
    category: str = Field(pattern="^(triage|diseaseDetection|doctorInfo|appointment|hospitalInfo)$")
    query: str = Field(min_length=5, max_length=300)
    truth: str = Field(min_length=1, max_length=100)


class EvaluationRunIn(BaseModel):
    provider: str = Field(pattern="^(groq|ollama)$")
    model: str = Field(min_length=1, max_length=160)
    patient_ids: list[int] = Field(default_factory=list, max_length=500)   # patients the Clinical summarizer is scored on (empty = skip)
    patient_limit: int | None = Field(default=None, ge=1, le=500)           # cap on how many of the ticked patients are evaluated
