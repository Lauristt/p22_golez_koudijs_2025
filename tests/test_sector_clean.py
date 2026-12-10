"""Check that source normalization leaves research eligibility to feature preparation."""

import pandas as pd

from p22.sector.clean import tidy_accounts
from p22.sector.features import accounting_features


def test_tidy_accounts_preserves_ineligible_economics_and_does_not_create_signals():
    raw = pd.DataFrame(
        {
            "gvkey": ["A", "A", "B", "B"],
            "fyear": [2000, 2002, 2000, 2000],
            "datadate": ["2000-12-31", "2002-12-31", "2000-12-31", "2000-12-31"],
            "pdate": [None] * 4,
            "fdate": [None] * 4,
            "ni": ["-3", "2", "5", "6"],
            "dvc": ["0", "1", "1", "1"],
        }
    )
    cfg = {
        "retrieval_cutoff": "2003-12-31",
        "payout_window_years": 2,
        "accounting_lag_months": 6,
    }
    tidy, duplicates = tidy_accounts(raw, cfg)
    assert duplicates == 2
    assert tidy.fyear.tolist() == [2000, 2002]
    assert tidy.ni.tolist() == [-3, 2]
    assert not {"payout", "eligible_payout", "available_date", "ni_sum"} & set(tidy)
    features, _ = accounting_features(tidy, cfg)
    assert features.payout.isna().all()  # Nonconsecutive years do not form a signal.
