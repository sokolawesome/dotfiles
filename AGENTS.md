# AGENTS.md

Personal dotfiles for Arch WSL, macOS and an Arch homelab. `bin/manage_df --profile <name>` reads `profiles/<name>.toml` and uses GNU Stow to link the selected packages. Later runs use the saved profile by default. Each package under `packages/` targets `~`.

- `bin/` goes to `~/.local/bin` when selected. It holds the Python CLI tools that the rules below are about.
- `homelab/` holds the qBittorrent on-finish hook.
- `packages/agents` owns the canonical shared skills. Select it with `packages/codex` so the session-start hook can load `adhd-bro`. Keep app-specific files in the `claude`, `codex` and `opencode` packages.
- `archive/arch-desktop/` holds settings from the retired Hyprland desktop.
- `inventory/<machine-id>/` holds the lists that `bin/backup_system_state` writes. `manual/` holds files installed or imported by hand.

## Checks

Run the checks that cover the change from the repo root. The selected checks must pass with 0 errors.

- For Python code or test changes, run `ruff check .`, `ruff format --check .` and `ty check`. When changing a tool's config, run that tool's checks.
- Run pytest against the affected test files. For a `manage_df` change, run `python -m pytest -q tests/test_manage_df.py`. When changing a shared module, include tests for affected callers.
- Run the full suite with `python -m pytest -q` only when a change affects the suite broadly or the user requests it.
- For documentation, skills and config changes that leave Python and test behavior untouched, validate the edited files and skip pytest.
- Run `ruff format .` to fix formatting.
- ty reads `ty.toml`. Zed runs the same ty as its Python language server.
- You **must** fix a type error in the code. Never silence it with `# ty: ignore`, `# type: ignore`, `cast` or a config change.

## Scripts
- Put a script in `bin/<snake_case_name>`, with no extension, `#!/usr/bin/env python3`, the executable bit and a one-line module docstring.
- You **must** add every new script to `include` in `ty.toml`. ty skips files without `.py` unless they are listed there, and it does not warn. Ruff picks them up through `extend-include` in `ruff.toml`.
- Put code shared by several scripts in `bin/_<name>.py`.
- Use `_common.py` for output and `_prompts.py` for every question to the user. Do not add a second way to print or prompt.
- Follow the existing script shape: `build_parser()` with `RichHelpFormatter`, `main(argv: list[str] | None = None) -> int`, and `run_cli(main)` under `if __name__ == "__main__"`.
- Write user-facing text in lowercase.
- You **must** use only the standard library, `rich`, `rich-argparse` and `prompt_toolkit`. Never use pip, uv or a virtualenv.
- Add a fish completion for every new script in `packages/fish/.config/fish/completions/<name>.fish`, in the same shape as the existing ones.

## Tests
- Start each bug fix with a regression test. Run it against the broken code and check that it fails for the expected reason.
- Preserve existing behaviour tests during refactors. Do not rewrite them to match the new implementation.
- When you change an expected result, explain which user-facing behaviour changed and why.
- For file operations, check the resulting contents and verify that unrelated files stay intact.
- Check results independently of the code under test. Use known inputs and expected outputs. A success message alone cannot prove that a file changed correctly.
- Before removing a test, name the remaining test that covers the same behaviour.

- Test a script in `tests/test_<name>.py`, loading it with `load_module("<name>")` from `conftest.py`.
- Test a shared `bin/_<name>.py` module in `tests/test_<name>.py` by importing it directly.
- Name a test after the behaviour it checks, such as `test_existing_files_can_be_skipped`.
- Separate arrange, act and assert with blank lines.
- Test against real files in `tmp_path`.
- Feed prompt answers through stdin with `answer(monkeypatch, *lines)` from `conftest.py`. Do not write another stdin helper.
- Skip a test when an external tool it needs is missing, with `pytest.mark.skipif`.
- You **must** monkeypatch standard modules by dotted string, such as `monkeypatch.setattr("subprocess.Popen", ...)`. The call may happen inside a shared module, so patching an attribute on the script module misses it.
