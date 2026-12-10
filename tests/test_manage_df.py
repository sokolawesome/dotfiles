import json
import os
import pathlib
import shutil
import subprocess

import pytest

from conftest import ROOT, answer, load_module

manage_df = load_module("manage_df")

needs_stow = pytest.mark.skipif(
    shutil.which("stow") is None, reason="gnu stow is not installed"
)


@pytest.fixture
def repo(tmp_path):
    source = tmp_path / "dotfiles"
    (source / "bin").mkdir(parents=True)
    (source / "bin" / "tool").write_text("tool")
    save_package(source, "app", ".config/app/settings.toml")
    save_profile(source, ["bin", "app"])
    return source


@pytest.fixture
def packaged_repo(tmp_path):
    source = tmp_path / "dotfiles"
    shutil.copytree(ROOT / "packages", source / "packages", symlinks=True)
    shutil.copytree(
        ROOT / "bin", source / "bin", ignore=shutil.ignore_patterns("__pycache__")
    )
    return source


def run(source, *flags):
    return manage_df.main([*flags, "--dotfiles", str(source)])


@needs_stow
def test_stow_links_every_package_in_the_profile(repo, profile_home):
    code = run(repo, "--profile", "test")

    assert code == 0
    assert (profile_home / ".local/bin/tool").resolve() == repo / "bin/tool"
    assert (
        profile_home / ".config/app/settings.toml"
    ).resolve() == repo / "packages/app/.config/app/settings.toml"


@needs_stow
def test_stow_creates_real_directories_instead_of_folding(repo, profile_home):
    code = run(repo, "--profile", "test")

    assert code == 0
    assert not (profile_home / ".config/app").is_symlink()


@needs_stow
def test_unstow_removes_the_links(repo, profile_home):
    assert run(repo, "--profile", "test") == 0

    code = run(repo, "-D")

    assert code == 0
    assert not (profile_home / ".local/bin/tool").exists()
    assert (repo / "bin/tool").read_text() == "tool"


@needs_stow
def test_restow_links_a_file_added_after_the_first_stow(repo, profile_home):
    assert run(repo, "--profile", "test") == 0
    (repo / "bin/new-tool").write_text("new")

    code = run(repo, "-R")

    assert code == 0
    assert (profile_home / ".local/bin/new-tool").is_symlink()


@needs_stow
def test_dry_run_on_a_missing_target_creates_nothing(repo, profile_home, capsys):
    code = run(repo, "--profile", "test", "-d")

    out = capsys.readouterr().out
    assert code == 0
    assert "mkdir" in out
    assert not (profile_home / ".local/bin").exists()


@needs_stow
def test_dry_run_on_an_existing_target_lists_each_link(repo, profile_home, capsys):
    target = profile_home / ".local/bin"
    target.mkdir(parents=True)

    code = run(repo, "--profile", "test", "-d")

    out = capsys.readouterr().out
    assert code == 0
    assert "LINK: tool" in out
    assert "simulation mode" not in out
    assert list(target.iterdir()) == []


@needs_stow
def test_unstow_with_a_missing_target_creates_nothing(repo, profile_home):
    code = run(repo, "--profile", "test", "-D")

    assert code == 0
    assert list(profile_home.iterdir()) == []


@needs_stow
def test_verbose_shows_the_links_stow_made(repo, profile_home, capsys):
    code = run(repo, "--profile", "test", "-v")

    assert code == 0
    assert "LINK: tool" in capsys.readouterr().out


@needs_stow
def test_a_conflicting_file_fails_the_package_and_stays_untouched(
    repo, profile_home, capsys
):
    file = profile_home / ".local/bin/tool"
    file.parent.mkdir(parents=True)
    file.write_text("mine")

    code = run(repo, "--profile", "test")

    out = capsys.readouterr().out
    assert code == 1
    assert "conflict" in out
    assert "tool" in out
    assert file.read_text() == "mine"


@needs_stow
def test_first_use_requires_an_explicit_profile(repo, profile_home, capsys):
    code = run(repo)

    assert code == 1
    assert "no saved profile; choose one" in capsys.readouterr().out
    assert list(profile_home.iterdir()) == []


