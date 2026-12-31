"""
Smart CSV Loader — encoding/delimiter detection, chunked loading
"""
from collections.abc import Iterator
from pathlib import Path

import pandas as pd
from charset_normalizer import from_bytes

from pipeline.core.logger import get_logger

logger = get_logger(__name__)


class CSVLoader:
    def __init__(
        self,
        chunk_size: int | None = None,
        max_sample_rows: int = 10_000,
        encoding: str | None = None,
        delimiter: str | None = None,
    ):
        self.chunk_size = chunk_size
        self.max_sample_rows = max_sample_rows
        self.encoding = encoding
        self.delimiter = delimiter

    def detect_encoding(self, file_path: Path) -> str:
        if self.encoding:
            return self.encoding
        with open(file_path, "rb") as f:
            raw = f.read(min(100_000, file_path.stat().st_size))
        result = from_bytes(raw)
        best = result.best()
        encoding = best.encoding if best else "utf-8"
        logger.info(f"Detected encoding: {encoding} (coherence: {best.percent_coherence:.2f})")
        return encoding

    def detect_delimiter(self, file_path: Path, encoding: str) -> str:
        if self.delimiter:
            return self.delimiter
        with open(file_path, encoding=encoding, newline="") as f:
            sample = f.read(5000)
        delimiters = [",", ";", "\t", "|", ":"]
        best_delim = ","
        max_cols = 0
        for delim in delimiters:
            try:
                cols = len(sample.split("\n")[0].split(delim))
                if cols > max_cols:
                    max_cols = cols
                    best_delim = delim
            except Exception:
                continue
        logger.info(f"Detected delimiter: '{best_delim}' ({max_cols} columns)")
        return best_delim

    def load(self, file_path: Path) -> pd.DataFrame:
        encoding = self.detect_encoding(file_path)
        delimiter = self.detect_delimiter(file_path, encoding)
        logger.info(f"Loading {file_path} (encoding={encoding}, delimiter='{delimiter}')")
        df = pd.read_csv(
            file_path,
            encoding=encoding,
            sep=delimiter,
            low_memory=False,
            on_bad_lines="skip",
        )
        logger.info(f"Loaded: {df.shape[0]} rows × {df.shape[1]} columns")
        return df

    def load_chunked(self, file_path: Path) -> Iterator[pd.DataFrame]:
        if not self.chunk_size:
            yield self.load(file_path)
            return
        encoding = self.detect_encoding(file_path)
        delimiter = self.detect_delimiter(file_path, encoding)
        logger.info(f"Loading in chunks of {self.chunk_size:,}")
        for i, chunk in enumerate(pd.read_csv(
            file_path,
            encoding=encoding,
            sep=delimiter,
            chunksize=self.chunk_size,
            low_memory=False,
            on_bad_lines="skip",
        )):
            logger.debug(f"Chunk {i+1}: {chunk.shape[0]} rows")
            yield chunk

    def sample(self, file_path: Path, n: int = 1000) -> pd.DataFrame:
        encoding = self.detect_encoding(file_path)
        delimiter = self.detect_delimiter(file_path, encoding)
        return pd.read_csv(file_path, encoding=encoding, sep=delimiter, nrows=n)


def load_csv(file_path: str | Path, **kwargs) -> pd.DataFrame:
    """Convenience function."""
    return CSVLoader(**kwargs).load(Path(file_path))
