"""공개 사이트에서 AI 사용 횟수를 제한한다. 기록은 메모리에만 있어 서버가 다시 켜지면 초기화된다."""
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))


class LimitExceeded(Exception):
    """사용자에게 그대로 보여 줄 수 있는 안내."""


class Limiter:
    def __init__(self, per_minute=5, per_day=200, clock=time.time):
        self.per_minute = per_minute
        self.per_day = per_day
        self.clock = clock
        self.recent = {}  # 방문자별 최근 1분 요청 시각
        self.day = None
        self.today_count = 0
        self.lock = threading.Lock()

    def _check_day(self, now):
        today = datetime.fromtimestamp(now, KST).date()
        if today != self.day:
            self.day, self.today_count = today, 0
        if self.today_count >= self.per_day:
            raise LimitExceeded("오늘 준비된 AI 사용 횟수를 모두 썼습니다. 내일 다시 이용해 주세요.")

    def use_extra(self):
        """이미 허락받은 작업이 AI를 더 부를 때 쓴다. 하루 횟수만 센다."""
        with self.lock:
            self._check_day(self.clock())
            self.today_count += 1

    def use(self, visitor):
        """한 번 사용한다. 한도를 넘으면 세지 않고 LimitExceeded를 발생시킨다."""
        with self.lock:
            now = self.clock()
            self._check_day(now)
            for key in list(self.recent):
                times = self.recent[key]
                while times and now - times[0] >= 60:
                    times.popleft()
                if not times:
                    del self.recent[key]

            times = self.recent.get(visitor, deque())
            if len(times) >= self.per_minute:
                wait = int(60 - (now - times[0])) + 1
                raise LimitExceeded(f"AI는 1분에 {self.per_minute}번까지 쓸 수 있습니다. {wait}초 뒤에 다시 시도해 주세요.")
            times.append(now)
            self.recent[visitor] = times
            self.today_count += 1
