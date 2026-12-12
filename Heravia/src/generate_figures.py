import csv
import os
import matplotlib.pyplot as plt
import numpy as np

os.makedirs("figures", exist_ok=True)

# Clean academic styling for IEEE double-column papers
plt.rcParams.update({
    "font.family": "serif",
    "font.size": 10,
    "axes.titlesize": 11,
    "axes.labelsize": 10,
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
    "legend.fontsize": 9,
    "figure.dpi": 300,
})

# Load ablation data
variants, zrr, decay, drift, oss, entropy = [], [], [], [], [], []
short_labels = ["Vector-Only\n(Baseline)", "+ Graph\nRRF", "+ Drift\nPenalty", "Full Heravia\n(+ Diversity)"]

with open("data/ablation_results.csv", "r", encoding="utf-8") as f:
    reader = csv.DictReader(f)
    for row in reader:
        variants.append(row["Variant"])
        zrr.append(float(row["ZRR (%)"]))
        decay.append(float(row["Decay (%)"]))
        drift.append(float(row["Mean Drift"]))
        oss.append(float(row["OSS (%)"]))
        entropy.append(float(row["Dev Entropy"]))

x = np.arange(len(short_labels))

# --- FIGURE 1: ZRR & Stale+Zombie Decay across Ablation Stages ---
fig, ax = plt.subplots(figsize=(6.5, 3.8))
width = 0.35
b1 = ax.bar(x - width / 2, zrr, width, label="Zombie Recommendation Rate (ZRR %)", color="#C0392B")
b2 = ax.bar(x + width / 2, decay, width, label="Stale + Zombie Decay Rate (%)", color="#E67E22")

ax.set_ylabel("Percentage of Top-5 Results (%)")
ax.set_title("Ablation Study: Elimination of Decayed & Retired Tool Recommendations")
ax.set_xticks(x)
ax.set_xticklabels(short_labels)
ax.set_ylim(0, max(decay) + 5)
ax.grid(axis="y", linestyle="--", alpha=0.4)
ax.legend(frameon=False)

for bars in (b1, b2):
    for bar in bars:
        h = bar.get_height()
        ax.annotate(f"{h:.1f}%", xy=(bar.get_x() + bar.get_width() / 2, h),
                    xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=8)

plt.tight_layout()
plt.savefig("figures/fig1_ablation_decay.png", dpi=300)
plt.close()

# --- FIGURE 2: Diversity (Shannon Entropy) & OSS Representation ---
fig, ax1 = plt.subplots(figsize=(6.5, 3.8))
bars = ax1.bar(x, entropy, width=0.45, color="#2980B9", alpha=0.85, label="Developer Shannon Entropy (bits)")
ax1.axhline(2.322, color="#2C3E50", linestyle=":", linewidth=1.2, label="Theoretical Max Entropy ($\\log_2 5 = 2.322$)")
ax1.set_ylabel("Developer Shannon Entropy (bits)", color="#2980B9")
ax1.set_ylim(1.8, 2.45)
ax1.set_xticks(x)
ax1.set_xticklabels(short_labels)
ax1.grid(axis="y", linestyle="--", alpha=0.4)

for bar in bars:
    h = bar.get_height()
    ax1.annotate(f"{h:.3f}", xy=(bar.get_x() + bar.get_width() / 2, h),
                 xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=8, color="#1F618D")

ax2 = ax1.twinx()
ax2.plot(x, oss, color="#27AE60", marker="o", linewidth=2, label="Open-Source Representation (%)")
ax2.set_ylabel("Open-Source Representation (%)", color="#27AE60")
ax2.set_ylim(65, 95)

ax1.set_title("Ablation Study: Ecosystem Diversity & Open-Source Representation")
lines1, labels1 = ax1.get_legend_handles_labels()
lines2, labels2 = ax2.get_legend_handles_labels()
ax1.legend(lines1 + lines2, labels1 + labels2, loc="lower right", frameon=True, facecolor="white", framealpha=0.9)

plt.tight_layout()
plt.savefig("figures/fig2_ablation_diversity.png", dpi=300)
plt.close()

# --- FIGURE 3: Mean Topological Drift Reduction ---
fig, ax = plt.subplots(figsize=(6.0, 3.5))
colors = ["#7F8C8D", "#5DADE2", "#1ABC9C", "#16A085"]
bars = ax.bar(x, drift, width=0.5, color=colors)
ax.set_ylabel("Mean Topological Drift Score $D(v)$")
ax.set_title("Mean Topological Drift in Top-5 Recommendations (N = 30 Queries)")
ax.set_xticks(x)
ax.set_xticklabels(short_labels)
ax.set_ylim(0, max(drift) * 1.2)
ax.grid(axis="y", linestyle="--", alpha=0.4)

for bar in bars:
    h = bar.get_height()
    ax.annotate(f"{h:.4f}", xy=(bar.get_x() + bar.get_width() / 2, h),
                xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=8)

plt.tight_layout()
plt.savefig("figures/fig3_drift_reduction.png", dpi=300)
plt.close()

print("[OK] Generated 3 IEEE figures in figures/:")
print("  - figures/fig1_ablation_decay.png")
print("  - figures/fig2_ablation_diversity.png")
print("  - figures/fig3_drift_reduction.png")