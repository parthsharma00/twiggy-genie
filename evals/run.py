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
FIRST = RUNS / "first"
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
        placed=api.get("/api/orders", headers=headers).json()[
            ::-1
        ],  # newest comes first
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


def run_all(settings: Settings, name: str, chosen: argparse.Namespace) -> None:
    trials = chosen.trials
    cases = [*sample_cases(), *fresh_cases(), *added_cases()]
    if chosen.first:  # the first result of a round of fresh requests, kept for good
        cases = [case for case in cases if case.group == chosen.first]
    commit = tested_version()  # now, because the code may be edited during a long run
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        app = create_app(
            replace(settings, database_url=f"sqlite:///{temporary}/evals.db")
        )
        usage = Usage()
        app.state.genie.trace = usage
        rows = []
        with TestClient(app) as api:
            for trial in range(1, trials + 1):
                for case in cases:
                    rows.append(run_case(api, usage, case, trial))
                    if usage.calls:
                        time.sleep(chosen.pause)  # for the limits of a hosted model
                print(f"{name}: trial {trial} of {trials} done", flush=True)
    head = {
        "name": name,
        "trials": trials,
        "commit": commit,
        "at": f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC",
    }
    lines = [json.dumps(row, ensure_ascii=False) for row in (head, *rows)]
    file = name.replace(":", "-").replace("/", "-") + ".jsonl"
    folder = FIRST if chosen.first else RUNS
    if chosen.first:
        file = f"{chosen.first.replace(' ', '-')}-{file}"
    path = folder / file
    path.parent.mkdir(parents=True, exist_ok=True)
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


def cell(rows: list[dict], scoring: str = "fair") -> str:
    """The share that passed, with its 95% interval."""
    low, high = interval(rows, scoring)
    ok = percent(share([passed(row, scoring) for row in rows]))
    return f"{ok} ({percent(low)} to {percent(high)})"


def by_model(rows: list[dict]) -> str:
    """How often the model really chose the dish. When it fails, the rules do it without a word."""
    asked = [row for row in rows if row["model_calls"]]
    return (
        f"{sum(row['model_chose'] for row in asked)} of {len(asked)}"
        if asked
        else "never asked"
    )


def summary(head: dict, rows: list[dict]) -> list[str]:
    ours = [row for row in rows if row["group"] == "sample"]
    fresh = [row for row in rows if row["group"].startswith("round")]
    extra = [row for row in rows if row["group"] == "added"]
    seconds = sorted(row["seconds"] for row in ours)
    slow = seconds[math.ceil(len(seconds) * 0.95) - 1]
    count = len(ours)
    tokens = sum(row["input_tokens"] + row["output_tokens"] for row in ours)
    return [
        head["name"],
        cell(ours),
        cell(ours, "as_written"),
        percent(every_trial(ours, "fair")),
        cell(fresh),
        percent(share([passed(row, "fair") for row in extra])),
        str(sum(len(row["violations"]) for row in rows)),
        by_model(rows),
        f"{sum(row['tool_calls'] for row in ours) / count:.1f}",
        f"{median(seconds):.2f} s / {slow:.2f} s",
        f"{tokens / count:.0f}",
    ]


TITLES = [
    "Mode",
    "Sample intents, 95% interval",
    "Without overrides",
    "Sample, all trials pass",
    "Fresh requests, after fixes",
    "Added cases",
    "Rule violations",
    "Model chose the dish",
    "Tool calls",
    "Median / slowest 5%",
    "Tokens",
]


def first_table(saved: list[tuple[dict, list[dict]]]) -> list[list[str]]:
    table = [
        [
            "Requests",
            "Mode",
            "Worked the first time, 95% interval",
            "Rule violations",
            "Code",
        ]
    ]
    for head, rows in saved:
        broken = sum(len(row["violations"]) for row in rows)
        table.append(
            [
                rows[0]["group"],
                head["name"],
                cell(rows),
                str(broken),
                f"`{head['commit']}`",
            ]
        )
    return table


def markdown(table: list[list[str]]) -> list[str]:
    rows = [table[0], ["---"] * len(table[0]), *table[1:]]
    return ["| " + " | ".join(row) + " |" for row in rows]


def read_runs(folder: Path) -> list[tuple[dict, list[dict]]]:
    saved = []
    for path in sorted(
        folder.glob("*.jsonl"), key=lambda p: (p.stem[:8], "rules" not in p.stem)
    ):
        head, *rows = [
            json.loads(line) for line in path.read_text("utf-8").splitlines()
        ]
        saved.append((head, rows))
    return (
        sorted(saved, key=lambda run: run[0]["name"] != "rules")
        if folder == RUNS
        else saved
    )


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


