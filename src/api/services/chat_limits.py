"""Hạn mức prototype một tiến trình; không lưu câu hỏi. Multi-worker cần quota dùng chung trước khi bật AI."""

from __future__ import annotations

from datetime import UTC, datetime
from threading import Lock

from src.api.errors import ApiError


class ChatLimits:
    def __init__(self, per_minute=6, per_day=100, model_calls_per_day=1000):
        self.per_minute = per_minute
        self.per_day = per_day
        self.model_calls_per_day = model_calls_per_day
        self._lock = Lock()
        self._day = ""
        self._users: dict[int, tuple[int, int, int]] = {}
        self._model_calls = 0

    def admit(self, user_id: int, wants_model: bool, now: datetime | None = None) -> bool:
        now = now or datetime.now(UTC)
        day = now.date().isoformat()
        minute = int(now.timestamp()) // 60
        with self._lock:
            if self._day != day:
                self._day, self._users, self._model_calls = day, {}, 0
            previous, count, daily = self._users.get(user_id, (minute, 0, 0))
            if previous != minute:
                count = 0
            if count >= self.per_minute or daily >= self.per_day or (user_id not in self._users and len(self._users) >= 4096):
                retry = (
                    60 - int(now.timestamp()) % 60
                    if daily < self.per_day
                    else 86400 - (now.hour * 3600 + now.minute * 60 + now.second)
                )
                raise ApiError(
                    "chat_rate_limited", "Bạn đã hỏi quá số lượt cho phép. Hãy thử lại sau.", 429, {"retry_after_seconds": retry}
                )
            self._users[user_id] = minute, count + 1, daily + 1
            allowed = wants_model and self._model_calls < self.model_calls_per_day
            if allowed:
                self._model_calls += 1
            return allowed


limits = ChatLimits()


def get_chat_limits() -> ChatLimits:
    return limits
