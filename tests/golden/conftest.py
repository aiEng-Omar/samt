# Three golden projects carry a real tests/ directory that Samt runs under
# --run-tests. pytest would collect them too -- and planted_tests fails on
# purpose, flaky_tests on its first run. This file sits outside every project
# root, so no snapshot sees it.
collect_ignore = ["tested", "planted_tests", "flaky_tests"]
