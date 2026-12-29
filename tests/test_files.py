from ops_core.core.files import iter_files


def test_walk_returns_files_in_stable_order(tmp_path):
    for name in ("z/file.txt", "b.txt", "a/z.txt", "a/a.txt", "a.txt"):
        file = tmp_path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()

    assert [file.relative_to(tmp_path).as_posix() for file in iter_files(tmp_path)] == [
        "a.txt", "b.txt", "a/a.txt", "a/z.txt", "z/file.txt",
    ]


def test_walk_ignores_repository_and_cache_folders_at_any_depth(tmp_path):
    project = tmp_path / "project"
    for folder in (".git", "__pycache__", "node_modules", ".venv", "venv"):
        ignored = project / folder
        ignored.mkdir(parents=True)
        (ignored / "state.txt").touch()
    tracked = project / "state.txt"
    tracked.touch()

    assert iter_files(tmp_path) == [tracked]


def test_walk_skips_the_selected_subtree_without_skipping_same_named_folders(tmp_path):
    skip = tmp_path / "ignored" / "build"
    keep = tmp_path / "source" / "build"
    skip.mkdir(parents=True)
    keep.mkdir(parents=True)
    (skip / "artifact.txt").touch()
    expected = keep / "artifact.txt"
    expected.touch()

    assert iter_files(tmp_path, skip=skip / ".." / "build") == [expected]
