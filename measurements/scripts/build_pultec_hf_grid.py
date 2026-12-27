"""Generate the HF reference acquisition matrix as JSON on stdout."""

import itertools
import json


BOOST_FREQUENCIES_KHZ = (3, 4, 5, 8, 10, 12, 16)
CUT_FREQUENCIES_KHZ = (5, 10, 20)
SAMPLE_RATES = (44100, 48000, 96000)


def rows():
    for rate in SAMPLE_RATES:
        yield dict(rate=rate, group="neutral", boost_khz=8, boost=0, bandwidth=5,
                   cut_khz=10, cut=0)
        for frequency, amount, bandwidth in itertools.product(
            BOOST_FREQUENCIES_KHZ, (2, 5, 10), (0, 5, 10)
        ):
            yield dict(rate=rate, group="boost", boost_khz=frequency, boost=amount,
                       bandwidth=bandwidth, cut_khz=10, cut=0)
        for frequency, amount in itertools.product(CUT_FREQUENCIES_KHZ, (2, 5, 10)):
            yield dict(rate=rate, group="cut", boost_khz=8, boost=0, bandwidth=5,
                       cut_khz=frequency, cut=amount)
        for boost_khz, cut_khz in itertools.product(BOOST_FREQUENCIES_KHZ, CUT_FREQUENCIES_KHZ):
            yield dict(rate=rate, group="joint_holdout", boost_khz=boost_khz, boost=7,
                       bandwidth=3, cut_khz=cut_khz, cut=4)


if __name__ == "__main__":
    print(json.dumps({"schema": "altair-eq.pultec-hf-grid/1",
                      "lf": {"frequency_hz": 30, "boost": 0, "attenuation": 0},
                      "rows": list(rows())}, indent=2))
