"""Strategic Life Portfolio plotting tool.

Collects importance, satisfaction, and time-invested ratings across a set of
metrics grouped into strategic life areas (SLAs), then renders a 2-D scatter
plot in which bubble size encodes the fraction of a week spent on each metric.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final, Iterable, Mapping, Sequence

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# adjustText < 1.2 references ``numpy.Inf``, which NumPy 2.0 removed. Restore
# the alias before importing so older pinned versions stay usable. Remove
# this shim once ``adjustText`` is upgraded to >= 1.2.
if not hasattr(np, "Inf"):
    np.Inf = np.inf  # type: ignore[attr-defined]

from adjustText import adjust_text  # noqa: E402  (after the np shim above)
from matplotlib.lines import Line2D


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

OUTPUT_DIR: Final[Path] = Path(__file__).resolve().parent / "output"

SLA_COLORS: Final[Mapping[str, str]] = {
    "Relationships": "#ff8080",
    "Body, mind, & spirituality": "#8080ff",
    "Community & society": "#80c080",
    "Job, learning, & finances": "#ffff80",
    "Interests & entertainment": "#c080c0",
    "Personal care": "#bfbfbf",
}

METRIC_TO_SLA: Final[Mapping[str, str]] = {
    "Significant other": "Relationships",
    "Family": "Relationships",
    "Friendship": "Relationships",
    "Physical health/sports": "Body, mind, & spirituality",
    "Spirituality/faith": "Body, mind, & spirituality",
    "Mental health/mindfulness": "Body, mind, & spirituality",
    "Community/citizenship": "Community & society",
    "Societal engagement": "Community & society",
    "Job/career": "Job, learning, & finances",
    "Education/learning": "Job, learning, & finances",
    "Finances": "Job, learning, & finances",
    "Hobbies/interests": "Interests & entertainment",
    "Online entertainment": "Interests & entertainment",
    "Offline entertainment": "Interests & entertainment",
    "Physiological needs": "Personal care",
    "Activities of daily living": "Personal care",
}

MINUTES_PER_WEEK: Final[int] = 7 * 24 * 60
BUBBLE_SIZE_SCALE: Final[float] = 12_000.0
RATING_MIN: Final[float] = 0.0
RATING_MAX: Final[float] = 10.0
RATING_MID: Final[float] = (RATING_MIN + RATING_MAX) / 2
CSV_FIELDS: Final[tuple[str, ...]] = ("metric", "importance", "satisfaction", "time_minutes")

_TIME_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?\s*$"
)


# ---------------------------------------------------------------------------
# Domain types
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MetricEntry:
    """One row of user input describing a single life metric.

    Attributes:
        metric: The metric name. Must be a key of ``METRIC_TO_SLA``.
        importance: Self-rated importance on ``[RATING_MIN, RATING_MAX]``.
        satisfaction: Self-rated satisfaction on ``[RATING_MIN, RATING_MAX]``.
        time_minutes: Minutes invested in the metric over a typical week.
    """

    metric: str
    importance: float
    satisfaction: float
    time_minutes: int


class InvalidTimeInputError(ValueError):
    """Raised when a duration string cannot be parsed."""


# ---------------------------------------------------------------------------
# Input parsing
# ---------------------------------------------------------------------------


def parse_time_to_minutes(time_str: str) -> int:
    """Parse a duration string into total minutes.

    Accepts forms such as ``"1h30m"``, ``"45m"``, ``"2h"``, or a bare integer
    hours value such as ``"2"``.

    Args:
        time_str: The raw user input.

    Returns:
        Total number of minutes represented by ``time_str``.

    Raises:
        InvalidTimeInputError: If the string matches none of the accepted forms.
    """
    cleaned = time_str.lower().strip()
    if not cleaned:
        raise InvalidTimeInputError("Time string is empty.")

    if cleaned.isdecimal():
        return int(cleaned) * 60

    match = _TIME_PATTERN.fullmatch(cleaned)
    if match is None or not any(match.groups()):
        raise InvalidTimeInputError(f"Cannot parse time string: {time_str!r}")

    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    return hours * 60 + minutes


def prompt_float_in_range(prompt: str, lo: float, hi: float) -> float:
    """Prompt the user repeatedly until a float in ``[lo, hi]`` is given.

    Args:
        prompt: Text shown to the user.
        lo: Minimum accepted value (inclusive).
        hi: Maximum accepted value (inclusive).

    Returns:
        The validated float value.
    """
    while True:
        raw = input(prompt)
        try:
            value = float(raw)
        except ValueError:
            print("Invalid input. Please enter a numerical value.", file=sys.stderr)
            continue
        if lo <= value <= hi:
            return value
        print(f"Please enter a value between {lo} and {hi}.", file=sys.stderr)


def prompt_time(metric: str) -> int:
    """Prompt for a weekly duration until a parseable value is given."""
    while True:
        raw = input(f"  Time invested in {metric} (e.g. 1, 30m, 1h40m): ")
        try:
            minutes = parse_time_to_minutes(raw)
            if minutes > MINUTES_PER_WEEK:
                raise InvalidTimeInputError("A week contains at most 168 hours.")
            return minutes
        except InvalidTimeInputError as exc:
            print(f"Invalid time: {exc}. Try again.", file=sys.stderr)


def collect_entries(metric_to_sla: Mapping[str, str]) -> list[MetricEntry]:
    """Walk the user through every metric, grouped by SLA, and gather inputs.

    Args:
        metric_to_sla: Ordered mapping from metric name to its SLA grouping.
            Iteration order determines prompt order; consecutive metrics that
            share an SLA print a single SLA header.

    Returns:
        A list of validated :class:`MetricEntry` objects, one per metric.
    """
    entries: list[MetricEntry] = []
    current_sla: str | None = None
    for metric, sla in metric_to_sla.items():
        if sla != current_sla:
            current_sla = sla
            print(f"\nStrategic life area (SLA): {sla}")
        importance = prompt_float_in_range(
            f"  Importance of {metric} ({RATING_MIN:g}-{RATING_MAX:g}): ",
            RATING_MIN,
            RATING_MAX,
        )
        satisfaction = prompt_float_in_range(
            f"  Satisfaction with {metric} ({RATING_MIN:g}-{RATING_MAX:g}): ",
            RATING_MIN,
            RATING_MAX,
        )
        time_minutes = prompt_time(metric)
        entries.append(MetricEntry(metric, importance, satisfaction, time_minutes))
    return entries


def load_entries(path: Path) -> list[MetricEntry]:
    """Read one CSV snapshot using the built-in metric names."""
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        if sorted(reader.fieldnames or []) != sorted(CSV_FIELDS):
            raise ValueError(f"Expected CSV columns: {', '.join(CSV_FIELDS)}.")

        entries = []
        seen = set()
        for row in reader:
            location = f"CSV line {reader.line_num}"
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"{location}: expected four fields.")
            metric = row["metric"].strip()
            if metric not in METRIC_TO_SLA:
                raise ValueError(f"{location}: unknown metric {metric!r}.")
            if metric in seen:
                raise ValueError(f"{location}: duplicate metric {metric!r}.")

            ratings = {}
            for field in ("importance", "satisfaction"):
                try:
                    value = float(row[field])
                except ValueError:
                    raise ValueError(f"{location}: {field} must be a number from 0 to 10.") from None
                if not RATING_MIN <= value <= RATING_MAX:
                    raise ValueError(f"{location}: {field} must be a number from 0 to 10.")

                ratings[field] = value

            minutes = row["time_minutes"].strip()
            if not minutes.isdecimal() or int(minutes) > MINUTES_PER_WEEK:
                raise ValueError(f"{location}: time_minutes must be a whole number from 0 to {MINUTES_PER_WEEK}.")

            entries.append(MetricEntry(metric, ratings["importance"], ratings["satisfaction"], int(minutes)))
            seen.add(metric)

    if not entries:
        raise ValueError("CSV must contain at least one metric.")
    return entries


def summarize(data: pd.DataFrame) -> pd.DataFrame:
    """Rank metrics by the difference between importance and satisfaction."""
    return data.assign(
        Area=data["Metric"].map(METRIC_TO_SLA),
        Gap=(data["Importance"] - data["Satisfaction"]).round(10),
        Hours_per_week=(data["Time"] / 60).round(2),
    ).sort_values(["Gap", "Importance", "Metric"], ascending=[False, False, True])[
        ["Metric", "Area", "Importance", "Satisfaction", "Gap", "Hours_per_week"]
    ]


# ---------------------------------------------------------------------------
# Plotting
# ---------------------------------------------------------------------------


def entries_to_dataframe(entries: Iterable[MetricEntry]) -> pd.DataFrame:
    """Convert metric entries to a DataFrame sorted by time descending.

    Larger bubbles are drawn first so smaller ones stay readable on top.
    """
    df = pd.DataFrame(
        [
            {
                "Metric": e.metric,
                "Importance": e.importance,
                "Satisfaction": e.satisfaction,
                "Time": e.time_minutes,
            }
            for e in entries
        ]
    )
    return df.sort_values("Time", ascending=False).reset_index(drop=True)


def plot_portfolio(
    data: pd.DataFrame,
    *,
    sla_colors: Mapping[str, str],
    metric_to_sla: Mapping[str, str],
    title: str = "Strategic Life Portfolio",
) -> plt.Figure:
    """Render the importance/satisfaction bubble plot.

    Args:
        data: DataFrame with columns ``Metric``, ``Importance``, ``Satisfaction``,
            ``Time`` (minutes per week).
        sla_colors: Map from SLA name to a matplotlib color string.
        metric_to_sla: Map from metric name to its SLA grouping.
        title: Figure title.

    Returns:
        The configured matplotlib :class:`~matplotlib.figure.Figure`. The
        caller owns the figure and is responsible for saving/showing/closing it.
    """
    fig, ax = plt.subplots(figsize=(11, 8))
    fig.subplots_adjust(left=0.09, right=0.97, top=0.90, bottom=0.25)
    ax.set(
        xlim=(RATING_MIN - 0.4, RATING_MAX + 0.4),
        ylim=(RATING_MIN - 0.4, RATING_MAX + 0.4),
        xlabel="Satisfaction (0–10)",
        ylabel="Importance (0–10)",
        title=title,
    )
    ax.title.set_fontweight("bold")
    ax.set_xticks(range(0, 11, 2))
    ax.set_yticks(range(0, 11, 2))
    ax.set_axisbelow(True)
    ax.grid(color="#e7ebee")
    ax.axvline(RATING_MID, color="#687880", linestyle="--", linewidth=1)
    ax.axhline(RATING_MID, color="#687880", linestyle="--", linewidth=1)

    labels: list[plt.Text] = []
    used_areas = set()
    for row in data.itertuples(index=False):
        area = metric_to_sla[row.Metric]
        used_areas.add(area)
        if row.Time:
            ax.scatter(
                row.Satisfaction, row.Importance, s=row.Time / MINUTES_PER_WEEK * BUBBLE_SIZE_SCALE,
                color=sla_colors[area], edgecolors="#263746", linewidth=0.7,
            )
        else:
            ax.scatter(row.Satisfaction, row.Importance, marker="x", s=30, color=sla_colors[area])
        align_right = row.Satisfaction > 7.5
        offset = 0.26 + 1.6 * (row.Time / MINUTES_PER_WEEK) ** 0.5
        labels.append(ax.text(
            row.Satisfaction + (-offset if align_right else offset), row.Importance + 0.10,
            row.Metric, ha="right" if align_right else "left", va="center",
            fontsize=8.5, color="#182c3a",
        ))

    adjust_text(
        labels, ax=ax, iter_lim=300, force_pull=(0, 0),
        target_x=data["Satisfaction"], target_y=data["Importance"],
        x=data["Satisfaction"], y=data["Importance"],
        arrowprops={"arrowstyle": "-", "color": "#687880", "lw": 0.65},
    )
    category_handles = [
        Line2D([], [], marker="o", linestyle="none", markerfacecolor=color, markeredgecolor="#263746", label=area)
        for area, color in sla_colors.items() if area in used_areas
    ]
    fig.legend(handles=category_handles, loc="lower center", bbox_to_anchor=(0.5, 0.10), ncols=3, frameon=False)
    time_handles = [
        Line2D([], [], marker="o", linestyle="none", markerfacecolor="none", markeredgecolor="#263746",
               markersize=(hours * 60 / MINUTES_PER_WEEK * BUBBLE_SIZE_SCALE) ** 0.5, label=f"{hours} h")
        for hours in (1, 5, 10)
    ]
    zero_handle = Line2D([], [], marker="x", linestyle="none", color="#263746", label="0 h")
    fig.legend(
        handles=[zero_handle, *time_handles], title="Time per week", loc="lower center",
        bbox_to_anchor=(0.5, 0.015), ncols=4, frameon=False, handletextpad=0.8, columnspacing=2.8,
    )
    return fig


def save_figure(fig: plt.Figure, output_dir: Path, name: str) -> Path:
    """Save ``fig`` to ``output_dir/name`` and return the resulting path.

    A ``.png`` suffix is appended if ``name`` has no extension. The output
    directory is created if it does not already exist.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / (name if Path(name).suffix else f"{name}.png")
    fig.savefig(target, dpi=150)
    return target


