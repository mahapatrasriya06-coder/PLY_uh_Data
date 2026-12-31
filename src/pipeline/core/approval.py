"""
ApprovalManager — Human-in-the-loop approval workflow

Supports three modes:
1. Interactive — Rich prompts for user to approve/reject each step
2. Auto — CI/CD mode, auto-approve all steps
3. Config — Pre-configured approval rules from YAML
"""

from typing import Any

from pipeline.core.logger import get_logger
from pipeline.core.state import PipelineState, StateManager

logger = get_logger(__name__)


class ApprovalMode:
    """Approval mode enumeration."""

    INTERACTIVE = "interactive"
    AUTO = "auto"
    CONFIG = "config"


class ApprovalManager:
    """Manage human approvals for pipeline steps."""

    def __init__(self, state_manager: StateManager, auto_mode: bool = False):
        self.state_manager = state_manager
        # auto_mode=True → auto approve (CI mode); otherwise interactive
        self.mode = ApprovalMode.AUTO if auto_mode else ApprovalMode.INTERACTIVE
        self.approvals: list[dict[str, Any]] = []

    def request_approval(self, step_plans: list[Any]) -> list[dict[str, Any]]:
        """Request approval for a list of step plans.

        In auto mode, approves all steps.
        In interactive mode, prompts the user via Rich for each step.
        """
        if self.mode == ApprovalMode.AUTO:
            self._auto_approve(step_plans)
        else:
            self._interactive_approve(step_plans)

        return self.approvals

    def _auto_approve(self, step_plans: list[Any]) -> None:
        """Auto-approve all steps (CI/CD mode)."""
        self.approvals = [
            {
                "step_plan_name": plan.name,
                "approved": True,
                "mode": "auto",
            }
            for plan in step_plans
        ]
        logger.info(f"Auto-approved {len(step_plans)} steps")

    def _interactive_approve(self, step_plans: list[Any]) -> None:
        """Interactive approval via Rich prompts.

        Displays a Rich panel listing all planned steps, then prompts the user
        to approve all, review individually, or cancel.
        """
        from rich.console import Console
        from rich.prompt import Confirm

        console = Console()

        if not step_plans:
            logger.info("No steps to approve")
            self.approvals = []
            return

        # Display the planned steps
        console.print()
        console.print("[bold yellow]📋 Planned Pipeline Steps:[/bold yellow]")
        for i, plan in enumerate(step_plans, 1):
            params_str = ", ".join(f"{k}={v}" for k, v in plan.params.items()) if plan.params else ""
            console.print(f"  [cyan]{i}.[/cyan] [bold]{plan.step_type}[/bold] — {plan.description}")
            if params_str:
                console.print(f"      [dim]params: {params_str}[/dim]")
        console.print()

        # Ask to approve all
        approve_all = Confirm.ask(
            f"[bold green]Approve all {len(step_plans)} steps?[/bold green]",
            console=console,
            default=True,
        )

        if approve_all:
            self.approvals = [
                {
                    "step_plan_name": plan.name,
                    "approved": True,
                    "mode": "interactive",
                }
                for plan in step_plans
            ]
            logger.info(f"Interactive: approved all {len(step_plans)} steps")
        else:
            # Review each step individually
            self.approvals = []
            for plan in step_plans:
                approved = Confirm.ask(
                    f"[bold]Approve step '{plan.step_type}'?[/bold]",
                    console=console,
                    default=False,
                )
                self.approvals.append(
                    {
                        "step_plan_name": plan.name,
                        "approved": approved,
                        "mode": "interactive",
                    }
                )

            approved_count = sum(1 for a in self.approvals if a["approved"])
            logger.info(f"Interactive: approved {approved_count}/{len(step_plans)} steps")

    def save_approvals(self, state: PipelineState) -> None:
        """Save approvals to pipeline state."""
        state.approvals = self.approvals
        self.state_manager.save(state)
        logger.info(f"Saved {len(self.approvals)} approval decisions to state")