def test_missing_stow_is_reported(repo, monkeypatch, capsys):
    monkeypatch.setattr("shutil.which", lambda name: None)

    code = run(repo)

    assert code == 1
    assert "gnu stow not found" in capsys.readouterr().out


def test_missing_dotfiles_directory_is_reported(tmp_path, capsys):
    code = manage_df.main(["--dotfiles", str(tmp_path / "nope")])

    assert code == 1
    assert "not a directory" in capsys.readouterr().out


def test_restow_and_delete_cannot_be_combined():
    with pytest.raises(SystemExit) as exit_info:
        manage_df.main(["-R", "-D"])

    assert exit_info.value.code == 2


def test_dotfiles_defaults_to_the_repo_holding_the_script(monkeypatch):
    monkeypatch.delenv("DOTFILES_PATH", raising=False)

    parsed = manage_df.build_parser().parse_args([])

    assert parsed.dotfiles == pathlib.Path(__file__).resolve().parents[1]


@needs_stow
def test_pick_stows_only_selected_packages_from_the_profile(
    repo, profile_home, monkeypatch, capsys
):
    save_package(repo, "extra", ".extra")
    answer(monkeypatch, "2")

    code = run(repo, "--profile", "test", "--pick")

    assert code == 0
    assert (profile_home / ".config/app/settings.toml").is_symlink()
    assert not (profile_home / ".local/bin/tool").exists()
    assert "extra" not in capsys.readouterr().out
    assert json.loads((profile_home / manage_df.PROFILE_RECORD).read_text())[
        "packages"
    ] == ["app"]


@needs_stow
def test_pick_deletes_only_selected_packages_and_updates_the_record(
    repo, profile_home, monkeypatch
):
    assert run(repo, "--profile", "test") == 0
    answer(monkeypatch, "1")

    code = run(repo, "--pick", "--delete")

    assert code == 0
    assert not (profile_home / ".local/bin/tool").exists()
    assert (profile_home / ".config/app/settings.toml").is_symlink()
    assert json.loads((profile_home / manage_df.PROFILE_RECORD).read_text())[
        "packages"
    ] == ["app"]


@needs_stow
def test_picker_cannot_install_codex_without_its_shared_skills(
    repo, profile_home, monkeypatch, capsys
):
    save_profile(repo, ["agents", "codex"])
    save_package(repo, "agents", ".agents/skills/adhd-bro/SKILL.md")
    save_package(repo, "codex", ".codex/hooks.json")
    answer(monkeypatch, "2")

    code = run(repo, "--profile", "test", "--pick")

    assert code == 1
    assert "codex requires agents" in capsys.readouterr().out
    assert list(profile_home.iterdir()) == []


@pytest.fixture
def profile_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setattr("platform.freedesktop_os_release", lambda: {"ID": "arch"})
    monkeypatch.setattr("platform.release", lambda: "6.6.1-arch1-1")
    return home


@pytest.fixture
def wsl_mountinfo(profile_home, tmp_path, monkeypatch):
    mountinfo = tmp_path / "mountinfo"
    mountinfo.touch()
    read_text = pathlib.Path.read_text

    def read_test_mountinfo(path, *args, **kwargs):
        if path == pathlib.Path("/proc/self/mountinfo"):
            path = mountinfo
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr("platform.release", lambda: "6.6.1-microsoft-standard-WSL2")
    monkeypatch.setattr("pathlib.Path.read_text", read_test_mountinfo)
    return mountinfo


def save_profile(source, packages, name="test", *, platform="arch"):
    profiles = source / "profiles"
    profiles.mkdir(exist_ok=True)
    (profiles / f"{name}.toml").write_text(
        f'platform = "{platform}"\npackages = {json.dumps(packages)}\n'
    )


def save_package(source, name, target):
    path = source / "packages" / name / target
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(name)
    return path


