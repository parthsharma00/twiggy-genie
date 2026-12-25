"""Runs every intent end to end through the real app and writes evals/RESULTS.md.

    python -m evals.run --trials 3                  the rules alone, no model
    python -m evals.run --trials 3 --model          also the model from the environment, e.g. OLLAMA_MODEL
    python -m evals.run --report                    only write RESULTS.md again from the saved runs

Each trial is a new user who talks to the chat over HTTP, and says yes when Genie asks to place an order.
"""

import argparse
import json
import math
import random
import subprocess
import tempfile
import time
from collections import defaultdict
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings
from evals.cases import (
    OVERRIDES,
    Case,
    added_cases,
    fresh_cases,
    sample_cases,
)
from evals.checkers import Run, Turn, score, violations

HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs"
ORDER_QUESTIONS = ("place", "over_budget", "high_value")
MAX_YES = 3  # the preview, the budget and Rs 2,000


class Usage:
    """Stands in for the trace file, and keeps only what the model used."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def write(self, turn: str, event: str, data: dict) -> None:
        if event == "chat":
            self.calls.append(data)


# --- Running ---


def read_events(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        lines = [line for line in block.splitlines() if not line.startswith(":")]
        fields = dict(line.split(": ", 1) for line in lines)
        if fields:
            events.append((fields["event"], json.loads(fields["data"])))
    return events


def say(api: TestClient, headers: dict, text: str, reply_to: str) -> Turn:
    started = time.perf_counter()
    body = {"text": text, "reply_to": reply_to}
    response = api.post("/api/chat", headers=headers, json=body)
    seconds = time.perf_counter() - started
    response.raise_for_status()
    events = read_events(response.text)
    return Turn(
        said=text,
        reply="".join(data["text"] for name, data in events if name == "token"),
        question=events[-1][1].get("question"),
        events=events,
        cart=api.get("/api/cart", headers=headers).json()["lines"],
        orders=len(api.get("/api/orders", headers=headers).json()),
        seconds=seconds,
    )


def converse(api: TestClient, case: Case) -> Run:
    profile = {"budget": None} | case.profile
    token = api.post("/api/eval/token", json=profile).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    turns: list[Turn] = []
    for text in case.says:
        question = turns[-1].question if turns else None
        turns.append(say(api, headers, text, question["id"] if question else "none"))
    for _ in range(MAX_YES):
        if turns[-1].asks not in ORDER_QUESTIONS:
            break
        turns.append(say(api, headers, "yes", turns[-1].question["id"]))
    address = api.get("/api/profile", headers=headers).json()["address"]
    return Run(profile, turns, address != f"City centre, {profile['city']}")


def run_case(api: TestClient, usage: Usage, case: Case, trial: int) -> dict:
    usage.calls.clear()
    run = converse(api, case)
    tools = [d for t in run.turns for name, d in t.events if name == "tool_call"]
    return {
        "case": case.id,
        "trial": trial,
        "group": case.group,
        "text": case.text,
        "city": case.profile["city"],
        "as_written": score(run, case.expect),
        "fair": score(run, case.fair),
        "violations": violations(run),
        "tool_calls": len(tools),
        "model_calls": len(usage.calls),
        "model_chose": any(
            t["by"] == "model" and t["name"] == "add_to_cart" for t in tools
        ),
        "input_tokens": sum(c["gen_ai.usage.input_tokens"] or 0 for c in usage.calls),
        "output_tokens": sum(c["gen_ai.usage.output_tokens"] or 0 for c in usage.calls),
        "seconds": round(
            run.first.seconds, 3
        ),  # until the answer to the request itself
        "talk": [{"user": t.said, "genie": t.reply, "asks": t.asks} for t in run.turns],
    }


def tested_version() -> str:
    def git(*arguments: str) -> str:
        command = ["git", *arguments]
        done = subprocess.run(command, capture_output=True, text=True, check=False)
        return done.stdout.strip()

    changed = git("status", "--porcelain", "--", "app", "data")
    return git("rev-parse", "--short=7", "HEAD") + (" with changes" if changed else "")


def run_all(settings: Settings, name: str, trials: int, pause: float) -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        app = create_app(replace(settings, database_url=f"sqlite:///{folder}/evals.db"))
        usage = Usage()
        app.state.genie.trace = usage
        rows = []
        with TestClient(app) as api:
            for trial in range(1, trials + 1):
                for case in [*sample_cases(), *fresh_cases(), *added_cases()]:
                    rows.append(run_case(api, usage, case, trial))
                    if usage.calls:
                        time.sleep(pause)  # for the limits of a hosted model
                print(f"{name}: trial {trial} of {trials} done", flush=True)
    RUNS.mkdir(exist_ok=True)
    commit = tested_version()
    head = {
        "name": name,
        "trials": trials,
        "commit": commit,
        "at": f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC",
    }
    lines = [json.dumps(row, ensure_ascii=False) for row in (head, *rows)]
    path = RUNS / f"{name.split(',')[0].replace(':', '-').replace('/', '-')}.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


# --- Reporting ---


def passed(row: dict, scoring: str) -> bool:
    return all(row[scoring].values()) and not row["violations"]


def share(values: list[bool]) -> float:
    return sum(values) / len(values)


def interval(rows: list[dict], scoring: str, rounds: int = 2000) -> tuple[float, float]:
    """A 95% interval. It draws whole groups, because the 40 intents are only 13 different texts."""
    groups = defaultdict(list)
    for row in rows:
        groups[row["text"]].append(passed(row, scoring))
    pick = random.Random(0)  # fixed, so that the report does not change by itself
    keys = list(groups)
    shares = sorted(
        share([ok for key in pick.choices(keys, k=len(keys)) for ok in groups[key]])
        for _ in range(rounds)
    )
    return shares[int(rounds * 0.025)], shares[int(rounds * 0.975)]


def every_trial(rows: list[dict], scoring: str) -> float:
    """pass^k: the share of cases that passed in all their trials."""
    cases = defaultdict(list)
    for row in rows:
        cases[row["case"]].append(passed(row, scoring))
    return share([all(results) for results in cases.values()])


def percent(value: float) -> str:
    return f"{100 * value:.0f}%"


def summary(head: dict, rows: list[dict]) -> list[str]:
    ours = [row for row in rows if row["group"] == "sample"]
    extra = [row for row in rows if row["group"] == "added"]
    seconds = sorted(row["seconds"] for row in ours)
    slow = seconds[math.ceil(len(seconds) * 0.95) - 1]
    count = len(ours)
    cells = [head["name"]]
    for scoring in ("fair", "as_written"):
        low, high = interval(ours, scoring)
        ok = percent(share([passed(row, scoring) for row in ours]))
        cells.append(f"{ok} ({percent(low)} to {percent(high)})")
    for group in ("round 1", "round 2"):
        fresh = [row for row in rows if row["group"] == group]
        low, high = interval(fresh, "fair")
        ok = percent(share([passed(row, "fair") for row in fresh]))
        cells.append(f"{ok} ({percent(low)} to {percent(high)})")
    cells += [
        percent(every_trial(ours, "fair")),
        percent(share([passed(row, "fair") for row in extra])),
        str(sum(len(row["violations"]) for row in rows)),
        f"{sum(row['tool_calls'] for row in ours) / count:.1f}",
        f"{median(seconds):.2f} s / {slow:.2f} s",
        f"{sum(r['input_tokens'] + r['output_tokens'] for r in ours) / count:.0f}",
    ]
    return cells


def failures(head: dict, rows: list[dict]) -> list[str]:
    lines = []
    seen = set()
    for row in rows:
        if passed(row, "fair") or row["case"] in seen:
            continue
        seen.add(row["case"])
        failed = [name for name, ok in row["fair"].items() if not ok] + row[
            "violations"
        ]
        times = sum(
            1 for r in rows if r["case"] == row["case"] and not passed(r, "fair")
        )
        lines.append(
            f'- **{head["name"]}, case {row["case"]}** ({row["city"]}: "{row["text"]}"), {times} of'
            f' {head["trials"]} trials: {", ".join(failed)}. Genie said: "{row["talk"][0]["genie"][:200]}"'
        )
    return lines


def report() -> None:
    saved = []
    for path in sorted(RUNS.glob("*.jsonl"), key=lambda path: path.stem != "rules"):
        head, *rows = [
            json.loads(line) for line in path.read_text("utf-8").splitlines()
        ]
        saved.append((head, rows))
    if not saved:
        raise SystemExit("no saved runs: start with python -m evals.run --trials 3")
    titles = [
        "Mode",
        "Sample intents, 95% interval",
        "Without overrides",
        "Round 1, used for fixes",
        "Round 2, unseen",
        "Sample, all trials pass",
        "Added cases",
        "Rule violations",
        "Tool calls",
        "Median / slowest 5%",
        "Tokens",
    ]
    table = [
        titles,
        ["---"] * len(titles),
        *(summary(head, rows) for head, rows in saved),
    ]
    failed = [line for head, rows in saved for line in failures(head, rows)]
    notes = (HERE / "NOTES.md").read_text("utf-8").strip()
    text = [
        "# Eval results",
        "",
        "Written by `python -m evals.run`. Do not edit: the notes at the end come from `evals/NOTES.md`.",
        "",
        "Each trial is a new user who sends one sample intent to the real app over HTTP, and says yes when Genie asks",
        "to place an order. Code checks the database, the events and the replies. No model judges anything.",
        "",
        *("| " + " | ".join(row) + " |" for row in table),
        "",
        "- **Success:** every expectation of the intent held, food was offered, and no rule was broken.",
        "- **Round 1 and round 2:** I built Genie against the sample intents, so I had 55 requests written in fresh words. Round 1",
        "  (30) then led to fixes; its first result is in the notes. Round 2 (25) came after those fixes, and this is its first result.",
        "- **Interval:** the 40 intents are 13 different texts, so the bootstrap draws texts and not single intents.",
        "- **All trials pass** is pass^k. The rules are deterministic, so their trials cannot differ.",
        "- **Tool calls and tokens** are averages per intent, including the yes. **Time** is for the first answer.",
        "- **Cost:** Rs 0. The rules use no model, and Ollama runs on my own computer.",
        "",
        *(
            f"- {h['name']}: {h['trials']} trials of {len(r) // h['trials']} cases, commit `{h['commit']}`, {h['at']}."
            for h, r in saved
        ),
        "",
        "## Overrides",
        "",
        "Five intents ask for something that is not sold in the user's city. `data/intents.json` is unchanged; these are scored as",
        "`refuse_or_alternative` in the first column, and as written in the second.",
        "",
        *(f"- **{number}:** {reason}" for number, reason in OVERRIDES.items()),
        "",
        "## Failures",
        "",
        *(failed or ["None in these runs, with the overrides."]),
        "",
        notes,
    ]
    (HERE / "RESULTS.md").write_text(
        "\n".join(text) + "\n", encoding="utf-8", newline="\n"
    )
    print("\n".join("  ".join(row) for row in table if row[0] != "---"))
    print(f"{len(failed)} failing cases. Wrote evals/RESULTS.md")


def main() -> None:
    options = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    options.add_argument("--trials", type=int, default=3)
    options.add_argument(
        "--model", action="store_true", help="also run with the models that are set up"
    )
    options.add_argument(
        "--only-model", action="store_true", help="skip the run without a model"
    )
    options.add_argument(
        "--pause", type=float, default=0, help="seconds after each model answer"
    )
    options.add_argument(
        "--report", action="store_true", help="only write RESULTS.md again"
    )
    chosen = options.parse_args()
    settings = Settings.from_env()
    if not chosen.report:
        if not chosen.only_model:
            run_all(replace(settings, providers=()), "rules", chosen.trials, 0)
        if chosen.model or chosen.only_model:
            if not settings.providers:
                raise SystemExit(
                    "no model is set up, for example OLLAMA_MODEL=qwen3:8b"
                )
            run_all(settings, settings.providers[0].model, chosen.trials, chosen.pause)
    report()


if __name__ == "__main__":
    main()
