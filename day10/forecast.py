#!/usr/bin/env python3
"""Create a temporal holdout forecast for paid daily sales."""

import argparse
import csv
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Iterable, List, Sequence, Tuple


TEST_FRACTION = 0.25
FORECAST_FIELDS = (
    "date",
    "actual_cents",
    "naive_cents",
    "seasonal_naive_cents",
    "naive_error_cents",
    "seasonal_naive_error_cents",
)


def dates_between(start: date, end: date) -> Iterable[date]:
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def load_daily_paid(database_path: Path) -> Tuple[List[date], List[int]]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT substr(created_at, 1, 10) AS day, SUM(amount_cents)
            FROM sales
            WHERE status = 'paid'
            GROUP BY day
            ORDER BY day
            """
        ).fetchall()

    if not rows:
        raise RuntimeError("No paid sales found")

    totals = {date.fromisoformat(str(day)): int(total) for day, total in rows}
    start = min(totals)
    end = max(totals)
    days = list(dates_between(start, end))
    values = [totals.get(day, 0) for day in days]
    return days, values


def mae(actual: Sequence[int], forecast: Sequence[int]) -> float:
    if not actual:
        raise RuntimeError("Cannot calculate MAE for an empty forecast")
    return sum(abs(a - f) for a, f in zip(actual, forecast)) / len(actual)


def write_forecasts(
    output_path: Path,
    days: Sequence[date],
    actual: Sequence[int],
    naive: Sequence[int],
    seasonal_naive: Sequence[int],
    test_start: int,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=FORECAST_FIELDS)
        writer.writeheader()
        for index in range(test_start, len(days)):
            writer.writerow(
                {
                    "date": days[index].isoformat(),
                    "actual_cents": actual[index],
                    "naive_cents": naive[index],
                    "seasonal_naive_cents": seasonal_naive[index],
                    "naive_error_cents": actual[index] - naive[index],
                    "seasonal_naive_error_cents": actual[index] - seasonal_naive[index],
                }
            )


def escape_xml(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def write_svg(
    output_path: Path,
    days: Sequence[date],
    actual: Sequence[int],
    naive: Sequence[int],
    seasonal_naive: Sequence[int],
    test_start: int,
) -> None:
    width, height = 1200, 620
    left, right, top, bottom = 90, 30, 40, 70
    plot_width = width - left - right
    plot_height = height - top - bottom
    maximum = max(actual)
    minimum = 0

    def x(index: int) -> float:
        if len(days) == 1:
            return float(left)
        return left + index * plot_width / (len(days) - 1)

    def y(value: int) -> float:
        return top + (maximum - value) * plot_height / (maximum - minimum)

    def points(indices: Sequence[int], values: Sequence[int]) -> str:
        return " ".join(f"{x(i):.1f},{y(values[i]):.1f}" for i in indices)

    all_indices = list(range(len(days)))
    test_indices = list(range(test_start, len(days)))

    test_x = x(test_start)
    svg = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<style>text{font-family:Arial,sans-serif}.axis{stroke:#cbd5e1}.grid{stroke:#e2e8f0}.label{fill:#334155;font-size:14px}.title{fill:#0f172a;font-size:22px;font-weight:bold}</style>',
    ]
    for tick in range(6):
        value = maximum * tick // 5
        y_pos = y(value)
        svg.append(f'<line x1="{left}" y1="{y_pos:.1f}" x2="{width-right}" y2="{y_pos:.1f}" class="grid"/>')
        svg.append(f'<text x="{left-12}" y="{y_pos+5:.1f}" text-anchor="end" class="label">{value/100:.0f}</text>')

    svg.append(f'<text x="{left}" y="24" class="title">Daily paid sales: actual and temporal holdout forecasts</text>')
    svg.append(f'<line x1="{left}" y1="{top}" x2="{left}" y2="{height-bottom}" class="axis"/>')
    svg.append(f'<line x1="{left}" y1="{height-bottom}" x2="{width-right}" y2="{height-bottom}" class="axis"/>')
    svg.append(f'<rect x="{test_x:.1f}" y="{top}" width="{width-right-test_x:.1f}" height="{plot_height}" fill="#eff6ff"/>')

    svg.append(f'<polyline fill="none" stroke="#0f172a" stroke-width="2.5" points="{points(all_indices, actual)}"/>')
    if test_indices:
        svg.append(
            f'<polyline fill="none" stroke="#2563eb" stroke-width="2" stroke-dasharray="7 5" '
            f'points="{points(test_indices, naive)}"/>'
        )
        svg.append(
            f'<polyline fill="none" stroke="#dc2626" stroke-width="2" stroke-dasharray="3 4" '
            f'points="{points(test_indices, seasonal_naive)}"/>'
        )

    for index in (0, test_start, len(days) - 1):
        if 0 <= index < len(days):
            svg.append(
                f'<text x="{x(index):.1f}" y="{height-bottom+28}" text-anchor="middle" class="label">'
                f'{escape_xml(days[index].isoformat())}</text>'
            )
    svg.append(
        f'<text x="{test_x+8:.1f}" y="{top+18}" class="label" fill="#1d4ed8">Holdout starts</text>'
    )
    svg.append('<line x1="90" y1="590" x2="150" y2="590" stroke="#0f172a" stroke-width="2.5"/>')
    svg.append('<text x="160" y="595" class="label">Actual</text>')
    svg.append('<line x1="240" y1="590" x2="300" y2="590" stroke="#2563eb" stroke-width="2" stroke-dasharray="7 5"/>')
    svg.append('<text x="310" y="595" class="label">Yesterday (Naive)</text>')
    svg.append('<line x1="470" y1="590" x2="530" y2="590" stroke="#dc2626" stroke-width="2" stroke-dasharray="3 4"/>')
    svg.append('<text x="540" y="595" class="label">7-day seasonal Naive</text>')
    svg.append('<text x="18" y="220" transform="rotate(-90 18 220)" class="label">Paid sales (руб.)</text>')
    svg.append("</svg>")
    output_path.write_text("\n".join(svg) + "\n", encoding="utf-8")


def main() -> None:
    base_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=base_dir.parent / "day09" / "data" / "sales.db")
    parser.add_argument("--output-dir", type=Path, default=base_dir)
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error(f"Database not found: {args.database}. Run day09/load_data.py first.")

    days, actual = load_daily_paid(args.database)
    test_start = int(len(days) * (1 - TEST_FRACTION))
    test_start = max(7, test_start)
    test_actual = actual[test_start:]

    naive = [0] * len(days)
    seasonal_naive = [0] * len(days)
    for index in range(test_start, len(days)):
        naive[index] = actual[index - 1]
        seasonal_naive[index] = actual[index - 7]

    naive_mae = mae(test_actual, naive[test_start:])
    seasonal_nae = mae(test_actual, seasonal_naive[test_start:])

    args.output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.output_dir / "test_forecasts.csv"
    svg_path = args.output_dir / "forecast_plot.svg"
    summary_path = args.output_dir / "forecast_summary.txt"
    write_forecasts(csv_path, days, actual, naive, seasonal_naive, test_start)
    write_svg(svg_path, days, actual, naive, seasonal_naive, test_start)

    train_start = days[0].isoformat()
    train_end = days[test_start - 1].isoformat()
    test_end = days[-1].isoformat()
    summary = (
        "Scenario: paid daily sales; target = sum(amount_cents) per calendar day\n"
        f"Training: {train_start} to {train_end}\n"
        f"Temporal holdout: {days[test_start].isoformat()} to {test_end}\n"
        f"Holdout fraction: {TEST_FRACTION:.0%}\n"
        f"Naive MAE: {naive_mae:.2f} cents\n"
        f"Seasonal Naive MAE: {seasonal_nae:.2f} cents\n"
        f"Random split: not used\n"
        f"Test rows: {len(test_actual)}\n"
    )
    summary_path.write_text(summary, encoding="utf-8")
    print(summary, end="")
    print(f"Forecast CSV: {csv_path}")
    print(f"Forecast plot: {svg_path}")


if __name__ == "__main__":
    main()
