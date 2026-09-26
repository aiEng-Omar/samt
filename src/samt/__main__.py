"""`python -m samt`: the same entry point as the `samt` console script.

The hooks `samt hooks --install` writes call Samt this way -- through the
absolute path of the interpreter that installed them -- so they resolve on
the machine that installed them whether or not `samt` is on PATH.
"""

from samt.cli import main

if __name__ == "__main__":
    main()
