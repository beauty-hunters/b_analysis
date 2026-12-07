"""Module containing utility functions for working with dataframes."""
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

def read_parquet_in_batches(file_path, selections=None, batch_size=1000000):
    """
    Read a Parquet file in batches and return a concatenated DataFrame.

    Parameters:
    file_path (str): The path to the Parquet file.
    selections (str, optional): A string representing the selection criteria to apply to each batch. Defaults to None.
    batch_size (int, optional): The number of rows to read per batch. Defaults to 1000000.

    Returns:
    pandas.DataFrame: The concatenated DataFrame.

    """
    parquet_file = pq.ParquetFile(file_path)
    df = []
    for batch in parquet_file.iter_batches(batch_size):
        batch_df = batch.to_pandas()
        if selections is not None:
            batch_df = batch_df.query(selections)
        df.append(batch_df)
    return pd.concat(df)


def remove_duplicates(df):
    """
    Remove duplicated candidates from the DF, based on pT, eta, and phi
    """

    columns = ["fPt", "fEta", "fPhi"]
    tolerances = [1e-5, 1e-5, 1e-5]

    # Sort by pT
    df_sorted = df.sort_values("fPt").copy()
    values = df_sorted[columns].to_numpy()

    keep = np.ones(len(df_sorted), dtype=bool)

    for i, _ in enumerate(values):
        if not keep[i]:
            continue

        j = i + 1
        while j < len(values) and values[j, 0] - values[i, 0] <= tolerances[0]:
            if keep[j] and np.all(
                np.isclose(values[j], values[i], atol=tolerances, rtol=0)
            ):
                keep[j] = False
            j += 1

    df_unique = df_sorted.iloc[np.where(keep)[0]].copy()

    return df_unique
