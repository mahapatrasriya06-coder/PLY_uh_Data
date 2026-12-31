import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml


@dataclass
class PipelineState:
    pipeline_id: str
    created_at: str
    updated_at: str
    input_file: str
    config_snapshot: dict[str, Any] = field(default_factory=dict)
    profile: dict | None = None
    domain: dict | None = None
    step_plans: list[dict] = field(default_factory=list)
    approvals: list[dict] = field(default_factory=list)
    step_results: list[dict] = field(default_factory=list)
    current_stage: str = "initialized"
    error: str | None = None


class StateManager:
    def __init__(self, state_dir: Path = Path("state")):
        self.state_dir = state_dir
        self.state_dir.mkdir(parents=True, exist_ok=True)

    def create_state(self, input_file: str, config: dict) -> PipelineState:
        pid = f"pipe_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        now = datetime.now().isoformat()
        state = PipelineState(
            pipeline_id=pid,
            created_at=now,
            updated_at=now,
            input_file=input_file,
            config_snapshot=config,
        )
        self.save(state)
        return state

    def save(self, state: PipelineState) -> Path:
        state.updated_at = datetime.now().isoformat()
        path = self.state_dir / f"{state.pipeline_id}.yaml"
        yaml.safe_dump(asdict(state), open(path, "w"), sort_keys=False)
        return path

    def load(self, pid: str) -> PipelineState | None:
        path = self.state_dir / f"{pid}.yaml"
        return PipelineState(**yaml.safe_load(open(path))) if path.exists() else None

    def list_states(self) -> list[PipelineState]:
        return [
            PipelineState(**yaml.safe_load(open(p)))
            for p in sorted(self.state_dir.glob("pipe_*.yaml"), reverse=True)
        ]

    def delete(self, pid: str) -> bool:
        path = self.state_dir / f"{pid}.yaml"
        if path.exists():
            path.unlink()
            return True
        return False
