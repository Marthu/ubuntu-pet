"""自定义消息提醒：倒计时或指定时刻，可每天重复。时间都用本地时间，重启后仍有效。"""

import datetime
from dataclasses import dataclass

MAX_MESSAGE = 60


@dataclass(frozen=True)
class Reminder:
    due: datetime.datetime
    message: str
    daily: bool = False

    def label(self, now: datetime.datetime) -> str:
        if self.daily:
            when = f"每天 {self.due:%H:%M}"
        elif self.due.date() == now.date():
            when = f"{self.due:%H:%M}"
        else:
            when = f"{self.due:%m-%d %H:%M}"
        return f"{when}  {self.message}"


class ReminderBook:
    def __init__(self, items: list[Reminder] | None = None):
        self.items = sorted(items or [], key=lambda r: r.due)

    def _add(self, reminder: Reminder) -> Reminder:
        self.items.append(reminder)
        self.items.sort(key=lambda r: r.due)
        return reminder

    @staticmethod
    def _clean(message: str) -> str:
        return " ".join(message.split())[:MAX_MESSAGE] or "时间到啦"

    def add_in(self, minutes: int, message: str, now: datetime.datetime) -> Reminder:
        due = now + datetime.timedelta(minutes=max(1, minutes))
        return self._add(Reminder(due.replace(microsecond=0), self._clean(message)))

    def add_at(self, at: datetime.time, message: str, daily: bool, now: datetime.datetime) -> Reminder:
        """下一次到达 at 时提醒；今天已经过了就算明天。"""
        due = datetime.datetime.combine(now.date(), at)
        if due <= now:
            due += datetime.timedelta(days=1)
        return self._add(Reminder(due, self._clean(message), daily))

    def remove(self, reminder: Reminder):
        if reminder in self.items:
            self.items.remove(reminder)

    def pop_due(self, now: datetime.datetime) -> list[str]:
        """取出到期提醒的文字。关机期间错过的只提醒一次，并注明原定时间。"""
        due = [r for r in self.items if r.due <= now]
        if not due:
            return []
        self.items = [r for r in self.items if r.due > now]
        messages = []
        for r in due:
            late = now - r.due > datetime.timedelta(minutes=2)
            messages.append(f"{r.message}（原定 {r.due:%m-%d %H:%M}）" if late else r.message)
            if r.daily:
                self.add_at(r.due.time(), r.message, True, now)
        return messages

    def dump(self) -> list[dict]:
        return [{"due": r.due.isoformat(), "message": r.message, "daily": r.daily} for r in self.items]

    @classmethod
    def load(cls, data) -> "ReminderBook":
        items = []
        for entry in data if isinstance(data, list) else []:
            try:
                due = datetime.datetime.fromisoformat(entry["due"]).replace(tzinfo=None)
                items.append(Reminder(due, cls._clean(str(entry["message"])), entry.get("daily") is True))
            except (TypeError, KeyError, ValueError, AttributeError):
                continue  # 跳过手工改坏的条目，不影响其他提醒
        return cls(items)
