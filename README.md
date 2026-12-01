<!--
# Change Log
- 2026-12-01: Added CSV inputs, a ranked summary, and a chart with scale and category legends.
-->

# Strategic Life Portfolio

A small Python tool for reviewing how you spend your time. Rate how important an activity is to you, how satisfied you are with it, and how much time you spend on it in a typical week. The chart makes it easier to spot activities that matter to you and feel less satisfying.

![Demo chart showing satisfaction on the horizontal axis, importance on the vertical axis, and time per week as bubble size](examples/demo.png)

## Run the demo

With Python 3.10 or later, run these commands from the repository folder.

```bash
python3 -m pip install -r requirements.txt
python3 strategic_life_plots.py --no-show
```

This saves the example chart to `output/Anonymous.png` and prints the three largest positive gaps. The ratings in the demo are illustrative.

## Use your own ratings

Copy [the demo CSV](examples/demo.csv) to `scratch/my-review.csv` and edit the values. Keep the four column names, use the listed activity names, and include only the rows you want to review. Importance and satisfaction can be any number from 0 to 10. Enter weekly time as whole minutes.

```bash
python3 strategic_life_plots.py --input scratch/my-review.csv --no-show --summary-csv output/my-review-summary.csv
```

The chart is saved as `output/my-review.png`. Use `--name` to change the filename or `--output-dir` to change the folder. To enter all the ratings at the terminal, run `python3 strategic_life_plots.py --interactive` instead. For weekly time, the prompts accept durations such as `45m` or `2h30m`. The `scratch/` and `output/` folders are ignored by Git.

## Read the chart and summary

- The upper left shows activities rated above 5 for importance and below 5 for satisfaction. The dashed lines mark the midpoint of each scale.
- Colors identify life areas. Bubble area is proportional to weekly time. An × marks zero hours.
- The summary ranks activities by **importance minus satisfaction**. A score of 9 for importance and 4 for satisfaction gives a gap of 5 points. Use the gap to decide what to reflect on. The right response could involve time, expectations, or something else entirely.