# ---------------------------------------------------------------------------
# Demo data
# ---------------------------------------------------------------------------

DEMO_ENTRIES: Final[Sequence[MetricEntry]] = (
    MetricEntry("Significant other", 8.0, 3.0, 840),
    MetricEntry("Family", 9.0, 4.0, 420),
    MetricEntry("Friendship", 7.0, 3.0, 210),
    MetricEntry("Physical health/sports", 5.0, 5.0, 420),
    MetricEntry("Spirituality/faith", 4.0, 4.0, 210),
    MetricEntry("Mental health/mindfulness", 2.0, 6.0, 45),
    MetricEntry("Community/citizenship", 3.0, 3.0, 420),
    MetricEntry("Societal engagement", 2.0, 2.0, 210),
    MetricEntry("Job/career", 8.0, 7.0, 840),
    MetricEntry("Education/learning", 7.0, 6.0, 420),
    MetricEntry("Finances", 9.0, 8.0, 420),
    MetricEntry("Hobbies/interests", 6.0, 5.0, 420),
    MetricEntry("Online entertainment", 1.0, 4.0, 840),
    MetricEntry("Offline entertainment", 4.0, 3.0, 420),
    MetricEntry("Physiological needs", 7.0, 2.0, 420),
    MetricEntry("Activities of daily living", 8.0, 7.0, 420),
)


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def print_welcome() -> None:
    """Print the welcome banner and today's date."""
    today = datetime.today().strftime("%d/%m/%Y")
    print("\nWelcome to Strategic Life Portfolio!")
    print(f"\nToday is {today}")


