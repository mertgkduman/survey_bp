"""Small semantic checks for independent selection and paired reporting."""
import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from standalone_report import publish
import numpy as np
from scipy.sparse import csr_matrix
from audit_core import binomial_interval, paired_stats, score_paths
from audit import parity_basis, independent_forms
from select_arms import select


class AuditTest(unittest.TestCase):
    def test_original_valid_selection_and_fallback(self):
        h, logical = csr_matrix([[1, 0]]), csr_matrix([[0, 1]])
        bits = np.array([[[1, 1], [1, 0]], [[0, 1], [0, 0]]])
        work = np.ones((2, 2, 4), dtype=np.int64)
        args = (h, logical, np.array([[2, 1], [3, 2]]), bits,
                np.ones((2, 1), dtype=int), np.zeros((2, 1), dtype=int),
                np.array([1, -1]), work, [3, 3], np.ones(2, dtype=int))
        result = score_paths(*args)
        self.assertEqual(result['logical'].tolist(), [False, True])
        self.assertEqual(result['detector'].tolist(), [False, True])
        with self.assertRaises(ValueError):
            score_paths(*args[:6], np.array([0, -1]), *args[7:])

    def test_independent_joint_rank_gate(self):
        basis = parity_basis(csr_matrix([[1, 1, 0, 0], [0, 1, 1, 0]]))
        self.assertFalse(independent_forms(((0, 2),), basis))
        self.assertTrue(independent_forms(((3,),), basis))
        self.assertFalse(independent_forms(((3,), (0, 2, 3)), basis))

    def test_paired_and_zero_count(self):
        result = paired_stats([1, 0], [0, 1])
        self.assertEqual((result['reference_only'], result['candidate_only'], result['difference']), (1, 1, 0))
        self.assertEqual(binomial_interval(0, 2)[0], 0)
        self.assertGreater(binomial_interval(0, 2)[1], 0)

    def test_report_paired_bank_validation(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            rows = [dict(case=1, code='c', p=.01, view='v', family='bp', arm=arm,
                         baseline='base', control=arm == 'base') for arm in ('base', 'affine')]
            (root / 'screen-design.json').write_text(json.dumps(rows))
            (root / 'expected-candidates.json').write_text(json.dumps([
                dict(code='c', view='v', family='bp', arm='affine')]))
            record = dict(bank='same', logical=np.zeros(256, bool), detector=np.zeros(256, bool),
                          block=np.zeros(256, bool), iterations=np.ones(256, int),
                          message_ops=np.ones(256, int), elapsed_ns=np.ones(256, int))
            records = {(1, 'base'): record, (1, 'affine'): record}
            publish(root, 'screen', records)
            self.assertTrue((root / 'choices.csv').exists())
            records[(1, 'affine')] = record | {'bank': 'different'}
            with self.assertRaises(ValueError):
                publish(root, 'screen', records)

    def test_selection_tie_and_missing_rows(self):
        expected = [dict(code='c', view='v', family='f', arm=a) for a in ('b', 'a')]
        rows = [x | dict(phase='screen', status='audited', shots=256, logical_errors=2,
                         block_failures=4, message_ops=8) for x in expected]
        choices, _ = select(expected, rows, 256)
        self.assertEqual(choices[0]['arm'], 'a')
        with self.assertRaises(ValueError):
            select(expected, rows[:1], 256)


if __name__ == '__main__':
    unittest.main()
