import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def plot_benchmark_results(
    summary_path: str = "runs/benchmark_summary.json",
    output_path: str = "docs/benchmark_results.png",
) -> str:
    """Generate a presentation-ready Pass@1 vs Pass@3 bar chart from benchmark_summary.json."""
    with open(summary_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    labels = ["Overall"]
    pass1 = [data.get("pass_at_1_pct", 0.0)]
    pass3 = [data.get("pass_at_3_pct", 0.0)]

    for cat, stats in data.get("by_category", {}).items():
        labels.append(cat.replace("_", " ").title())
        pass1.append(stats.get("pass_at_1_pct", 0.0))
        pass3.append(stats.get("pass_at_3_pct", 0.0))

    x = list(range(len(labels)))
    width = 0.35

    fig, ax = plt.subplots(figsize=(10, 5.2))
    bars1 = ax.bar([i - width / 2 for i in x], pass1, width, label="Pass@1 (%)", color="#5b8cff")
    bars2 = ax.bar([i + width / 2 for i in x], pass3, width, label="Pass@3 Recovery (%)", color="#2dd4bf")

    ax.set_ylabel("Success Rate (%)")
    ax.set_title("Autonomous Test-Repair Benchmark: Pass@1 vs Pass@3")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=15, ha="right")
    ax.set_ylim(0, 112)
    ax.legend()
    ax.grid(axis="y", linestyle="--", alpha=0.3)

    for bar in [*bars1, *bars2]:
        h = bar.get_height()
        ax.annotate(
            f"{h:.0f}%",
            xy=(bar.get_x() + bar.get_width() / 2, h),
            xytext=(0, 3),
            textcoords="offset points",
            ha="center",
            fontsize=8,
        )

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    plt.close(fig)
    return output_path


if __name__ == "__main__":
    out = plot_benchmark_results()
    print(f"Saved chart to {out}")
