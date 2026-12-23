"""KAI subagents and TaskGraph plan execution."""
from .delegation import DelegateTaskTool, DelegationLimits, DelegationManager, DelegationResult
from .graph import (
    DEFAULT_MAX_PARALLEL,
    GraphNode,
    GraphValidationError,
    MAX_GOAL_CHARS,
    MAX_NODES,
    MAX_PARALLEL,
    MAX_PROMPT_CHARS,
    MAX_TITLE_CHARS,
    TaskGraph,
    validate_graph,
)
from .runner import TaskGraphRunner
from .persistent import (
    APPROACH_INSTRUCTIONS,
    PersistentGoalRunner,
)
from .store import (
    DEFAULT_GOAL_MAX_ROUNDS,
    DEFAULT_GOAL_MAX_SECONDS,
    DEFAULT_GOAL_MAX_TOKENS,
    GOAL_APPROACHES,
    GOAL_STATUSES,
    NODE_STATUSES,
    PlanNotFound,
    PlanStore,
    RUN_STATUSES,
    TERMINAL_GOAL_STATUSES,
    TERMINAL_RUN_STATUSES,
    GoalNotFound,
    GoalStateError,
    GoalValidationError,
    validate_goal_input,
)

__version__ = "0.2.0"
__all__ = [
    "DelegateTaskTool", "DelegationLimits", "DelegationManager", "DelegationResult",
    "GraphNode", "GraphValidationError", "TaskGraph", "validate_graph",
    "DEFAULT_MAX_PARALLEL", "MAX_GOAL_CHARS", "MAX_NODES", "MAX_TITLE_CHARS", "MAX_PROMPT_CHARS", "MAX_PARALLEL",
    "PlanStore", "PlanNotFound", "RUN_STATUSES", "NODE_STATUSES", "TERMINAL_RUN_STATUSES",
    "TaskGraphRunner",
    "GOAL_STATUSES", "TERMINAL_GOAL_STATUSES", "GOAL_APPROACHES",
    "DEFAULT_GOAL_MAX_ROUNDS", "DEFAULT_GOAL_MAX_SECONDS", "DEFAULT_GOAL_MAX_TOKENS",
    "GoalValidationError", "GoalNotFound", "GoalStateError", "validate_goal_input",
    "PersistentGoalRunner", "APPROACH_INSTRUCTIONS",
]
