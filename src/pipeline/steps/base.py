"""
Step Framework — BaseStep, StepPlan, StepResult, StepRegistry
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import pandas as pd


class StepStatus(Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class StepPlan:
    """Planned step (before approval)"""
    name: str
    step_type: str
    description: str
    params: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    # Filled after approval
    status: StepStatus = StepStatus.PENDING


@dataclass
class StepResult:
    """Executed step result"""
    name: str
    step_type: str
    status: StepStatus
    input_shape: tuple
    output_shape: tuple
    params_used: dict[str, Any]
    message: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


class BaseStep(ABC):
    """Base class for all pipeline steps."""

    # Override in subclass
    step_type: str = "base"
    description: str = "Base step"

    def __init__(self, **params):
        self.params = params

    @abstractmethod
    def execute(self, df: pd.DataFrame) -> pd.DataFrame:
        """Apply transformation to DataFrame."""
        pass

    def validate(self, df: pd.DataFrame) -> bool:
        """Optional: validate input before execution."""
        return True

    def get_plan(self) -> StepPlan:
        return StepPlan(
            name=self.__class__.__name__,
            step_type=self.step_type,
            description=self.description,
            params=self.params
        )


class StepRegistry:
    """Registry of available step types."""
    _steps: dict[str, type] = {}

    @classmethod
    def register(cls, step_type: str):
        def decorator(step_class: type):
            cls._steps[step_type] = step_class
            return step_class
        return decorator

    @classmethod
    def get(cls, step_type: str) -> type | None:
        return cls._steps.get(step_type)

    @classmethod
    def all(cls) -> dict[str, type]:
        return cls._steps.copy()

    @classmethod
    def create_plan(cls, step_type: str, **params) -> StepPlan:
        step_class = cls.get(step_type)
        if not step_class:
            raise ValueError(f"Unknown step type: {step_type}")
        instance = step_class(**params)
        return instance.get_plan()

    @classmethod
    def create_instance(cls, step_type: str, **params) -> BaseStep:
        step_class = cls.get(step_type)
        if not step_class:
            raise ValueError(f"Unknown step type: {step_type}")
        return step_class(**params)
