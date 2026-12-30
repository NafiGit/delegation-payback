# delegation-payback

Coding agents can work alone or hand work to subagents. Splitting a task feels faster, but you rarely know whether it paid off in time, money or reliability.

delegation-payback compares runs of the same task under different strategies and flags **missed savings**: cases where another strategy would have been much cheaper or faster without failing. The idea is inspired by the Solo or Spawn benchmark (arXiv 2612.41716). This is an independent implementation, not that benchmark.

## Screenshots

![delegation-payback at the default 50% threshold, demo data only](screenshots/demo-default.png)

![delegation-payback at a 90% threshold, demo data only, missed-saving flags cleared](screenshots/demo-threshold-90.png)

## What it does

For each task it shows runs, success rate, mean time and mean cost per strategy, then gives a recommendation.

A strategy is flagged as a missed saving only if all of these hold:

1. It succeeded in every run.
2. It cut mean time **or** mean model cost by at least the threshold (default 50%) compared with the baseline.
3. It did not increase the other of the two.

The baseline is `free-choice` (the agent decides whether to delegate) if the task has it. Otherwise it is the strategy with the highest mean cost among those with at least one successful run.

## Web UI

Open `index.html` in a browser. It is a single file with no external assets. Paste or edit CSV data, click **Analyze**, and move the slider (10% to 90%) to change the threshold. It starts with demo data loaded; **Load demo data** restores it.

## CLI

Needs Python 3, standard library only.

```sh
python3 payback.py                              # analyses the bundled demo.csv
python3 payback.py runs.csv --threshold 0.3     # your data, 30% threshold
python3 -m unittest -v                          # tests
```

`--threshold` is a fraction above 0 and at most 1. Exit code is 0 when the analysis runs (whether or not anything is flagged) and 2 for unreadable or malformed input, with the line number in the message.

## CSV format

```csv
task,strategy,success,time_seconds,cost_usd
my-task,solo,1,205,0.29
my-task,parallel,0,150,0.61
```

| Column | Meaning |
| --- | --- |
| `task` | Task name. Rows with the same name are compared. |
| `strategy` | `free-choice`, `solo` or `parallel` |
| `success` | `1` or `0` |
| `time_seconds` | Wall time of the run, 0 or more |
| `cost_usd` | Model cost of the run, 0 or more. Include subagent costs. |

Put one run on each row. Blank lines are ignored. Comment lines are not supported.

## Demo data

`demo.csv`, which is also embedded in `index.html`, is **invented demo data**. It is not a measurement of any model, harness or benchmark. It shows a missed saving from parallel work, a task where spawning loses, a task where solo wins, and a task where a cheaper strategy is not flagged because it failed a run.

## Limits

- Only means are compared. There is no variance, confidence interval or significance test, so one outlier can change the result.
- Small samples are weak evidence. "Succeeded in every run" means little with one or two runs.
- You define success. The tool trusts the `success` column and does not judge output quality.
- Means include failed runs.
- Comparisons only make sense if model, harness, task and starting state are the same across strategies. The tool cannot check this.
