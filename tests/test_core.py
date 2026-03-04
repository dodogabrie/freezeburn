"""Unit tests for freezeburn.core.

These tests use tmp_path and mocking for fast, isolated testing
without needing real virtual environments.
"""

from pathlib import Path
from unittest.mock import patch

from freezeburn.core import (
    ALWAYS_SKIP,
    VENV_PACKAGES,
    _collect_imports,
    _extract_imports_from_file,
    _find_candidate_packages,
    _find_local_modules,
    _find_orphans,
    _is_submodule,
    _load_ignore_patterns,
    _match_requirements,
    _normalize_name,
    _should_skip,
    write_requirements,
)

# =============================================================================
# _normalize_name
# =============================================================================


class TestNormalizeName:
    def test_lowercase(self) -> None:
        assert _normalize_name("PyYAML") == "pyyaml"

    def test_hyphens_to_underscores(self) -> None:
        assert _normalize_name("python-dateutil") == "python_dateutil"

    def test_combined(self) -> None:
        assert _normalize_name("Google-Cloud-Storage") == "google_cloud_storage"

    def test_already_normalized(self) -> None:
        assert _normalize_name("requests") == "requests"


# =============================================================================
# _load_ignore_patterns
# =============================================================================


class TestLoadIgnorePatterns:
    def test_no_ignore_files(self, tmp_path: Path) -> None:
        assert _load_ignore_patterns(tmp_path) == []

    def test_gitignore_only(self, tmp_path: Path) -> None:
        (tmp_path / ".gitignore").write_text("__pycache__\n*.pyc\n")
        patterns = _load_ignore_patterns(tmp_path)
        assert "__pycache__" in patterns
        assert "*.pyc" in patterns

    def test_reqignore_only(self, tmp_path: Path) -> None:
        (tmp_path / ".reqignore").write_text("tests\nvenv\n")
        patterns = _load_ignore_patterns(tmp_path)
        assert "tests" in patterns
        assert "venv" in patterns

    def test_both_files_merged(self, tmp_path: Path) -> None:
        (tmp_path / ".gitignore").write_text("__pycache__\n")
        (tmp_path / ".reqignore").write_text("tests\n")
        patterns = _load_ignore_patterns(tmp_path)
        assert "__pycache__" in patterns
        assert "tests" in patterns

    def test_comments_skipped(self, tmp_path: Path) -> None:
        (tmp_path / ".gitignore").write_text("# comment\nfoo\n")
        patterns = _load_ignore_patterns(tmp_path)
        assert patterns == ["foo"]

    def test_negation_skipped(self, tmp_path: Path) -> None:
        (tmp_path / ".gitignore").write_text("!important\nfoo\n")
        patterns = _load_ignore_patterns(tmp_path)
        assert patterns == ["foo"]

    def test_blank_lines_skipped(self, tmp_path: Path) -> None:
        (tmp_path / ".gitignore").write_text("\n\nfoo\n\n")
        patterns = _load_ignore_patterns(tmp_path)
        assert patterns == ["foo"]

    def test_trailing_slash_stripped(self, tmp_path: Path) -> None:
        (tmp_path / ".gitignore").write_text("build/\ndist/\n")
        patterns = _load_ignore_patterns(tmp_path)
        assert patterns == ["build", "dist"]


# =============================================================================
# _is_submodule
# =============================================================================


class TestIsSubmodule:
    def test_not_submodule(self, tmp_path: Path) -> None:
        subdir = tmp_path / "pkg"
        subdir.mkdir()
        assert _is_submodule(subdir, tmp_path) is False

    def test_submodule_with_git_file(self, tmp_path: Path) -> None:
        subdir = tmp_path / "vendor" / "lib"
        subdir.mkdir(parents=True)
        # Submodule has a .git file (not directory)
        (tmp_path / "vendor" / ".git").write_text("gitdir: ../.git/modules/vendor\n")
        assert _is_submodule(subdir, tmp_path) is True

    def test_file_in_submodule(self, tmp_path: Path) -> None:
        subdir = tmp_path / "vendor"
        subdir.mkdir()
        (subdir / ".git").write_text("gitdir: ../.git/modules/vendor\n")
        f = subdir / "module.py"
        f.write_text("pass\n")
        assert _is_submodule(f, tmp_path) is True

    def test_project_root_not_submodule(self, tmp_path: Path) -> None:
        f = tmp_path / "main.py"
        f.write_text("pass\n")
        assert _is_submodule(f, tmp_path) is False


