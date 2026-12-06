import pandas as pd


def validate_required_columns(
    df: pd.DataFrame,
    columns: list[str],
    name: str,
) -> None:

    missing = set(columns) - set(df.columns)

    if missing:
        raise ValueError(
            f"{name}: missing columns {sorted(missing)}"
        )


def validate_primary_key(
    df: pd.DataFrame,
    keys: list[str],
    name: str,
) -> None:

    validate_required_columns(df, keys, name)

    if df[keys].isna().any(axis=1).any():
        raise ValueError(f"{name}: NULL primary key")

    if df.duplicated(subset=keys).any():
        raise ValueError(f"{name}: duplicate primary key")


def validate_identifier(
    series: pd.Series,
    length: int,
    name: str,
    nullable: bool = False,
) -> None:

    if not nullable and series.isna().any():
        raise ValueError(f"{name}: NULL identifier")

    values = series.dropna().astype("string")

    valid = values.str.fullmatch(
        rf"[0-9]{{{length}}}"
    ).fillna(False)

    if not valid.all():
        raise ValueError(f"{name}: invalid identifier")


def validate_foreign_key(
    child: pd.Series,
    parent: pd.Series,
    name: str,
) -> None:

    invalid = child.dropna()[
        ~child.dropna().isin(parent.dropna())
    ]

    if not invalid.empty:
        raise ValueError(
            f"{name}: {len(invalid)} unresolved references"
        )


def validate_row_count(
    df: pd.DataFrame,
    expected: int,
    name: str,
) -> None:

    if len(df) != expected:
        raise ValueError(
            f"{name}: expected {expected}, actual {len(df)}"
        )