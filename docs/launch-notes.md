# Launch notes

Trials of Samt on real open-source projects before launch: what was run,
what Samt said, and what it got right and wrong.

## Rich (2026-11-14)

**Setup.** Rich, cloned fresh. The guided setup ran from its first screen
on an existing project. The goal was a review goal of ten classes. The
first check probed 6 of them and found all 6 load-bearing. The other 4
were not probed, because they were over the cap of six a run. None was
hollow.

**The work.** Claude Code (Haiku) built `Table.to_csv` and
`Table.to_markdown` under six guards. The probes showed that its tests
were real: each one depends on the code it names. All six guards held.

**The loop.** The conformance agent said that `to_markdown` escaped `\n`
and `\r\n` but not a bare `\r`, and it cited the line. The judge kept the
finding, and the stop hook delivered it to Haiku. Haiku checked it and
found that Rich's `Text` already strips `\r`, so that case cannot reach
the exporter. Haiku still added the replacement as a safeguard, with a
test.

This was a theoretical gap, not a bug a user could see. What it shows is
that the loop worked end to end: an agent raised a finding, the judge
kept it, the hook delivered it, and the coding agent checked it against
the code and acted on it.

**What the trial found in Samt.** Fixed on `fix/six-from-rich-trial`:

- Haiku reported that the stop hook had not run, but it had run at both
  stops. Claude Code shows the model the whole hook command beside a
  delivered finding, and the command's not-found branch read like a
  result. That branch now reads as a condition.
- The goal's last phase was all guards, so the scope agent never ran and
  the principles were never checked for drift. Scope now runs whenever
  the goal has principles and something has changed since the baseline.
- With ten classes and a cap of six, every check probed the same six.
  Checks now take turns, least recently probed first, and the check names
  the symbols it probes.
