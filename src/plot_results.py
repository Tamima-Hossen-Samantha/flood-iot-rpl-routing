"""Step 5: read the traffic CSV and plot delivery ratio per sensor."""

import os
import pandas as pd
import matplotlib.pyplot as plt

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_PATH = os.path.join(PROJECT_ROOT, "data", "step4_traffic.csv")
OUT_PATH = os.path.join(PROJECT_ROOT, "data", "step5_delivery_ratio.png")


def main():
    if not os.path.exists(CSV_PATH):
        print(f"ERROR: {CSV_PATH} not found. Run traffic.py first.")
        return

    df = pd.read_csv(CSV_PATH)
    print(f"Loaded {len(df)} events from CSV.")
    print(f"Events: {df['event'].value_counts().to_dict()}")

    # Delivery ratio per sensor
    per_sensor = df.groupby("source_id")["event"].value_counts().unstack(fill_value=0)
    per_sensor["total"] = per_sensor.sum(axis=1)
    per_sensor["delivery_ratio"] = per_sensor.get("delivered", 0) / per_sensor["total"]
    per_sensor = per_sensor.sort_values("delivery_ratio")

    overall = (df["event"] == "delivered").sum() / len(df)
    print(f"\nOverall delivery ratio: {overall:.1%}")

    # Plot
    fig, ax = plt.subplots(figsize=(12, 6))
    colors = ["red" if r < 0.7 else "orange" if r < 0.9 else "green"
              for r in per_sensor["delivery_ratio"]]
    bars = ax.bar(per_sensor.index.astype(str),
                  per_sensor["delivery_ratio"] * 100,
                  color=colors, edgecolor="black")
    ax.axhline(overall * 100, color="blue", linestyle="--",
               label=f"Overall: {overall:.1%}")
    ax.set_xlabel("Sensor ID")
    ax.set_ylabel("Delivery ratio (%)")
    ax.set_title(f"MRHOF baseline — delivery ratio per sensor "
                 f"({len(df)} packets, 60 s run)")
    ax.set_ylim(0, 105)
    ax.legend()
    ax.grid(True, axis="y", alpha=0.3)
    for bar, ratio in zip(bars, per_sensor["delivery_ratio"]):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1,
                f"{ratio:.0%}", ha="center", fontsize=7)
    plt.tight_layout()
    plt.savefig(OUT_PATH, dpi=120)
    print(f"Saved chart to {OUT_PATH}")
    plt.show()


if __name__ == "__main__":
    main()