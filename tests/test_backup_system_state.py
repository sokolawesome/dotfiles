import pathlib
import subprocess

import pytest

from conftest import file_state, load_module

backup_system_state = load_module("backup_system_state")

SYSTEM_UNITS = (
    "systemctl",
    "list-unit-files",
    "--state=enabled",
    "--no-pager",
    "--no-legend",
)
USER_UNITS = (
    "systemctl",
    "--user",
    "list-unit-files",
    "--state=enabled",
    "--no-pager",
    "--no-legend",
)
SYSTEM_MANAGER = ("systemctl", "show", "--property=Version", "--value")
USER_MANAGER = ("systemctl", "--user", "show", "--property=Version", "--value")
SYSTEM = {
    ("pacman", "-Qqen"): "zsh\nbase\n",
    ("pacman", "-Qqem"): "yay-bin\n",
    ("groups",): "wheel docker\n",
    SYSTEM_MANAGER: "258\n",
    USER_MANAGER: "258\n",
    SYSTEM_UNITS: "sshd.service enabled disabled\n",
    USER_UNITS: "pipewire.service enabled enabled\n",
}


def fake_system(monkeypatch, *, output=None, errors=None, missing=()):
    results = {**SYSTEM, **(output or {})}
    failures = errors or {}

    def run(command, **_options):
        key = tuple(command)
        if key in failures:
            return subprocess.CompletedProcess(command, 1, "", failures[key])
        return subprocess.CompletedProcess(command, 0, results[key], "")

    monkeypatch.setattr("subprocess.run", run)
    monkeypatch.setattr("shutil.which", lambda name: None if name in missing else name)


def run_backup(dotfiles, machine="test-host"):
    return backup_system_state.main(["--dotfiles", str(dotfiles), "--machine", machine])


def saved(dotfiles, machine="test-host"):
    return {
        path.name: path.read_text()
        for path in (dotfiles / "inventory" / machine).iterdir()
    }


def test_backup_writes_every_list(tmp_path, monkeypatch):
    fake_system(monkeypatch)

    code = run_backup(tmp_path)

    assert code == 0
    assert saved(tmp_path) == {
        "pacman-packages.txt": "base\nzsh\n",
        "yay-packages.txt": "yay-bin\n",
        "user-groups.txt": "docker\nwheel\n",
        "system-services.txt": "sshd.service\n",
        "user-services.txt": "pipewire.service\n",
    }


def test_a_second_run_reports_no_changes(tmp_path, monkeypatch, capsys):
    fake_system(monkeypatch)
    assert run_backup(tmp_path) == 0
    inventory = tmp_path / "inventory/test-host"
    before = file_state(inventory)
    capsys.readouterr()

    code = run_backup(tmp_path)

    assert code == 0
    assert "no changes" in capsys.readouterr().out
    assert file_state(inventory) == before


def test_backup_counts_added_and_removed_packages(tmp_path, monkeypatch, capsys):
    target = tmp_path / "inventory/test-host"
    target.mkdir(parents=True)
    (target / "pacman-packages.txt").write_text("base\nvim\n")
    fake_system(monkeypatch)

    run_backup(tmp_path)

    assert "1 added, 1 removed" in capsys.readouterr().out
    assert (target / "pacman-packages.txt").read_text() == "base\nzsh\n"


def test_a_failing_command_leaves_every_file_alone(tmp_path, monkeypatch, capsys):
    target = tmp_path / "inventory/test-host"
    target.mkdir(parents=True)
    (target / "user-services.txt").write_text("keep me\n")
    (target / "pacman-packages.txt").write_text("keep me\n")
    fake_system(monkeypatch, errors={USER_UNITS: "collection failed\n"})

    code = run_backup(tmp_path)

    assert code == 1
    assert "collection failed" in capsys.readouterr().out
    assert saved(tmp_path) == {
        "user-services.txt": "keep me\n",
        "pacman-packages.txt": "keep me\n",
    }


def test_a_missing_command_is_reported(tmp_path, monkeypatch, capsys):
    def run(command, **_options):
        raise FileNotFoundError(2, "No such file or directory", command[0])

    monkeypatch.setattr("subprocess.run", run)

    code = run_backup(tmp_path)

    assert code == 1
    assert "No such file or directory" in capsys.readouterr().out


def test_a_write_failure_shows_the_reason(tmp_path, monkeypatch, capsys):
    (tmp_path / "inventory/test-host/pacman-packages.txt").mkdir(parents=True)
    fake_system(monkeypatch)

    code = run_backup(tmp_path)

    out = capsys.readouterr().out
    assert code == 1
    assert "could not be written" in out
    assert "Is a directory" in out


def test_writing_leaves_no_temporary_files(tmp_path, monkeypatch):
    fake_system(monkeypatch)

    run_backup(tmp_path)

    assert sorted(saved(tmp_path)) == [
        "pacman-packages.txt",
        "system-services.txt",
        "user-groups.txt",
        "user-services.txt",
        "yay-packages.txt",
    ]


def test_a_missing_dotfiles_directory_is_reported(tmp_path, capsys):
    code = backup_system_state.main(["--dotfiles", str(tmp_path / "nope")])

    assert code == 1
    assert "not a directory" in capsys.readouterr().out


