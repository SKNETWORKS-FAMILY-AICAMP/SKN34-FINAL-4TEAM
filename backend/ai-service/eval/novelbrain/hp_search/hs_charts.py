"""집계 JSON만 읽어 검색·인물 노출 그림을 그린다."""
import json
from pathlib import Path

import matplotlib.pyplot as plt

HERE = Path(__file__).resolve()
data = json.loads((HERE.parents[1] / 'results/hp-search.json').read_text(encoding='utf-8'))
out = HERE.parents[5] / 'docs/evaluation/assets/novelbrain'
out.mkdir(parents=True, exist_ok=True)
names = list(data['configs'])
ks = [5, 8, 10]
colors = plt.get_cmap('tab20').colors[::2] + plt.get_cmap('tab20').colors[1::2]

fig, axes = plt.subplots(2, 2, figsize=(12, 8), sharex=True, constrained_layout=True)
recall_max = max(data['metrics'][task]['independent'][name][str(k)]['all']['recall']
                 for task in ('writer', 'character_known') for name in data['metrics'][task]['independent'] for k in ks)
for row, (task, title) in enumerate((('writer', 'Writer'), ('character_known', 'Character: known events'))):
    for col, metric in enumerate(('recall', 'mrr')):
        axis = axes[row, col]
        for name in data['metrics'][task]['independent']:
            i = names.index(name)
            values = [data['metrics'][task]['independent'][name][str(k)]['all'][metric] for k in ks]
            axis.plot(ks, values, marker='o', linewidth=1.6, color=colors[i], label=name)
        axis.set(title=f'{title} · {metric.upper()}@K', xlabel='K', ylabel='Mean over all target questions', xticks=ks,
                 ylim=(0, min(1, max(.1, recall_max * 1.15))) if metric == 'recall' else (0, 1))
        axis.grid(alpha=.2)
handles = {}
for axis in (axes[0, 0], axes[1, 0]):
    for handle, label in zip(*axis.get_legend_handles_labels(), strict=True):
        handles[label] = handle
fig.legend(handles.values(), handles.keys(), loc='outside lower center', ncol=4, fontsize=8)
fig.savefig(out / 'hp-search-metrics.png', dpi=140)
plt.close(fig)

fig, axes = plt.subplots(1, 2, figsize=(12, 4.7), sharey=True, constrained_layout=True)
for axis, prefix, title in zip(axes, ('future', 'private'), ('Future information', 'Other character private memory'), strict=True):
    for name in data['exposure']:
        i = names.index(name)
        values = [data['exposure'][name][str(k)][f'{prefix}_questions'] / data['exposure'][name][str(k)]['questions'] for k in ks]
        axis.plot(ks, values, marker='o', linewidth=1.6, color=colors[i], label=name)
    axis.set(title=title, xlabel='K', ylabel='Questions with at least one exposed item / all questions', xticks=ks, ylim=(0, 1))
    axis.grid(alpha=.2)
fig.legend(*axes[0].get_legend_handles_labels(), loc='outside lower center', ncol=4, fontsize=8)
fig.savefig(out / 'hp-search-exposure.png', dpi=140)
plt.close(fig)
print('charts complete')
