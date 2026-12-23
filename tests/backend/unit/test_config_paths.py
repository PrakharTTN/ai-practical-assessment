"""Path resolution must work both in a checkout and inside the Docker container."""

from pathlib import Path

from app.config import REPO_ROOT, _repo_root, resolve_repo_path


def test_repo_root_in_a_checkout():
    assert _repo_root(Path("/work/repo/src/backend/app/config.py")) == Path("/work/repo")


def test_repo_root_in_docker_layout_does_not_raise():
    # Docker mounts src/backend at /app, so config.py lives at /app/app/config.py.
    assert _repo_root(Path("/app/app/config.py")) == Path("/")


def test_repo_root_for_this_checkout_contains_the_knowledge_base():
    assert (REPO_ROOT / "data" / "support_assistant_rag_knowledge_base").is_dir()


def test_relative_paths_resolve_against_repo_root():
    assert resolve_repo_path("data/chroma") == REPO_ROOT / "data" / "chroma"


def test_absolute_paths_are_used_as_given():
    assert resolve_repo_path("/data/chroma") == Path("/data/chroma")