# =============================================================================
# _should_skip
# =============================================================================


class TestShouldSkip:
    def test_always_skip_git(self) -> None:
        for name in ALWAYS_SKIP:
            assert _should_skip(Path(name) / "file.py", []) is True

    def test_pycache_nested(self) -> None:
        assert _should_skip(Path("pkg/__pycache__/module.pyc"), []) is True

    def test_normal_path_not_skipped(self) -> None:
        assert _should_skip(Path("src/main.py"), []) is False

    def test_pattern_match_directory(self) -> None:
        assert _should_skip(Path("node_modules/foo.py"), ["node_modules"]) is True

    def test_pattern_match_wildcard(self) -> None:
        assert _should_skip(Path("test_foo.py"), ["test_*"]) is True

    def test_pattern_no_match(self) -> None:
        assert _should_skip(Path("main.py"), ["test_*"]) is False

    def test_submodule_excluded(self, tmp_path: Path) -> None:
        subdir = tmp_path / "vendor"
        subdir.mkdir()
        (subdir / ".git").write_text("gitdir: ../.git/modules/vendor\n")
        assert (
            _should_skip(
                Path("vendor/file.py"),
                [],
                project_path=tmp_path,
                exclude_submodules=True,
            )
            is True
        )

    def test_submodule_not_excluded_by_default(self, tmp_path: Path) -> None:
        subdir = tmp_path / "vendor"
        subdir.mkdir()
        (subdir / ".git").write_text("gitdir: ../.git/modules/vendor\n")
        assert (
            _should_skip(
                Path("vendor/file.py"),
                [],
                project_path=tmp_path,
                exclude_submodules=False,
            )
            is False
        )


# =============================================================================
# _extract_imports_from_file
# =============================================================================


class TestExtractImports:
    def test_import_statement(self, tmp_path: Path) -> None:
        f = tmp_path / "test.py"
        f.write_text("import requests\n")
        assert _extract_imports_from_file(f) == {"requests"}

    def test_from_import(self, tmp_path: Path) -> None:
        f = tmp_path / "test.py"
        f.write_text("from requests import Session\n")
        assert _extract_imports_from_file(f) == {"requests"}

    def test_dotted_import(self, tmp_path: Path) -> None:
        f = tmp_path / "test.py"
        f.write_text("import foo.bar.baz\n")
        assert _extract_imports_from_file(f) == {"foo"}

    def test_from_dotted_import(self, tmp_path: Path) -> None:
        f = tmp_path / "test.py"
        f.write_text("from foo.bar import baz\n")
        assert _extract_imports_from_file(f) == {"foo"}

    def test_relative_import_ignored(self, tmp_path: Path) -> None:
        f = tmp_path / "test.py"
        f.write_text("from . import utils\n")
        assert _extract_imports_from_file(f) == set()

    def test_multiple_imports(self, tmp_path: Path) -> None:
        f = tmp_path / "test.py"
        f.write_text("import os, sys, json\n")
        assert _extract_imports_from_file(f) == {"os", "sys", "json"}

    def test_syntax_error_returns_empty(self, tmp_path: Path) -> None:
        f = tmp_path / "broken.py"
        f.write_text("def broken(\n")
        assert _extract_imports_from_file(f) == set()

    def test_nonexistent_file_returns_empty(self, tmp_path: Path) -> None:
        f = tmp_path / "nonexistent.py"
        assert _extract_imports_from_file(f) == set()

    def test_no_imports(self, tmp_path: Path) -> None:
        f = tmp_path / "test.py"
        f.write_text("x = 1\nprint(x)\n")
        assert _extract_imports_from_file(f) == set()

    def test_mixed_imports(self, tmp_path: Path) -> None:
        f = tmp_path / "test.py"
        f.write_text("import os\nfrom pathlib import Path\nimport requests\n")
        assert _extract_imports_from_file(f) == {"os", "pathlib", "requests"}


# =============================================================================
# _find_local_modules
# =============================================================================