def check_installed_codex_hook(source, home):
    skills = home / ".agents/skills"
    assert not skills.parent.is_symlink()
    assert not skills.is_symlink()
    for canonical in (source / "packages/agents/.agents/skills").iterdir():
        installed = skills / canonical.name
        assert installed.is_symlink()
        assert installed.resolve() == canonical
        assert (installed / "SKILL.md").is_file()
        assert not (installed / "SKILL.md").is_symlink()
    installed_hook = home / ".codex/hooks.json"
    assert installed_hook.is_symlink()
    assert installed_hook.resolve() == source / "packages/codex/.codex/hooks.json"
    hooks = json.loads(installed_hook.read_text())["hooks"]
    command = hooks["SessionStart"][0]["hooks"][0]["command"]
    result = subprocess.run(["sh", "-c", command], capture_output=True, check=True)
    assert result.stdout == (skills / "adhd-bro/SKILL.md").read_bytes() != b""


@needs_stow
def test_wsl_preview_apply_repeat_and_delete(
    packaged_repo, profile_home, wsl_mountinfo
):
    packages = ["git", "fish", "agents", "codex"]
    save_profile(packaged_repo, packages)
    record = profile_home / manage_df.PROFILE_RECORD
    git = profile_home / ".config/git/shared.inc"
    fish = profile_home / ".config/fish/config.fish"

    assert run(packaged_repo, "--profile", "test", "--dry-run") == 0
    assert list(profile_home.iterdir()) == []
    assert run(packaged_repo, "--profile", "test") == 0
    assert git.resolve() == packaged_repo / "packages/git/.config/git/shared.inc"
    assert (
        git.with_name("arch.inc").resolve()
        == packaged_repo / "packages/git/.config/git/arch.inc"
    )
    assert fish.resolve() == packaged_repo / "packages/fish/.config/fish/config.fish"
    assert json.loads(record.read_text())["packages"] == packages
    check_installed_codex_hook(packaged_repo, profile_home)
    assert not (profile_home / ".config/fish/functions/reflector-update.fish").exists()
    local_skill = profile_home / ".agents/skills/local/SKILL.md"
    local_skill.parent.mkdir()
    local_skill.write_text("local skill")

    before = {path: path.lstat() for path in profile_home.rglob("*")}
    assert run(packaged_repo) == 0
    assert {path: path.lstat() for path in profile_home.rglob("*")} == before

    assert run(packaged_repo, "--profile", "saved", "--delete", "--dry-run") == 0
    assert git.is_symlink()
    assert run(packaged_repo, "--profile", "saved", "--delete") == 0
    assert not record.exists()
    assert not any(path.is_symlink() for path in profile_home.rglob("*"))
    assert local_skill.read_text() == "local skill"


@needs_stow
def test_macos_preview_is_allowed_on_wsl_but_apply_is_refused(
    repo, profile_home, wsl_mountinfo, capsys
):
    save_profile(repo, ["app"], name="macos", platform="macos")

    assert run(repo, "--profile", "macos", "--dry-run") == 0
    code = run(repo, "--profile", "macos")

    assert code == 1
    assert "requires macos; host is arch" in capsys.readouterr().out
    assert list(profile_home.iterdir()) == []


@needs_stow
def test_wsl_rejects_an_arch_checkout_on_a_windows_drive(
    repo, profile_home, wsl_mountinfo, capsys
):
    windows_mount = str(repo).replace(" ", r"\040")
    wsl_mountinfo.write_text(f"1 0 0:0 / {windows_mount} rw - drvfs C: rw\n")

    code = run(repo, "--profile", "test")

    assert code == 1
    assert "use a path inside the arch wsl distro" in capsys.readouterr().out
    assert list(profile_home.iterdir()) == []


