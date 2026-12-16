"""Character activity states and priority levels (spec sections 5)."""
from enum import IntEnum, StrEnum


class CharState(StrEnum):
    IDLE = "idle"
    WALKING = "walking"
    SOCIALIZING = "socializing"          # only set when a real stored conversation is happening (Milestone 5)
    WORKING = "working"                  # only set when an actual task is being executed (Milestone 3)
    RESEARCHING = "researching"          # only set during a real research task (Milestone 7)
    WAITING_FOR_ASSIGNMENT = "waiting_for_assignment"
    WAITING_FOR_MODEL = "waiting_for_model"
    BLOCKED = "blocked"
    TAKING_BREAK = "taking_break"
    REPORTING = "reporting"
    AWAITING_APPROVAL = "awaiting_approval"


class Priority(IntEnum):
    """Lower number = more important. Used to decide which intent wins."""
    CRITICAL_ASSIGNMENT = 1
    HIGH_ASSIGNMENT = 2
    EXISTING_WORK = 3
    REQUIRED_COLLABORATION = 4
    IMPORTANT_COMMUNICATION = 5
    ROUTINE = 6
    SOCIAL = 7
    IDLE = 8