class TestFindLocalModules:
    def test_package_with_init(self, tmp_path: Path) -> None:
        pkg = tmp_path / "mypkg"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("")
        (pkg / "core.py").write_text("pass\n")
        modules = _find_local_modules(tmp_path, [])
        assert "mypkg" in modules

    def test_namespace_package(self, tmp_path: Path) -> None:
        pkg = tmp_path / "mypkg"
        pkg.mkdir()
        (pkg / "core.py").write_text("pass\n")
        modules = _find_local_modules(tmp_path, [])
        assert "mypkg" in modules

    def test_top_level_py_file(self, tmp_path: Path) -> None:
        (tmp_path / "utils.py").write_text("pass\n")
        modules = _find_local_modules(tmp_path, [])
        assert "utils" in modules

    def test_init_not_included(self, tmp_path: Path) -> None:
        (tmp_path / "__init__.py").write_text("")
        modules = _find_local_modules(tmp_path, [])
        assert "__init__" not in modules

    def test_hidden_dirs_skipped(self, tmp_path: Path) -> None:
        hidden = tmp_path / ".hidden"
        hidden.mkdir()
        (hidden / "module.py").write_text("pass\n")
        modules = _find_local_modules(tmp_path, [])
        assert ".hidden" not in modules

    def test_ignored_dirs_skipped(self, tmp_path: Path) -> None:
        build = tmp_path / "build"
        build.mkdir()
        (build / "module.py").write_text("pass\n")
        modules = _find_local_modules(tmp_path, ["build"])
        assert "build" not in modules

    def test_nested_py_files_add_stems(self, tmp_path: Path) -> None:
        pkg = tmp_path / "mypkg"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("")
        (pkg / "helpers.py").write_text("pass\n")
        modules = _find_local_modules(tmp_path, [])
        assert "helpers" in modules
        assert "mypkg" in modules


# =============================================================================
# _find_candidate_packages
# =============================================================================


class TestFindCandidatePackages:
    def test_prefix_match(self) -> None:
        packages = {"google_auth": "1.0", "google_cloud_storage": "2.0", "requests": "3.0"}
        result = _find_candidate_packages("google", packages)
        assert "google_auth" in result
        assert "google_cloud_storage" in result
        assert "requests" not in result

    def test_no_match(self) -> None:
        packages = {"requests": "1.0", "click": "2.0"}
        assert _find_candidate_packages("nonexistent", packages) == []

    def test_results_sorted(self) -> None:
        packages = {"z_pkg": "1.0", "a_pkg": "2.0", "m_pkg": "3.0"}
        result = _find_candidate_packages("pkg", packages)
        assert result == sorted(result)

    def test_exact_contained_match(self) -> None:
        packages = {"some_foo_bar": "1.0"}
        result = _find_candidate_packages("foo", packages)
        assert "some_foo_bar" in result


# =============================================================================
# _match_requirements
# =============================================================================


class TestMatchRequirements:
    def test_stdlib_filtered(self) -> None:
        imports = {"os", "sys", "json"}
        requirements, warnings = _match_requirements(imports, {}, {}, set(), set())
        assert requirements == {}
        assert warnings == []

    def test_local_modules_filtered(self) -> None:
        imports = {"mymodule"}
        requirements, _warnings = _match_requirements(imports, {}, {}, set(), {"mymodule"})
        assert requirements == {}

    def test_direct_match_via_import_map(self) -> None:
        imports = {"yaml"}
        packages = {"pyyaml": "6.0"}
        import_map = {"yaml": "pyyaml"}
        requirements, _warnings = _match_requirements(imports, packages, import_map, set(), set())
        assert requirements == {"pyyaml": "6.0"}

    def test_direct_match_via_normalized_name(self) -> None:
        imports = {"requests"}
        packages = {"requests": "2.31.0"}
        import_map = {"requests": "requests"}
        requirements, _warnings = _match_requirements(imports, packages, import_map, set(), set())
        assert requirements == {"requests": "2.31.0"}

    def test_ambiguous_import_warns(self) -> None:
        imports = {"google"}
        packages = {"google_auth": "1.0", "google_api_core": "2.0"}
        import_map = {"google": "google_auth"}
        ambiguous = {"google"}
        requirements, warnings = _match_requirements(
            imports, packages, import_map, ambiguous, set()
        )
        assert requirements == {}
        assert any("ambiguous" in w.lower() for w in warnings)

    def test_missing_import_no_candidates(self) -> None:
        imports = {"nonexistent_xyz"}
        requirements, warnings = _match_requirements(imports, {}, {}, set(), set())
        assert requirements == {}
        assert any("not found" in w for w in warnings)

    def test_missing_import_single_candidate_autodetects(self) -> None:
        imports = {"google"}
        packages = {"google_auth": "1.0"}
        requirements, warnings = _match_requirements(imports, packages, {}, set(), set())
        assert requirements == {"google_auth": "1.0"}
        assert any("auto-detected" in w for w in warnings)

    def test_missing_import_multiple_candidates_warns(self) -> None:
        imports = {"google"}
        packages = {"google_auth": "1.0", "google_api_core": "2.0"}
        requirements, warnings = _match_requirements(imports, packages, {}, set(), set())
        assert requirements == {}
        assert any("Candidates" in w for w in warnings)

    def test_normalization(self) -> None:
        imports = {"My_Package"}
        packages = {"my_package": "1.0"}
        import_map = {"my_package": "my_package"}
        requirements, _warnings = _match_requirements(imports, packages, import_map, set(), set())
        assert requirements == {"my_package": "1.0"}


