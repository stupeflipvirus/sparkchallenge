"""One chart for the project document: where transactions get resolved, and LLM volume."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .categorizer import LEVELS

# cheap levels in greys/blues, the paid level in Spark red
COLORS = ["#9AA5B1", "#1F3A5F", "#3D6A9E", "#6E9BC9", "#A9C6E6", "#E8B04B", "#D90514"]


def draw(rows, path):
    months = [r["mese"] for r in rows]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.8), gridspec_kw={"width_ratios": [3, 2]})
    bottom = [0.0] * len(rows)
    for lv, color in zip(LEVELS, COLORS):
        share = [r[lv] / r["transazioni"] * 100 for r in rows]
        ax1.bar(months, share, bottom=bottom, color=color, label=lv, width=0.6,
                edgecolor="white", linewidth=0.8)
        bottom = [b + s for b, s in zip(bottom, share)]
    ax1.set_ylabel("% delle transazioni")
    ax1.set_ylim(0, 100)
    ax1.set_title("A quale livello si risolve ogni transazione", loc="left", fontsize=12, weight="bold")
    handles, labels = ax1.get_legend_handles_labels()   # legend in the same order as the stack
    ax1.legend(handles[::-1], labels[::-1], loc="upper left", bbox_to_anchor=(1.0, 1.0),
               frameon=False, fontsize=9)

    llm = [r["esercenti_a_LLM"] for r in rows]
    bars = ax2.bar(months, llm, color="#D90514", width=0.6)
    ax2.bar_label(bars, padding=3, fontsize=10)
    ax2.set_title("Esercenti mandati all'LLM ogni mese", loc="left", fontsize=12, weight="bold")
    ax2.set_ylabel("esercenti (una volta sola ciascuno)")
    ax2.set_ylim(0, max(llm) * 1.2 if max(llm) else 1)

    for ax in (ax1, ax2):
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(length=0)
        ax.grid(axis="y", color="#E6E4E0", linewidth=0.8)
        ax.set_axisbelow(True)
    fig.text(0.01, 0.01, "Dati sintetici: mostrano il meccanismo, non le prestazioni reali.",
             fontsize=8, color="#5C5C5C")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path, dpi=160)
    plt.close(fig)
