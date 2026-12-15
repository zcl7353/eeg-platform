from eegqc.regression import compare_baseline
import json
from pathlib import Path


def test_bad_fixture_has_at_least_one_bad_channel():
    path = (
        Path(__file__).resolve().parents[1]
        / 'baselines'
        / 'regression_bad_default.json'
    )
    baseline = json.loads(path.read_text(encoding='utf-8'))

    assert any(
        channel['bad_ptp']
        for channel in baseline['channels']
    )

def make_baseline(
        std_uv=1.0,
        bad_ptp=False,
        rule_hash='rule-1',
        file_hash='file-1',
):
    return {
        'schema_version': 1,
        'file': {'name': 'a.edf', 'sha256': file_hash},
        'rule_set': 'default',
        'rule_hash': rule_hash,
        'summary': {'n_channels': 1, 'sfreq': 100.0},
        'channels': [
            {
                'channel': 'Cz',
                'peak_to_peak_uv': 10.0,
                'std_uv': std_uv,
                'std_raw_uv': 2.0,
                'bad_ptp': bad_ptp,
                'flat_raw': False,
                'flat_processed': False,
            }
        ]
    }


def test_identical_baseline_has_no_issues():
    baseline = make_baseline()
    assert compare_baseline(baseline, baseline) == []


def test_local_change_is_reported():
    issues = compare_baseline(
        make_baseline(),
        make_baseline(bad_ptp=True),
    )

    assert any('Cz.bad_ptp' in issue for issue in issues)


def test_file_change_invalidates_baseline():
    issues = compare_baseline(
        make_baseline(),
        make_baseline(file_hash='file-2'),
    )

    assert any('file sha256 changed' in issue for issue in issues)


def test_numeric_change_within_tolerance_passes():
    baseline = make_baseline()
    candidate = make_baseline()
    candidate['channels'][0]['std_uv'] = 1 + 5e-7

    assert compare_baseline(baseline, candidate) == []


def test_numeric_change_beyond_tolerance_fails():
    baseline = make_baseline()
    candidate = make_baseline()
    candidate['channels'][0]['std_uv'] = 1.000003

    issues = compare_baseline(baseline, candidate)

    assert any('Cz.std_uv' in issue for issue in issues)


def test_missing_channel_is_reported():
    baseline = make_baseline()
    candidate = make_baseline()
    candidate['channels'][0]['channel'] = 'Pz'

    issues = compare_baseline(baseline, candidate)

    assert any('通道只出现在一侧' in issue for issue in issues)


import math

def test_both_nan_passes():
    baseline = make_baseline()
    candidate = make_baseline()
    baseline['channels'][0]['std_uv'] = math.nan
    candidate['channels'][0]['std_uv'] = math.nan

    assert compare_baseline(baseline, candidate) == []


def test_one_sided_nan_is_reported():
    baseline = make_baseline()
    candidate = make_baseline()
    baseline['channels'][0]['std_uv'] = math.nan

    issues = compare_baseline(baseline, candidate)

    assert any('NaN' in issue for issue in issues)


def test_rule_hash_change_is_reported():
    issues = compare_baseline(
        make_baseline(),
        make_baseline(rule_hash='rule-2'),
    )

    assert any('rule hash changed' in issue for issue in issues)


def test_normal_fixture_has_no_bad_or_flat_channels():
    path = (
        Path(__file__).resolve().parents[1]
        / 'baselines'
        / 'regression_normal_default.json'
    )
    baseline = json.loads(path.read_text(encoding='utf-8'))

    assert all(
        not channel['bad_ptp']
        for channel in baseline['channels']
    )
    assert all(
        not channel['flat_raw']
        for channel in baseline['channels']
    )


def test_mixed_fixture_has_flat_channel():
    path = (
        Path(__file__).resolve().parents[1]
        / 'baselines'
        / 'regression_default.json'
    )
    baseline = json.loads(path.read_text(encoding='utf-8'))

    assert any(
        channel['flat_raw']
        for channel in baseline['channels']
    )
    assert all(
        not channel['bad_ptp']
        for channel in baseline['channels']
    )