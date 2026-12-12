from eegqc.regression import compare_baseline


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