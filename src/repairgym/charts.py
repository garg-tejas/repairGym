"""Draw the README charts as SVG from the result files."""

from pathlib import Path
from xml.sax.saxutils import escape

from repairgym import grading, records, repeats, report

# A static image on its own white surface, so it reads the same in light and dark themes.
SURFACE, INK, MUTED, GRID = "#ffffff", "#191919", "#666666", "#e4e4e4"
SERIES = ("#257de0", "#f47230")
WIDTH, LABELS, VALUES = 760, 200, 90
BAR, GAP, GROUP = 16, 2, 14
FONT = "system-ui, -apple-system, Segoe UI, sans-serif"


def text(x: float, y: float, content: str, color: str = INK, size: int = 12, **extra) -> str:
    attributes = "".join(f' {k.replace("_", "-")}="{v}"' for k, v in extra.items())
    return (
        f'<text x="{x:g}" y="{y:g}" fill="{color}" font-size="{size}"{attributes}>'
        f"{escape(content)}</text>"
    )


def bar_chart(
    title: str,
    note: str,
    groups: list[tuple[str, list[tuple]]],
    series: list[str] | None = None,
    footnote: str = "Lines are 95% Wilson intervals.",
) -> str:
    """Horizontal bars on a 0 to 100% axis.

    A value is (successes, total), drawn with its 95% Wilson interval, or a list of counts from
    repeated runs followed by the total, drawn as their mean with a line from lowest to highest.
    """
    span = WIDTH - LABELS - VALUES
    top = 76 if series else 56
    size = len(groups[0][1])
    height = top + len(groups) * (size * (BAR + GAP) + GROUP) + 40
    bottom = height - 40

    def x(share: float) -> float:
        return LABELS + share * span

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" '
        f'viewBox="0 0 {WIDTH} {height}" role="img" font-family="{FONT}">',
        f"<title>{escape(title)}</title>",
        f'<rect width="{WIDTH}" height="{height}" fill="{SURFACE}"/>',
        text(16, 26, title, size=15, font_weight=600),
        text(16, 44, note, MUTED),
    ]
    for position, name in enumerate(series or []):
        left = LABELS + position * 150
        parts.append(f'<rect x="{left}" y="56" width="10" height="10" fill="{SERIES[position]}"/>')
        parts.append(text(left + 16, 65, name))
    for tick in range(0, 101, 25):
        parts.append(
            f'<line x1="{x(tick / 100):g}" y1="{top}" x2="{x(tick / 100):g}" y2="{bottom}" '
            f'stroke="{GRID}"/>'
        )
        parts.append(text(x(tick / 100), bottom + 16, f"{tick}%", MUTED, text_anchor="middle"))
    y = top + GROUP / 2
    for label, values in groups:
        parts.append(text(LABELS - 10, y + size * (BAR + GAP) / 2 + 3, label, text_anchor="end"))
        for color, (successes, total) in zip(SERIES, values, strict=False):
            if isinstance(successes, list):
                share = repeats.mean(successes) / total
                low, high = min(successes) / total, max(successes) / total
                tip = f"{label}: {repeats.spread(successes)} of {total}"
                value = f"{repeats.mean(successes):.1f}/{total}"
            else:
                share = successes / total if total else 0
                low, high = report.wilson(successes, total)
                tip = f"{label}: {report.proportion(successes, total)}"
                value = f"{successes}/{total}"
            middle = y + BAR / 2
            parts.append(
                f'<rect x="{LABELS}" y="{y:g}" width="{share * span:.1f}" height="{BAR}" '
                f'fill="{color}"><title>{escape(tip)}</title></rect>'
            )
            parts.append(
                f'<path d="M{x(low):.1f} {middle - 4:g}v8M{x(low):.1f} {middle:g}H{x(high):.1f}'
                f'M{x(high):.1f} {middle - 4:g}v8" stroke="{INK}" stroke-width="1" fill="none"/>'
            )
            parts.append(text(WIDTH - VALUES + 10, middle + 4, value))
            y += BAR + GAP
        y += GROUP
    parts.append(text(LABELS, height - 8, footnote, MUTED, 11))
    return "\n".join([*parts, "</svg>"]) + "\n"


def install_chart(results: Path) -> str:
    cohorts = {
        "random, Oct 2023": "random-2023-10",
        "random, Oct 2026": "random-2026-10",
        "popular, 2023": "popular-2023",
        "popular, 2026": "popular-2026",
    }
    measure = "Dependencies installed, given an install file"
    groups = []
    for label, name in cohorts.items():
        repos = records.read(results / name / "repos.jsonl")
        audit = records.read(results / name / "audit.jsonl")
        groups.append((label, [report.measures(repos, audit)[measure]]))
    return bar_chart(
        "Older paper code installs less often",
        "Repositories with an install file whose dependencies installed in December 2026.",
        groups,
    )


def repair_chart(results: Path) -> str:
    tasks = records.read(results / "repair" / "tasks.jsonl")
    episodes = records.read(results / "repair" / "episodes.jsonl")
    counts = report.repaired_by_arm(tasks, episodes)
    models = sorted({model for model, _ in counts}, key=lambda m: -sum(counts[m, False]))
    groups = [
        (model.split("/")[-1].split(":")[0], [counts[model, False], counts[model, True]])
        for model in models
    ]
    return bar_chart(
        "Failed installs repaired, by model",
        "Same 50 tasks, 15 steps, one run each. Passing the check does not mean experiments run.",
        groups,
        ["without search", "with search"],
    )


def repeats_chart(results: Path) -> str:
    base, run_dir = results / "repair", results / "repeats"
    rows = repeats.summary(
        records.read(base / "tasks.jsonl"),
        *repeats.graded(base, run_dir),
        repeats.unscored(run_dir),
    )
    levels = (grading.LEVELS.index("check"), grading.LEVELS.index("constraints"))
    groups = [
        (
            row["model"].split("/")[-1].split(":")[0],
            [(row["counts"][i], row["tasks"]) for i in levels],
        )
        for row in rows
        if row["runs"]
    ]
    return bar_chart(
        "Repeated runs without search: mean of complete runs",
        "Same 50 tasks, 15 steps. Passing the check does not mean experiments run.",
        groups,
        ["passes the check", "+ declared limits hold"],
        "Lines go from the lowest to the highest run. They are not confidence intervals.",
    )


def write(results: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "install.svg").write_text(install_chart(results))
    (out / "repair.svg").write_text(repair_chart(results))
    if (results / "repeats" / "evidence.json").exists():
        (out / "repeats.svg").write_text(repeats_chart(results))
