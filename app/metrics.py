import time
from collections import defaultdict
from typing import Dict, Tuple


class Metrics:
    def __init__(self):
        self.http_requests_total: Dict[Tuple[str, str], int] = defaultdict(int)
        self.webhook_requests_total: Dict[str, int] = defaultdict(int)

        # very simple latency buckets
        self.lat_buckets = [100, 500]
        self.lat_counts = defaultdict(int)
        self.lat_total_count = 0

    def observe_latency_ms(self, ms: int):
        self.lat_total_count += 1
        if ms <= self.lat_buckets[0]:
            self.lat_counts[100] += 1
        if ms <= self.lat_buckets[1]:
            self.lat_counts[500] += 1
        self.lat_counts["inf"] += 1

    def inc_http(self, path: str, status: str):
        self.http_requests_total[(path, status)] += 1

    def inc_webhook(self, result: str):
        self.webhook_requests_total[result] += 1

    def render(self) -> str:
        lines = []
        for (path, status), val in sorted(self.http_requests_total.items()):
            lines.append(f'http_requests_total{{path="{path}",status="{status}"}} {val}')

        for result, val in sorted(self.webhook_requests_total.items()):
            lines.append(f'webhook_requests_total{{result="{result}"}} {val}')

        # latency
        lines.append(f"request_latency_ms_bucket{{le=\"100\"}} {self.lat_counts[100]}")
        lines.append(f"request_latency_ms_bucket{{le=\"500\"}} {self.lat_counts[500]}")
        lines.append(f"request_latency_ms_bucket{{le=\"+Inf\"}} {self.lat_counts['inf']}")
        lines.append(f"request_latency_ms_count {self.lat_total_count}")

        return "\n".join(lines) + "\n"


metrics = Metrics()


class LatencyTimer:
    def __init__(self):
        self.start = time.perf_counter()

    def stop_ms(self) -> int:
        return int((time.perf_counter() - self.start) * 1000)
