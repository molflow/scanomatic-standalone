import csv
import unicodedata
from collections import defaultdict
from collections.abc import Callable
from enum import Enum
from pathlib import Path

import chardet
import numpy as np

from scanomatic.data_processing.phenotyper import Phenotyper


class Preprocessing(Enum):

    AsLoaded = (1, 0)
    Warringer2003_S_cerevisae = (0.191, 0, 0.499, 1, 0)
    Precog2016_S_cerevisiae = (0.82673123484708266, 0, 1, 0)
    Precog2016_E_coli = (0.75389848795692815, 0, 1, 0)
    Precog2016_Sz_pombe = (0.64672463774234579, 0, 1, 0)
    Precog2016_P_pastori = (0.5653284345804932, 0, 1, 0)
    Precog2016_C_albicans = (0.5790256635480614, 0, 1, 0)

    def __call__(self, data: np.ndarray) -> np.ndarray:

        return np.poly1d(self.value)(data)


def _get_row_length(row: list[str]) -> int:

    return len(tuple(e for e in row if e and e != ' '))


def _get_row_is_possible_at_length(row: list[str], length: int) -> bool:

    return any(e.strip() for e in row) and len(row) >= length


def _count_row_lengths(data: dict[int, list[str]]) -> dict[int, int]:

    counts = defaultdict(int)
    for i in data:
        counts[_get_row_length(data[i])] += 1
    return counts


def _get_count_mode(counts: dict[int, int]) -> int | None:

    max_val = 0
    max_key = None

    for key in counts:
        if counts[key] > max_val:
            max_val = counts[key]
            max_key = key
    return max_key


def _parse_non_data(
    data: dict[int, list[str]], mode: int, include_until: int = -1
) -> tuple[list[str], ...]:

    return tuple(
        data[i] for i in data
        if _get_row_length(data[i]) < mode or i < include_until
    )


def _parse_data(
    data: dict[int, list[str]], mode: int, time_scale: float, start_row: int = 0
) -> tuple[list[str], np.ndarray, np.ndarray]:

    all_data = tuple(
        data[i][:mode] for i in data
        if _get_row_is_possible_at_length(data[i], mode) and i >= start_row
    )
    values = np.array(all_data[1:], dtype=object)

    if values.size == 0:
        print("No data to parse")
        raise ValueError("No data")

    try:
        time = values[:, 0].astype(float) / time_scale
    except ValueError:
        def f(v: str) -> float:
            return sum(
                float(a) * b for a, b in zip(v.split(":"), (1, 1/60., 1/3600.))
            )

        print(
            "Failed direct parsing for time in decimal format, attempting clock format"  # noqa: E501
        )
        time = np.frompyfunc(f, 1, 1)(values[:, 0])

    except IndexError:
        print("Failed parsing data {0}".format(values))
        raise

    column_start = max(1, values.shape[1] - 200)

    headers = all_data[0][column_start:]

    try:
        values = values[:, column_start:].astype(float)
    except ValueError:
        try:
            values = np.array(
                [
                    [val if val else None for val in row[column_start:]]
                    for row in values
                ],
                dtype=float,
            )
        except ValueError:
            print(
                f"Failed to interpret data ({len(values)} rows, type ({values.dtype})) as floats",  # noqa: E501
            )
            raise

    return headers, np.asarray(time, dtype=float), values


def csv_loader(path: str | Path) -> dict[int, list[str]]:
    raw = Path(path).read_bytes()
    encoding = chardet.detect(raw)['encoding'] or 'utf-8'
    text = unicodedata.normalize('NFKD', raw.decode(encoding))
    lines = text.encode('ascii', 'ignore').decode('ascii').splitlines()
    if not lines:
        return {}

    # Bioscreen exports can begin with metadata that uses different delimiters.
    sample = lines[10] if len(lines) > 10 else lines[-1]
    dialect = csv.Sniffer().sniff(sample)
    return dict(enumerate(csv.reader(lines, dialect=dialect)))


def parse(
    path: str | Path, time_scale: float = 36000
) -> tuple[tuple[list[str], np.ndarray, np.ndarray] | None, tuple[list[str], ...]]:
    data = csv_loader(path)
    mode_length = _get_count_mode(_count_row_lengths(data))
    if mode_length is None:
        return None, tuple(data.values())
    rows = max(data.keys()) + 1
    i = 0
    ret = None
    while i < rows:
        try:
            ret = _parse_data(data, mode_length, time_scale, start_row=i)
            break
        except ValueError:
            i += 1

    return ret, _parse_non_data(data, mode_length, include_until=i)


def load(
    path: str | Path | None = None,
    data: np.ndarray | None = None,
    times: np.ndarray | None = None,
    time_scale: float = 36000,
    reshape: bool = True,
    preprocess: Callable[[np.ndarray], np.ndarray] = Preprocessing.Precog2016_S_cerevisiae,
) -> Phenotyper | None:
    """Loads a phenotyper object for a bioscreen experiment

    :param path: Path to the bioscreen data file
    :param data: If not path is supplied, data should be the growth data
    :param times: If not path is supplied, should be times-vector in hours
    :param time_scale: How many units per hour time is reported if not in hours
    :param reshape: If data should be reshaped as 2 ten by ten plates.
    :param preprocess: If imported data should have their values transformed.
        Typically by some polynomial. For standard options use one of the
        `Preprocessing` values. You can also supply your own function that
        takes the element-wise value and returns a corresponding
        pre-processed value:
        ```yprim = f(y)```
    :return:
    """
    if path:
        try:
            parsed, _ = parse(path, time_scale=time_scale)
            if parsed is None:
                return None
            _, times, data = parsed
        except TypeError:
            print("*** Could not parse data***")
            return None

    if data is None:
        return None
    data = preprocess(data)
    data = data.T
    if data.shape[0] == 200:
        if reshape:
            data = np.array([
                data[:100].reshape(10, 10, *data.shape[1:]),
                data[100:].reshape(10, 10, *data.shape[1:]),
            ])
        else:
            data = np.array([[data[:100]], [data[100:]]])
    elif data.shape[0] == 100:
        if reshape:
            data = np.array([data.reshape(10, 10, *data.shape[1:])])
        else:
            data = np.array([data])
    else:
        data = data.reshape((1, ) * (4 - data.ndim) + data.shape)

    return Phenotyper(data, times_data=times)
