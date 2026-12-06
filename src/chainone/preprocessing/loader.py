from pathlib import Path

import pandas as pd
import yaml


def load_config(path: str | Path) -> dict:
    with Path(path).open(encoding="utf-8") as file:
        return yaml.safe_load(file)


def load_csv(
    path: str | Path,
    required_columns: list[str] | None = None,
    null_token: str = "__DART_NULL__",
) -> pd.DataFrame:

    path = Path(path)

    if not path.is_file():
        raise FileNotFoundError(f"Source not found: {path}")

    df = pd.read_csv(
        path,
        dtype="string",
        encoding="utf-8-sig",
        keep_default_na=False,
        na_values=[null_token, ""],
    )

    if required_columns:
        missing = set(required_columns) - set(df.columns)

        if missing:
            raise ValueError(
                f"{path.name}: missing columns {sorted(missing)}"
            )

    return df