@needs_stow
def test_macos_keeps_local_files_and_loads_the_installed_skill(
    packaged_repo, profile_home, monkeypatch
):
    monkeypatch.setattr("platform.system", lambda: "Darwin")
    save_profile(
        packaged_repo,
        ["git", "fish", "aerospace", "agents", "claude", "codex"],
        platform="macos",
    )
    local_fish = profile_home / ".config/fish/fish_variables"
    local_codex = profile_home / ".codex/config.toml"
    local_fish.parent.mkdir(parents=True)
    local_codex.parent.mkdir()
    local_fish.write_text("fish preferences")
    local_codex.write_text("codex preferences")

    code = run(packaged_repo, "--profile", "test")

    assert code == 0
    aerospace = profile_home / ".config/aerospace/aerospace.toml"
    assert (
        aerospace.resolve()
        == packaged_repo / "packages/aerospace/.config/aerospace/aerospace.toml"
    )
    assert (
        profile_home / ".claude/skills"
    ).resolve() == packaged_repo / "packages/agents/.agents/skills"
    instruction = profile_home / ".claude/CLAUDE.md"
    assert (
        instruction.resolve()
        == packaged_repo / "packages/opencode/.config/opencode/AGENTS.md"
    )
    assert not (profile_home / ".config/hypr/hyprland.lua").exists()
    assert not (profile_home / ".config/fish/functions/reflector-update.fish").exists()
    assert (profile_home / ".config/git/arch.inc").is_symlink()
    check_installed_codex_hook(packaged_repo, profile_home)

    assert run(packaged_repo, "--profile", "test", "--delete") == 0
    assert local_fish.read_text() == "fish preferences"
    assert local_codex.read_text() == "codex preferences"


@needs_stow
def test_homelab_installs_admin_tools_and_bin_scripts_run_from_their_links(
    packaged_repo, profile_home
):
    save_profile(packaged_repo, ["git", "fish", "arch-admin", "bin"])

    assert run(packaged_repo, "--profile", "test", "--dry-run") == 0
    assert list(profile_home.iterdir()) == []
    code = run(packaged_repo, "--profile", "test")

    assert code == 0
    assert (profile_home / ".config/fish/functions/reflector-update.fish").is_symlink()
    assert (profile_home / ".config/git/arch.inc").is_symlink()
    assert not (profile_home / ".config/aerospace/aerospace.toml").exists()
    assert not (profile_home / ".codex/hooks.json").exists()
    for name in ("manage_df", "backup_system_state", "organize_media"):
        script = profile_home / ".local/bin" / name
        result = subprocess.run([script, "--help"], capture_output=True, check=True)
        assert name.encode() in result.stdout


@pytest.fixture
def legacy_skill(packaged_repo, profile_home):
    save_profile(packaged_repo, ["agents", "codex"])
    assert run(packaged_repo, "--profile", "test") == 0
    directory = profile_home / ".agents/skills/adhd-bro"
    package_link = directory.parent / directory.readlink()
    directory.unlink()
    directory.mkdir()
    skill = directory / "SKILL.md"
    skill.symlink_to(os.path.relpath(package_link / "SKILL.md", directory))
    return skill


@needs_stow
@pytest.mark.parametrize("flags", [(), ("--restow",)])
def test_legacy_skill_file_links_upgrade_to_directory_links(
    packaged_repo, profile_home, legacy_skill, flags, capsys
):
    local = legacy_skill.parent.parent / "local/SKILL.md"
    local.parent.mkdir()
    local.write_text("local skill")

    assert run(packaged_repo, *flags, "--dry-run") == 0
    assert "upgrade skill directory" in capsys.readouterr().out
    assert legacy_skill.is_symlink()
    assert run(packaged_repo, *flags) == 0
    assert "upgrade skill directory" in capsys.readouterr().out

    check_installed_codex_hook(packaged_repo, profile_home)
    assert local.read_text() == "local skill"
    assert run(packaged_repo) == 0
    assert "upgrade skill directory" not in capsys.readouterr().out


@needs_stow
def test_legacy_skill_upgrade_preserves_local_files(
    packaged_repo, legacy_skill, capsys
):
    local = legacy_skill.with_name("notes.md")
    local.write_text("keep this file")

    code = run(packaged_repo)

    assert code == 1
    assert "conflict" in capsys.readouterr().out
    assert legacy_skill.is_symlink()
    assert local.read_text() == "keep this file"


