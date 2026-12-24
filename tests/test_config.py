from regdelta.config import REPO_ROOT, load_config


def test_paths_are_inside_repo():
    cfg = load_config()
    assert cfg.seed == 42
    for p in (cfg.paths.raw, cfg.paths.interim, cfg.paths.processed, cfg.paths.gold):
        assert REPO_ROOT in p.parents