def test_dotfiles_defaults_to_the_repo_holding_the_script(monkeypatch):
    monkeypatch.delenv("DOTFILES_PATH", raising=False)

    parsed = backup_system_state.build_parser().parse_args([])

    assert parsed.dotfiles == pathlib.Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("script", "reason"),
    [
        ("echo boom >&2; exit 3", "failed: boom"),
        ("exit 3", "failed: exit 3"),
    ],
)
def test_run_text_explains_a_real_failure(script, reason):
    with pytest.raises(backup_system_state.BackupError) as error:
        backup_system_state.run_text(["sh", "-c", script])

    assert reason in str(error.value)


def test_changes_list_the_added_and_removed_names(tmp_path, monkeypatch, capsys):
    target = tmp_path / "inventory/test-host"
    target.mkdir(parents=True)
    (target / "pacman-packages.txt").write_text("base\nvim\n")
    fake_system(monkeypatch)

    run_backup(tmp_path)

    rows = [
        " ".join(line.strip("│ ").split())
        for line in capsys.readouterr().out.splitlines()
    ]
    assert "pacman packages + zsh" in rows
    assert "- vim" in rows


def test_a_new_file_is_not_listed_name_by_name(tmp_path, monkeypatch, capsys):
    fake_system(monkeypatch)

    run_backup(tmp_path)

    out = capsys.readouterr().out
    assert "changes" not in out
    assert "+ zsh" not in out


@pytest.mark.parametrize("empty_status", [0, 1])
def test_unavailable_services_keep_the_previous_list_while_empty_results_are_written(
    tmp_path, monkeypatch, capsys, empty_status
):
    target = tmp_path / "inventory/test-host"
    target.mkdir(parents=True)
    (target / "user-services.txt").write_text("keep me\n")
    errors = {
        USER_MANAGER: "Failed to connect to user scope bus\n",
        ("pacman", "-Qqem"): "",
    }
    if empty_status:
        errors[SYSTEM_UNITS] = ""
    fake_system(monkeypatch, output={SYSTEM_UNITS: ""}, errors=errors)

    code = run_backup(tmp_path)

    assert code == 0
    assert "unavailable" in capsys.readouterr().out
    assert saved(tmp_path)["user-services.txt"] == "keep me\n"
    assert saved(tmp_path)["system-services.txt"] == ""
    assert saved(tmp_path)["yay-packages.txt"] == ""


def test_hosts_without_pacman_or_systemd_only_collect_groups(
    tmp_path, monkeypatch, capsys
):
    fake_system(monkeypatch, missing=("pacman", "systemctl"))

    code = run_backup(tmp_path)

    assert code == 0
    assert saved(tmp_path) == {"user-groups.txt": "docker\nwheel\n"}
    assert capsys.readouterr().out.count("unavailable") == 4


def test_captures_for_two_arch_hosts_update_only_the_selected_inventory(
    tmp_path, monkeypatch
):
    manual = tmp_path / "manual"
    manual.mkdir()
    (manual / "ublock-rules.txt").write_text("local rules\n")
    legacy = tmp_path / "inventory/legacy"
    legacy.mkdir(parents=True)
    (legacy / "pacman-packages.txt").write_text("old machine\n")
    fake_system(monkeypatch)
    assert run_backup(tmp_path, "arch-server") == 0
    server_snapshot = saved(tmp_path, "arch-server")

    fake_system(
        monkeypatch,
        output={("pacman", "-Qqen"): "fish\nbase\n"},
        errors={
            SYSTEM_MANAGER: "System has not been booted with systemd\n",
            USER_MANAGER: "Failed to connect to bus\n",
        },
    )
    code = run_backup(tmp_path, "arch-wsl-laptop")

    assert code == 0
    assert saved(tmp_path, "arch-server") == server_snapshot
    assert saved(tmp_path, "arch-wsl-laptop") == {
        "pacman-packages.txt": "base\nfish\n",
        "yay-packages.txt": "yay-bin\n",
        "user-groups.txt": "docker\nwheel\n",
    }
    assert saved(tmp_path, "legacy") == {"pacman-packages.txt": "old machine\n"}
    assert (manual / "ublock-rules.txt").read_text() == "local rules\n"


def test_backup_reads_a_local_machine_id_and_explicit_id_overrides_it(
    tmp_path, monkeypatch
):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    local = home / backup_system_state.ID_FILE
    local.parent.mkdir(parents=True)
    local.write_text("local-id\n")
    fake_system(monkeypatch)

    assert backup_system_state.main(["--dotfiles", str(tmp_path)]) == 0
    assert run_backup(tmp_path, "override-id") == 0

    assert saved(tmp_path, "local-id") == saved(tmp_path, "override-id")


@pytest.mark.parametrize(
    "machine", ["../../escape", "nested/path", "nested\\path", "..", "legacy"]
)
def test_invalid_machine_ids_are_rejected_before_collection(tmp_path, machine, capsys):
    code = run_backup(tmp_path, machine)

    assert code == 1
    assert "invalid machine id" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_backup_requires_a_machine_id_on_first_use(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))

    code = backup_system_state.main(["--dotfiles", str(tmp_path)])

    assert code == 1
    assert "choose a machine id" in capsys.readouterr().out
