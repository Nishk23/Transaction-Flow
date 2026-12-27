"""Isolate Moto in one process per client. No remote endpoint."""

import math
import os
import platform
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from uuid import uuid4

from scripts.generate import dataset
from scripts.local import api, dispatch, sandbox, upload


def measure(n):
    data = dataset(n)
    assert len(data) <= 10485760
    with sandbox() as s:
        start = time.perf_counter()
        status, job = api(token=uuid4().hex)
        assert status == 201
        created = time.perf_counter()
        msg = upload(s, job, data)
        dispatch(msg)
        before = time.perf_counter()
        result = api(job["job_id"])[1]
        end = time.perf_counter()
        assert result["summary"]["output_records"] == n
        dispatch(msg)
        assert api(job["job_id"])[1]["attempt_count"] == 1
        return [
            len(data),
            (created - start) * 1000,
            (end - before) * 1000,
            result["queue_wait_ms"],
            result["summary"]["processing_ms"],
            (end - start) * 1000,
        ]


def main():
    os.environ["LOCUST_SKIP_MONKEY_PATCH"] = "1"
    from locust.env import Environment

    env = Environment()
    env.create_local_runner()
    report = [
        f"# Local measurements on {platform.system()} {platform.machine()}, Python {platform.python_version()}",
        "",
        "Ten synthetic jobs per cell. Each latency triplet gives nearest-rank p50/p95/p99 in milliseconds. Small samples mean both tail values equal the maximum. Rates include sandbox setup and replay verification. Two API calls per job count toward RPS. A third verification call is excluded. Rows/s is aggregate wall throughput.",
        "",
        "|Rows|Bytes|Processes|Seconds|OK|Failed|API RPS|Rows/s|Create|Status|Queue proxy|Engine|End to end|",
        "|---:" * 13 + "|",
    ]
    for clients in [1, 2]:
        with ProcessPoolExecutor(clients) as pool:
            for n in [100, 1000, 10000, 100000]:
                start = time.perf_counter()
                results = []
                for future in [pool.submit(measure, n) for _ in range(10)]:
                    exc = future.exception()
                    values = future.result() if not exc else [0] * 6
                    env.events.request.fire(
                        request_type="LOCAL",
                        name=str(n),
                        response_time=values[-1],
                        response_length=values[0],
                        exception=exc,
                    )
                    if not exc:
                        results.append(values)
                seconds = time.perf_counter() - start
                ok = len(results)
                assert ok

                def stats(i, results=results, ok=ok):
                    a = sorted(r[i] for r in results)
                    return "/".join(
                        f"{a[math.ceil(q * ok) - 1]:.1f}" for q in [0.5, 0.95, 0.99]
                    )

                report.append(
                    f"|{n}|{results[0][0]}|{clients}|{seconds:.2f}|{ok}|{10 - ok}|{2 * ok / seconds:.2f}|{n * ok / seconds:.0f}|"
                    + "|".join(map(stats, range(1, 6)))
                    + "|"
                )
                Path("build").mkdir(exist_ok=True)
                with open("build/benchmark.md", "w") as f:
                    print("\n".join(report), file=f)
    assert env.stats.total.num_requests == 80 and not env.stats.total.num_failures
    env.runner.quit()
    print("80 jobs and 80 replays verified. Report in build/benchmark.md")


if __name__ == "__main__":
    main()
