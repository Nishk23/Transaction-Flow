"""One local sandbox per submission. Only safe job metadata and results persist."""

import json
import re
from pathlib import Path

import click

from flow.engine import files
from scripts.local import demo, sandbox

root = Path(".local/jobs")


def record(jid: str) -> dict:
    if not re.fullmatch("[a-f0-9]{32}", jid):
        raise click.ClickException("Invalid job ID")
    path = root / jid / "job.json"
    if not path.is_file():
        raise click.ClickException("Unknown local job")
    return json.loads(path.read_text())


def history() -> list[dict]:
    return sorted(
        (record(p.parent.name) for p in root.glob("*/job.json")),
        key=lambda j: j["created_at"],
        reverse=True,
    )


@click.group()
def cli():
    """Run Transaction Flow on this computer with synthetic files."""


@cli.command()
@click.option(
    "--file",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    required=True,
)
def submit(file: Path):
    """Submit to a temporary Moto queue and wait for the worker."""
    with sandbox() as store:
        with file.open("rb") as stream:
            data = stream.read(store.maximum + 1)
        if not 0 < len(data) <= store.maximum:
            raise click.ClickException("File empty or over size limit")
        try:
            job, output = demo(store, data, file.name)
        except ValueError as exc:
            raise click.ClickException(
                "Use an ASCII filename ending in .csv or .jsonl"
            ) from exc
    target = root / job["job_id"]
    target.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, payload in output.items():
        (target / name).write_bytes(payload)
    (target / "job.json").write_text(json.dumps(job, indent=2))
    click.echo(f"{job['status']} {job['job_id']}")
    if job["status"] == "FAILED":
        raise click.ClickException(job["error_code"])
    click.echo(json.dumps(job["summary"], indent=2))


@cli.command("list")
def listing():
    """List local job snapshots, newest first."""
    for job in history():
        click.echo(f"{job['job_id']}  {job['status']}  {job['filename']}")


@cli.command()
@click.option("--job-id", required=True)
def status(job_id: str):
    """Read the final status of one local run."""
    click.echo(json.dumps(record(job_id), indent=2))


@cli.command()
@click.option("--job-id", required=True)
def download(job_id: str):
    """Copy the three result files into downloads."""
    if record(job_id)["status"] != "COMPLETED":
        raise click.ClickException("No results for failed job")
    target = Path("downloads") / job_id
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in files:
        (target / name).write_bytes((root / job_id / name).read_bytes())
    click.echo(target)


@cli.command()
def monitor():
    """Summarize locally recorded outcomes without remote telemetry."""
    jobs = history()
    rows = [job["summary"] for job in jobs if job["status"] == "COMPLETED"]
    click.echo(
        json.dumps(
            dict(
                jobs=len(jobs),
                completed=len(rows),
                failed=len(jobs) - len(rows),
                **{
                    key: sum(row[key] for row in rows)
                    for key in [
                        "total_records",
                        "output_records",
                        "invalid_records",
                        "duplicate_records",
                        "processing_ms",
                    ]
                },
            ),
            indent=2,
        )
    )
