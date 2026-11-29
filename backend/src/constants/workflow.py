from enum import StrEnum


class Role(StrEnum):
    ADMIN = 'admin'
    ANALYST = 'analyst'
    VIEWER = 'viewer'


class RunStatus(StrEnum):
    QUEUED = 'queued'
    RUNNING = 'running'
    COMPLETED = 'completed'
    FAILED = 'failed'


class Decision(StrEnum):
    APPROVED = 'approved'
    REJECTED = 'rejected'


class TransferStatus(StrEnum):
    PENDING = 'pending'
    POSTED = 'posted'


class JudgmentState(StrEnum):
    SCORED = 'scored'
    SUSPENDED = 'suspended'
    PENDING = 'pending'
