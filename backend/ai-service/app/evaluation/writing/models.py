"""집필 v3 평가 실행 내부 API 계약(#1029, docs/evaluation/writing-v3.md). 요약 모양은 results.summarize와 같다."""
from typing import Literal

from pydantic import BaseModel, Field

Role = Literal['guard', 'main', 'qa', 'review', 'world', 'editing', 'research', 'rating']
Status = Literal['queued', 'running', 'completed', 'failed']


class WritingEvaluationRequest(BaseModel):
    """role이 없으면 전체 파이프라인(P), 있으면 그 역할의 G·N(NovelBrain을 쓰는 qa·editing·review·world만 N) 실행이다."""
    role: Role | None = None


class WritingRunAccepted(BaseModel):
    runId: str


class Metric(BaseModel):
    mode: Literal['G', 'N']
    metric: str
    mean: float | None
    scored: int
    planned: int
    productFailures: int
    unscored: int
    notApplicable: int


class RoleSummary(BaseModel):
    role: Role
    metrics: list[Metric]
    p: float | None = None


class Count(BaseModel):
    planned: int
    scored: int


class Observed(BaseModel):
    zeroRoles: list[Role] = Field(default_factory=list)
    contract: bool = False
    error: str | None = None
    http: int | None = None


class Repetition(BaseModel):
    rep: int
    passed: bool | None
    traceId: str | None
    observed: Observed | None
    roles: list[Role]


class Scenario(BaseModel):
    case: str
    label: str
    role: Role | None
    expected: str
    reps: list[Repetition]


class Missing(BaseModel):
    case: str
    rep: int
    role: Role


class Pipeline(BaseModel):
    official: float | None
    held: bool
    roleScores: dict[Role, float | None]
    missing: list[Missing]
    passed: int
    scored: int
    total: int
    scenarios: list[Scenario]


class Summary(BaseModel):
    counts: dict[Literal['G', 'N', 'P'], Count]
    roles: list[RoleSummary]
    pipeline: Pipeline | None = None


class PromptUsed(BaseModel):
    """역할이 쓴 프롬프트: Langfuse production 버전(source=langfuse, versions) 또는 코드 시드(source=code, commit·files)."""
    source: Literal['langfuse', 'code']
    versions: dict[str, int | None] = Field(default_factory=dict)
    commit: str | None = None
    files: dict[str, str] = Field(default_factory=dict)


class WritingRun(BaseModel):
    id: str
    label: str
    source: Literal['import', 'run']
    modes: list[Literal['G', 'N', 'P']]
    roles: list[Role]
    startedAt: str
    status: Status
    finishedAt: str | None = None
    error: str | None = None
    model: str | None = None
    judge: str | None = None
    appCommit: str | None = None
    costUsd: float | None = None
    costEstimated: bool = True
    prompts: dict[Role, PromptUsed] = Field(default_factory=dict)


class WritingRuns(BaseModel):
    items: list[WritingRun]


class WritingRunDetail(WritingRun):
    summary: Summary | None = None
