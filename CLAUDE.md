# worktree-supervisor

A public Claude Code plugin (`plugins/wt`) and the marketplace that serves it. What it does and how it is used: `README.md`.

- Python standard library only, and it must run on Python 3.9.
- General code never names a tool. What a tool needs is a preset in `plugins/wt/adapters/`.
- Tests: `python3 -m unittest discover -s tests`. Plugin files: `claude plugin validate .`
- The repository is public: no names, paths or settings of a private project.
