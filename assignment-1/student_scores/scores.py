"""Fetch student test scores from an API, work out the averages and draw a bar chart.

Examples:
    python scores.py --serve-local                 # starts the bundled API and uses it
    python scores.py --url http://127.0.0.1:8000/api/students

Expected JSON: a list of {"id": 1, "name": "Aarav", "scores": {"Maths": 88, ...}}.
A score of null means the student was absent; it is left out of every average
instead of being counted as zero. Anything that is not a number from 0 to 100 is
rejected and reported.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean

import requests

OUTPUT = Path(__file__).with_name("output") / "scores_chart.png"

# Colours: one series, so one hue. Text and reference lines use neutral text inks.
BAR = "#257de0"
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"


@dataclass
class Report:
    class_average: float
    student_averages: dict[str, float]
    subject_averages: dict[str, float]
    top_student: str
    bottom_student: str
    skipped: list[str] = field(default_factory=list)


def fetch_students(url: str, timeout: float = 10) -> list[dict]:
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, list):
        raise ValueError("Expected a JSON list of students")
    return data


def _valid_score(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 100


def analyse(students: list[dict]) -> Report:
    all_scores: list[float] = []
    per_student: dict[str, float] = {}
    per_subject: dict[str, list[float]] = {}
    skipped: list[str] = []

    for s in students:
        name = str(s.get("name") or f"id {s.get('id', '?')}")
        scores = s.get("scores")
        if not isinstance(scores, dict):
            skipped.append(f"{name}: no scores object")
            continue
        valid = []
        for subject, value in scores.items():
            if value is None:
                skipped.append(f"{name} / {subject}: absent")
            elif not _valid_score(value):
                skipped.append(f"{name} / {subject}: invalid score {value!r}")
            else:
                valid.append(float(value))
                per_subject.setdefault(subject, []).append(float(value))
        if valid:
            per_student[name] = round(mean(valid), 1)
            all_scores.extend(valid)
        else:
            skipped.append(f"{name}: no valid scores")

    if not all_scores:
        raise ValueError("No valid scores in the data")

    ranked = sorted(per_student.items(), key=lambda kv: kv[1], reverse=True)
    return Report(
        class_average=round(mean(all_scores), 1),
        student_averages=dict(ranked),
        subject_averages={k: round(mean(v), 1) for k, v in per_subject.items()},
        top_student=ranked[0][0],
        bottom_student=ranked[-1][0],
        skipped=skipped,
    )


def _draw_bars(ax, labels: list[str], values: list[float], average: float, title: str) -> None:
    from matplotlib.patches import FancyBboxPatch, Rectangle

    n = len(labels)
    width = 0.56
    ax.set_xlim(-0.6, n - 0.4)
    ax.set_ylim(0, 106)
    ax.figure.canvas.draw()  # so the axes size in pixels is known

    # 4px rounded top, square base: a rounded box plus a plain rectangle over its bottom half.
    px_x = ax.bbox.width / (n - 0.4 + 0.6)
    px_y = ax.bbox.height / 106
    rx, ry = 4 / px_x, 4 / px_y
    for i, v in enumerate(values):
        x0 = i - width / 2
        ax.add_patch(FancyBboxPatch((x0, 0), width, v, boxstyle=f"round,pad=0,rounding_size={rx}",
                                    mutation_aspect=ry / rx, facecolor=BAR, edgecolor="none", zorder=2))
        ax.add_patch(Rectangle((x0, 0), width, max(v - ry, 0), facecolor=BAR, edgecolor="none", zorder=2))
        ax.text(i, v + 1.5, f"{v:g}", ha="center", va="bottom", fontsize=9, color=TEXT, zorder=4,
                bbox=dict(facecolor="white", edgecolor="none", pad=1))

    ax.axhline(average, color=TEXT_2, linewidth=1.5, linestyle=(0, (6, 4)), zorder=3)
    # Name and number sit just past the right end of the line, clear of every bar.
    ax.annotate(f"Class\naverage\n{average:g}", xy=(1, average), xycoords=("axes fraction", "data"),
                xytext=(6, 0), textcoords="offset points", ha="left", va="center",
                fontsize=9, color=TEXT_2, annotation_clip=False)

    ax.set_xticks(range(n), labels, fontsize=9, color=TEXT)
    ax.set_yticks(range(0, 101, 20))
    ax.tick_params(axis="y", colors=TEXT_2, labelsize=9, length=0)
    ax.tick_params(axis="x", length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#cccccc")
    ax.set_title(title, loc="left", fontsize=12, color=TEXT, pad=12)
    ax.set_ylabel("Average score (out of 100)", fontsize=9, color=TEXT_2)


def plot(report: Report, out_path: Path = OUTPUT) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_path.parent.mkdir(parents=True, exist_ok=True)
    n_students, n_subjects = len(report.student_averages), len(report.subject_averages)
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(14, 5.2), constrained_layout=True,
        gridspec_kw={"width_ratios": [n_students + 0.2, n_subjects + 0.2], "wspace": 0.08},
    )
    _draw_bars(ax1, list(report.student_averages), list(report.student_averages.values()),
               report.class_average, "Average score per student (highest to lowest)")
    _draw_bars(ax2, list(report.subject_averages), list(report.subject_averages.values()),
               report.class_average, "Average score per subject")
    ax2.set_ylabel("")
    fig.savefig(out_path, dpi=150, facecolor="white", bbox_inches="tight", pad_inches=0.2)
    plt.close(fig)
    return out_path


def print_report(report: Report) -> None:
    print(f"Class average: {report.class_average}")
    print(f"Top student: {report.top_student} ({report.student_averages[report.top_student]})")
    print(f"Needs support: {report.bottom_student} ({report.student_averages[report.bottom_student]})\n")
    print(f"{'Student':<10} {'Average':>7}  vs class")
    for name, avg in report.student_averages.items():
        diff = avg - report.class_average
        print(f"{name:<10} {avg:>7}  {diff:+.1f}")
    print("\nSubject averages: " + ", ".join(f"{k} {v}" for k, v in report.subject_averages.items()))
    if report.skipped:
        print("\nLeft out of the averages:")
        for item in report.skipped:
            print(f"  - {item}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", help="API endpoint that returns the students JSON")
    parser.add_argument("--serve-local", action="store_true", help="start the bundled mock API and use it")
    parser.add_argument("--out", default=str(OUTPUT), help="where to save the chart PNG")
    args = parser.parse_args(argv)

    server = None
    url = args.url
    if args.serve_local or not url:
        from mock_api import start_in_background
        server, url = start_in_background()
        print(f"Started local API at {url}\n")
    try:
        students = fetch_students(url)
        report = analyse(students)
    except (requests.RequestException, ValueError) as err:
        print(f"Could not load scores: {err}", file=sys.stderr)
        return 1
    finally:
        if server:
            server.shutdown()

    print_report(report)
    path = plot(report, Path(args.out))
    print(f"\nChart saved to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