@needs_stow
def test_saved_profile_rejects_an_unknown_package(repo, profile_home, capsys):
    save_profile(repo, ["bin"])
    assert run(repo, "--profile", "test") == 0
    save_profile(repo, ["bin", "typo"])

    code = run(repo, "--profile", "saved", "--dry-run")

    assert code == 1
    assert "unknown package typo" in capsys.readouterr().out
    assert (profile_home / ".local/bin/tool").is_symlink()


@needs_stow
def test_duplicate_targets_across_stow_roots_fail_before_apply(
    repo, profile_home, capsys
):
    save_profile(repo, ["bin", "other"])
    save_package(repo, "other", ".local/bin/tool")

    code = run(repo, "--profile", "test")

    assert code == 1
    assert "duplicate target" in capsys.readouterr().out
    assert list(profile_home.iterdir()) == []


@needs_stow
def test_unmanaged_file_in_later_package_blocks_the_whole_plan(
    repo, profile_home, capsys
):
    save_profile(repo, ["bin", "tool-config"])
    save_package(repo, "tool-config", ".config/tool/settings")
    local = profile_home / ".config/tool/settings"
    local.parent.mkdir(parents=True)
    local.write_text("local")

    code = run(repo, "--profile", "test")

    assert code == 1
    assert "conflict" in capsys.readouterr().out
    assert local.read_text() == "local"
    assert not (profile_home / ".local").exists()


@needs_stow
def test_a_failed_apply_reports_completed_packages_and_can_be_retried(
    repo, profile_home, monkeypatch, capsys
):
    save_profile(repo, ["bin", "extra"])
    save_package(repo, "extra", ".extra")
    real_run = subprocess.run

    def fail_second_apply(command, **options):
        if command[0] == "stow" and "-n" not in command and command[-1] == "extra":
            return subprocess.CompletedProcess(command, 1, "", "test link error")
        return real_run(command, **options)

    with monkeypatch.context() as patch:
        patch.setattr("subprocess.run", fail_second_apply)
        code = run(repo, "--profile", "test")

    assert code == 1
    assert "completed packages: bin" in capsys.readouterr().out
    assert (profile_home / ".local/bin/tool").is_symlink()
    assert not (profile_home / manage_df.PROFILE_RECORD).exists()
    assert run(repo, "--profile", "test") == 0
    assert (profile_home / ".extra").is_symlink()
    assert (profile_home / manage_df.PROFILE_RECORD).exists()


@needs_stow
def test_profile_narrowing_preserves_neighbors_and_rejects_replaced_links(
    repo, profile_home, capsys
):
    save_profile(repo, ["first", "second"])
    save_package(repo, "first", ".config/app/first")
    second_source = save_package(repo, "second", ".config/app/second")
    assert run(repo, "--profile", "test") == 0
    first = profile_home / ".config/app/first"
    second = first.with_name("second")
    local = first.with_name("local")
    local.write_text("preferences")
    second_link = second.readlink()
    second.unlink()
    second.symlink_to(local)
    save_profile(repo, ["first"])

    assert run(repo, "--dry-run") == 1
    assert "remove second" in capsys.readouterr().out
    assert second.resolve() == local
    second.unlink()
    second.symlink_to(second_link)
    assert second.resolve() == second_source
    assert run(repo, "--restow") == 0

    assert first.is_symlink()
    assert not second.is_symlink()
    assert local.read_text() == "preferences"


@needs_stow
def test_switch_replaces_a_link_owned_by_a_retiring_package(repo, profile_home, capsys):
    save_profile(repo, ["first", "common"], name="first-profile")
    save_profile(repo, ["second", "common"], name="second-profile")
    save_package(repo, "first", ".config/app/settings")
    new_owner = save_package(repo, "second", ".config/app/settings")
    save_package(repo, "common", ".config/app/common")
    assert run(repo, "--profile", "first-profile") == 0

    code = run(repo, "--profile", "second-profile", "--dry-run")

    out = capsys.readouterr().out
    assert code == 0
    assert "remove first" in out
    assert "retain common" in out
    assert "add second" in out
    assert (profile_home / ".config/app/settings").read_text() == "first"
    assert run(repo, "--profile", "second-profile") == 0
    assert (profile_home / ".config/app/settings").resolve() == new_owner