def prompt_name() -> str:
    """Prompt for the user's name, falling back to ``'Anonymous'`` if blank."""
    return input("\nEnter your name: ").strip() or "Anonymous"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Strategic Life Portfolio plotter."
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--interactive",
        action="store_true",
        help="Prompt for every metric instead of using the built-in demo data.",
    )
    source.add_argument("--input", type=Path, help="Read ratings from a CSV snapshot.")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR, help="Directory for the chart.")
    parser.add_argument("--summary-csv", type=Path, help="Save the ranked scores to this CSV file.")
    parser.add_argument(
        "--name",
        default=None,
        help="Output filename (default: input stem, interactive name, or Anonymous).",
    )
    parser.add_argument(
        "--no-show",
        action="store_true",
        help="Save the figure without opening an interactive window.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Program entry point.

    Returns:
        Process exit code (``0`` on success).
    """
    args = parse_args(argv)
    print_welcome()

    try:
        if args.interactive:
            name = args.name or prompt_name()
            entries: Sequence[MetricEntry] = collect_entries(METRIC_TO_SLA)
        elif args.input:
            name = args.name or args.input.stem
            entries = load_entries(args.input)
        else:
            name = args.name or "Anonymous"
            entries = DEMO_ENTRIES

        if Path(name).name != name or name in (".", ".."):
            raise ValueError("Name must be a filename. Use --output-dir for the directory.")
        data = entries_to_dataframe(entries)
        summary = summarize(data)
        chart_name = name if Path(name).suffix else f"{name}.png"
        chart_path = (args.output_dir / chart_name).resolve()
        if args.input and chart_path == args.input.resolve():
            raise ValueError("Choose a different path for the chart and input CSV.")
        if args.summary_csv:
            if args.summary_csv.resolve() == chart_path:
                raise ValueError("The chart and summary require different output paths.")
            if args.input and args.summary_csv.resolve() == args.input.resolve():
                raise ValueError("Choose a different path for the summary and input CSV.")
        fig = plot_portfolio(data, sla_colors=SLA_COLORS, metric_to_sla=METRIC_TO_SLA)
        try:
            out_path = save_figure(fig, args.output_dir, name)
            if args.summary_csv:
                args.summary_csv.parent.mkdir(parents=True, exist_ok=True)
                summary.to_csv(args.summary_csv, index=False)
                print(f"Saved summary to {args.summary_csv}")
            if not args.no_show:
                plt.show()
        finally:
            plt.close(fig)
    except (ValueError, OSError, csv.Error, EOFError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    print(f"Saved chart to {out_path}")
    positive_gaps = summary.loc[summary["Gap"].gt(0), ["Metric", "Gap", "Hours_per_week"]].head(3)
    if positive_gaps.empty:
        print("No importance rating exceeds its satisfaction rating.")
    else:
        print("\nLargest gaps between importance and satisfaction")
        print(positive_gaps.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
