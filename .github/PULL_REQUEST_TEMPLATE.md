## What this changes

<!-- One or two sentences, and why. If it fixes an issue, "Fixes #NN". -->

## Which gate you ran

<!-- Name the command and paste the counts before and after. main is not clean
     yet, so "no new findings" is the bar. The regression suite is gitignored:
     say what you ran, clicked or asked in IronM, and what came back. -->

- [ ] `uv run ruff check ironm_agent`
- [ ] `uv run mypy`
- [ ] `node --check ironm_agent/web/app.js` — required for anything touching `ironm_agent/web/`
- [ ] Ran IronM and tried the changed flow at phone width (~390 px); screenshots below for anything visible

## What it moves

<!-- Does a turn now call the model more often (each call adds 3–5 s)? New exercises,
     foods, images or text: where from, under what licence? "None" is a fine answer. -->
