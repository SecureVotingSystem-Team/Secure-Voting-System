"""Rate limiting for controlled operational recovery."""

import time
from collections import defaultdict, deque
from threading import Lock

from app.agent.recovery_policy import evaluate_recovery_action

COOLDOWN_SECONDS = 60
MAX_ATTEMPTS = 3
WINDOW_SECONDS = 900


class RecoveryGuard:

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.attempts = defaultdict(deque)
        self.lock = Lock()

    def reserve_attempt(self, action):
        """Atomically check limits and reserve one attempt."""

        if not isinstance(action, str):
            return {
                "allowed": False,
                "reason": "invalid_action",
            }

        policy = evaluate_recovery_action(action)

        if not policy["automatic_execution_allowed"]:
            return {
                "allowed": False,
                "reason": "policy_restriction",
            }

        with self.lock:
            now = self.clock()
            attempts = self.attempts[action]

            while attempts and now - attempts[0] >= WINDOW_SECONDS:
                attempts.popleft()

            if len(attempts) >= MAX_ATTEMPTS:
                return {
                    "allowed": False,
                    "reason": "retry_limit_reached",
                    "retry_after_seconds": max(
                        0, WINDOW_SECONDS - (now - attempts[0])
                    ),
                }

            if attempts:
                elapsed = now - attempts[-1]

                if elapsed < COOLDOWN_SECONDS:
                    return {
                        "allowed": False,
                        "reason": "cooldown_active",
                        "retry_after_seconds": (
                            COOLDOWN_SECONDS - elapsed
                        ),
                    }

            attempts.append(now)

            return {
                "allowed": True,
                "reason": "attempt_reserved",
                "attempts_in_window": len(attempts),
                "remaining_attempts": (
                    MAX_ATTEMPTS - len(attempts)
                ),
            }


recovery_guard = RecoveryGuard()