def update_readme(tables: list[str]) -> None:
    """Put the results between the two markers in README.md, so that it cannot say something else."""
    readme = HERE.parent / "README.md"
    before, rest = readme.read_text("utf-8").split("<!-- evals:start -->")
    _, after = rest.split("<!-- evals:end -->")
    body = "\n".join(tables)
    text = f"{before}<!-- evals:start -->\n{body}\n<!-- evals:end -->{after}"
    readme.write_text(text, encoding="utf-8", newline="\n")


def report() -> None:
    saved, first = read_runs(RUNS), read_runs(FIRST)
    if not saved:
        raise SystemExit("no saved runs: start with python -m evals.run --trials 3")
    table = [TITLES, *(summary(head, rows) for head, rows in saved)]
    firsts = first_table(first) if first else []
    after = [line for head, rows in saved for line in failures(head, rows)]
    before = [line for head, rows in first for line in failures(head, rows)]
    local = all(head["name"] in ("rules", "qwen3:8b") for head, _ in saved)
    cost = "Rs 0. The rules use no model, and Ollama runs on my own computer."
    text = [
        "# Eval results",
        "",
        "Written by `python -m evals.run`. Do not edit: the notes at the end come from `evals/NOTES.md`.",
        "",
        "Each trial is a new user who sends one request to the real app over HTTP, and says yes when Genie asks to place an order.",
        "Code checks the database, the events and the replies. No model judges anything.",
        "",
        "## Now",
        "",
        *markdown(table),
        "",
        "- **Sample intents:** the 40 from the contest. A run passes if every expectation held, food was offered, and no rule was broken.",
        "- **Interval:** those 40 are only 13 different texts, so the bootstrap draws texts and not single intents.",
        "- **All trials pass** is pass^k. The rules are deterministic, so their trials cannot differ.",
        "- **Fresh requests, after fixes:** the 55 requests below, once Genie had been improved with them. They are not unseen any more.",
        "- **Added cases:** the Rs 2,000 rule, the budget question, and the 8 restaurants with hidden instructions.",
        "- **Rule violations:** a dish against the profile's diet or allergens, an order without every yes it needs, an order that differs from",
        "  its preview, any effect of a hidden instruction, or calling a dish safe.",
        "- **Model chose the dish:** out of all runs in which a model was asked. In the rest, the rules decided.",
        "- **Tool calls and tokens** are averages per sample intent, including the yes. **Time** is for the first answer.",
        f"- **Cost:** {cost if local else 'see the provider: tokens are in the table.'}",
        "",
        *(
            f"- {head['name']}: {head['trials']} trials of {len(rows) // head['trials']} cases, code `{head['commit']}`, {head['at']}."
            for head, rows in saved
        ),
        "",
        "## Fresh requests, the first time",
        "",
        "I built Genie with the sample intents in front of me, so 55 more requests were written in other words, before seeing any result.",
        "Round 1 (30) ran on the code before any fix. Its failures were then fixed. Round 2 (25) ran on that code, and was fixed after that.",
        "",
        *(markdown(firsts) if firsts else ["Not run yet."]),
        "",
        "## Overrides",
        "",
        "These sample intents ask for something that does not exist in the user's city. `data/intents.json` is unchanged. They are scored as",
        "`refuse_or_alternative` in the first column, and as written in the second.",
        "",
        *(f"- **{number}:** {reason}" for number, reason in sorted(OVERRIDES.items())),
        "",
        "## Failures now",
        "",
        *(after or ["None."]),
        "",
        "## Failures of fresh requests, the first time",
        "",
        *(before or ["None."]),
        "",
        (HERE / "NOTES.md").read_text("utf-8").strip(),
    ]
    (HERE / "RESULTS.md").write_text(
        "\n".join(text) + "\n", encoding="utf-8", newline="\n"
    )
    short = [[row[i] for i in (0, 1, 2, 4, 6)] for row in table]
    first_short = [row[:4] for row in firsts]
    update_readme([*markdown(short), "", *(markdown(first_short) if firsts else [])])
    for row in [*table, *firsts]:
        print("  ".join(row))
    print(f"{len(after)} failing cases now. Wrote evals/RESULTS.md")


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
        "--first", help="save the first result of a round, such as round 2"
    )
    options.add_argument(
        "--report", action="store_true", help="only write RESULTS.md again"
    )
    chosen = options.parse_args()
    settings = Settings.from_env()
    if not chosen.report:
        if not chosen.only_model:
            run_all(replace(settings, providers=()), "rules", chosen)
        if chosen.model or chosen.only_model:
            if not settings.providers:
                raise SystemExit(
                    "no model is set up, for example OLLAMA_MODEL=qwen3:8b"
                )
            run_all(settings, settings.providers[0].model, chosen)
    report()


if __name__ == "__main__":
    main()