# =============================================================================
# _find_orphans
# =============================================================================


class TestFindOrphans:
    def test_packages_in_tree_not_orphans(self) -> None:
        tree = {"requests", "click"}
        all_packages = {"requests": "2.31.0", "click": "8.0", "unused": "1.0"}
        with patch("freezeburn.core._get_package_requires", return_value=set()):
            orphans = _find_orphans(tree, all_packages)
        assert "requests" not in orphans
        assert "click" not in orphans
        assert "unused" in orphans

    def test_venv_packages_excluded(self) -> None:
        tree: set[str] = set()
        all_packages = {pkg: "1.0" for pkg in VENV_PACKAGES}
        all_packages["extra"] = "2.0"
        with patch("freezeburn.core._get_package_requires", return_value=set()):
            orphans = _find_orphans(tree, all_packages)
        for pkg in VENV_PACKAGES:
            assert pkg not in orphans
        assert "extra" in orphans

    def test_transitive_deps_not_root_orphans(self) -> None:
        tree: set[str] = set()
        all_packages = {"uvicorn": "0.20", "click": "8.0", "h11": "0.14"}

        def mock_requires(pkg: str) -> set[str]:
            if pkg == "uvicorn":
                return {"click", "h11"}
            return set()

        with patch("freezeburn.core._get_package_requires", side_effect=mock_requires):
            orphans = _find_orphans(tree, all_packages)
        # Only uvicorn is root orphan, click and h11 are its deps
        assert "uvicorn" in orphans
        assert "click" not in orphans
        assert "h11" not in orphans


# =============================================================================
# write_requirements
# =============================================================================


class TestWriteRequirements:
    def test_writes_content(self, tmp_path: Path) -> None:
        output = tmp_path / "requirements.txt"
        write_requirements(["requests==2.31.0", "click==8.0"], output)
        content = output.read_text()
        assert content == "requests==2.31.0\nclick==8.0\n"

    def test_empty_list(self, tmp_path: Path) -> None:
        output = tmp_path / "requirements.txt"
        write_requirements([], output)
        content = output.read_text()
        assert content == ""

    def test_single_entry(self, tmp_path: Path) -> None:
        output = tmp_path / "requirements.txt"
        write_requirements(["requests==2.31.0"], output)
        content = output.read_text()
        assert content == "requests==2.31.0\n"


# =============================================================================
# _collect_imports (end-to-end with tmp project)
# =============================================================================


class TestCollectImports:
    def test_basic_collection(self, tmp_path: Path) -> None:
        (tmp_path / "main.py").write_text("import requests\nimport os\n")
        imports, local_modules = _collect_imports(tmp_path)
        assert "requests" in imports
        assert "os" in imports
        assert "main" in local_modules

    def test_multiple_files(self, tmp_path: Path) -> None:
        (tmp_path / "app.py").write_text("import flask\n")
        (tmp_path / "utils.py").write_text("import click\n")
        imports, _local = _collect_imports(tmp_path)
        assert "flask" in imports
        assert "click" in imports

    def test_gitignore_respected(self, tmp_path: Path) -> None:
        (tmp_path / ".gitignore").write_text("ignored/\n")
        (tmp_path / "main.py").write_text("import requests\n")
        ignored = tmp_path / "ignored"
        ignored.mkdir()
        (ignored / "script.py").write_text("import click\n")
        imports, _local = _collect_imports(tmp_path)
        assert "requests" in imports
        assert "click" not in imports

    def test_nested_packages(self, tmp_path: Path) -> None:
        pkg = tmp_path / "mypkg"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("")
        (pkg / "core.py").write_text("import sqlalchemy\n")
        imports, local_modules = _collect_imports(tmp_path)
        assert "sqlalchemy" in imports
        assert "mypkg" in local_modules

    def test_empty_project(self, tmp_path: Path) -> None:
        imports, local_modules = _collect_imports(tmp_path)
        assert imports == set()
        assert local_modules == set()
