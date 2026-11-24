# samt

**Your coding agent says it is done. samt checks whether it really is.**

<img src="https://raw.githubusercontent.com/aiEng-Omar/samt/main/docs/images/caught.svg" alt="The samt window. The agent's notes say save() is done. The code has no save(). samt shows CONTRADICTED in red." width="100%">

*The agent's notes say `save()` is done. The code has no `save()`. samt says so, in red.*

## Start

```sh
pip install samt
```

Then, in your project's folder:

```sh
samt
```

samt opens a window and asks a few questions.
First, an API key, for the steps that use an AI model.
No key? Press Enter and go on. The free checks work from the first minute.
Then samt writes two small files: one for your goal, one for your agent's notes.
Keep the window open beside your editor while your agent works.
It works with any coding agent that writes to your files; Claude Code, Codex CLI, Gemini CLI and Copilot CLI also hear from samt when they stop.

You need Python 3.12 or newer, on Linux, macOS or Windows.
If you use uv, `uvx samt` does the same without an install.

## How it works

Describe your project in a sentence, and samt drafts the goal.
The goal is a short list of what must be true when the work is done.
You read the draft, change what you like, and approve it.
You never have to write its format yourself.

The goal is kept in a file called `FINAL_RESULT.md`. One of its lines looks like this:

```markdown
## Phase 1 — Login
- `pytest tests/test_auth.py` passes and `src/auth.py` defines `def login`
```

Drafting uses an AI model and costs about a cent.
Without a key, samt gives you the file to fill in yourself.

Your agent writes down what it finished, in `PROJECT_STATE.md`.

samt reads your code and checks each line itself.
It never takes the agent's word for anything.

Each line is **met** or **not met**.
When the agent's notes say a line is done and the code says it is not, samt says **CONTRADICTED**.
That is the case samt was built for.

The checks work in eleven languages; breaking a function on a copy and tests your agent never sees are Python only for now.

## What it catches

**A "done" that is not done.**
In a copy of Flask, a coding agent added `flask routes --json`.
Then we broke it on purpose: it printed an empty list.
The notes still said it was done.
samt ran the tests, saw them fail, and said CONTRADICTED.
No AI model was used for that check.

**A test that does not test.**
samt can make a function fail on a throwaway copy of your project, then run its tests again.
If the tests still pass, they never really ran that function.
In Flask, `tests/test_cli.py` still passed with `run_command` broken.
We read the file: it only builds the command's settings and never runs its body.

**Something to look at again.**
samt has three reviewer agents. They read the change, and a fourth decides which findings to keep.
In an expense tracker built by a coding agent, the goal had a principle: the app makes no network request.
The agent added a feature that fetched exchange rates online.
samt's agents pointed at the exact line that called `urlopen`.
When the coding agent stopped, samt handed it the finding as "check this", never as an order.
The agent removed the fetch.
It was caught once the principle was written as a rule. While it said only "works offline", the agents let the fetch pass.

Your project itself is never changed. Breaking a function happens on a copy.

## What it costs

**Most checks are free.**
When a line names a command or a function in backticks, as above, plain code checks it.
No AI model is called, and nothing is spent.

**AI steps cost cents.**
Some steps use an AI model: drafting a goal, checking a line written in plain words, a review by the agents.
Each one says its price before it runs, and waits for your yes.
On Flask, the agents' whole review was 19 model calls and cost under 3 US cents.

**You can set a daily budget.**
If you let samt run steps on its own, it stays inside a daily amount you type.

AI steps need an API key.
OpenRouter is the default, and seven other providers work, or a model running on your own machine.
You paste the key once. It is kept outside your project, in your system's keychain where there is one.

## Does it work on real code?

**Flask.**
samt checked five functions in Flask's command-line code against their test file.
Three were really tested. Two were not, and we confirmed both by reading the tests.
Then a planted false "done" was caught, as above, with no model call.
[Details.](https://github.com/aiEng-Omar/samt/blob/main/docs/launch-notes.md#flask-2026-11-12)

**Rich.**
A coding agent added two export functions to Rich, while six existing behaviours had to keep working.
samt showed that the new tests really run the new code, and that all six behaviours held.
[Details.](https://github.com/aiEng-Omar/samt/blob/main/docs/launch-notes.md#rich-2026-11-14)

**Six libraries, 110 functions.**
click, Jinja, attrs, Werkzeug, more-itertools and FastAPI.
samt found two public functions that no test runs at all: `click.get_app_dir` and `jinja2.clear_caches`.
We confirmed both by breaking each one and running the library's whole test suite.
samt raised no false alarm.
[Details.](https://github.com/aiEng-Omar/samt/blob/main/docs/launch-notes.md#six-libraries-110-functions-2026-11-16)

## Built with Claude Code

samt was built by Claude Code (Opus and Sonnet), with samt watching it: since at least 2026-10-22, every commit but two, and every stop of the agent, went through samt's own checks.
The two were amends made with `--no-verify` on 2026-11-10, and PROJECT_STATE.md records them.
The log is in [PROJECT_STATE.md](https://github.com/aiEng-Omar/samt/blob/main/PROJECT_STATE.md).

## What samt does not do

- It does not write code or fix your project.
- It does not judge whether code is good. It checks what your goal says.
- It cannot stop an agent that is set on cheating, for example one that edits samt's own files.
  [What it does and does not catch.](https://github.com/aiEng-Omar/samt/blob/main/docs/guide.md#samt-and-an-agent-determined-to-cheat)

## More

The [guide](https://github.com/aiEng-Omar/samt/blob/main/docs/guide.md) has everything else:

- every command, and the window's keys;
- the three modes: samt asks before every AI step, or only for some, or runs on its own inside a budget;
- hooks for Claude Code, Codex CLI, Gemini CLI and Copilot CLI, so your agent hears from samt when it stops;
- the MCP server, so your agent can ask samt where the project stands;
- tests you approve and your agent never sees;
- how to measure a model on samt's sample projects before you trust it.

## The name

*Samt* (السَّمْت) is the Arabic root of "azimuth": the angle between where you are and where you are going.

## License

[MIT](https://github.com/aiEng-Omar/samt/blob/main/LICENSE). The picture at the top was made with Textual's screenshot of the window on a small sample project.
