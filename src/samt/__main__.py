"""`python -m samt`: the same entry point as the `samt` console script.

Kept for anyone who runs Samt through an interpreter. The hooks `samt hooks
--install` writes no longer call it: they run the `samt` launcher they were
installed from, else the one on PATH, else `uvx` (`hooks.RESOLVE_ORDER`).
"""

from samt.cli import main

if __name__ == "__main__":
    main()
