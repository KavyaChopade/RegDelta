from huggingface_hub import HfApi, snapshot_download
from regdelta.config import load_config

DATASET_ID = "opnsrcntrbtrian/sebi-circulars"


def main():
    raw_dir = load_config().paths.raw
    raw_dir.mkdir(parents=True, exist_ok=True)

    # Identify the current dataset version
    api = HfApi()
    info = api.dataset_info(DATASET_ID)
    revision = info.sha

    print("Dataset revision:", revision)
    print("Downloading SEBI dataset...")

    # Download the required original files
    snapshot_download(
        repo_id=DATASET_ID,
        repo_type="dataset",
        revision=revision,
        local_dir=str(raw_dir),
        allow_patterns=[
            "corpus/*",
            "chunks/*",
            "lineage/*",
            "eval/*",
            "citation-normalization/*",
            "supersession-pairs/*",
            "README.md",
            "manifest.json",
            "metadata.json"
        ]
    )

    # Record the downloaded version
    (raw_dir / "revision.txt").write_text(
        revision, encoding="utf-8"
    )

    print("\nDownload completed successfully!")

    # Display downloaded files and sizes
    for file in sorted(raw_dir.rglob("*")):
        if file.is_file() and ".cache" not in file.parts:
            size = file.stat().st_size / (1024 * 1024)
            print(f"{file.relative_to(raw_dir)} - {size:.2f} MB")


if __name__ == "__main__":
    main()