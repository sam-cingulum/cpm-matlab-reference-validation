"""Fabricated structure tests; no reference or frozen forecast values."""
import copy
import unittest
from pair_gate import check_direct_rows, GateError


def packed(shape):
    from math import prod
    return dict(shape=shape, words=['0000000000000000'] * prod(shape))


def outcome(status='returned'):
    return dict(status=status, error_id='' if status=='returned' else 'synthetic:error', error_message='' if status=='returned' else 'synthetic')


def sample():
    cases=[dict(id='smoke-divisible', n=4, k=2)]
    metadata=dict(schema='v1433-matlab-input-v1',mode='smoke',cases=cases)
    folds=[]
    for i in range(2):
        trace={key:packed([2,1]) for key in ('r','p','mask','beta','prediction')}
        screening=dict(status='returned',r=packed([2,1]),p=packed([2,1]),mask=packed([2,1]),train_summary=[])
        diagnostic=dict(status='returned',train_summary=[],held_summary=[],standalone_robustfit=dict(status='returned',beta=packed([2,1]),stats={'s':packed([1,1])}))
        folds.append(dict(fold=i+1,held_zero_based=[i*2,i*2+1],train_zero_based=[(1-i)*2,(1-i)*2+1],outcome=outcome(),trace=trace,screening=screening,diagnostic=diagnostic,console='',warning_id='',warning_message='',screening_console='',screening_warning_id='',screening_warning_message='',diagnostic_console='',diagnostic_warning_id='',diagnostic_warning_message=''))
    row=dict(id='smoke-divisible',source_outcome=outcome(),source_console='',source_warning_id='',source_warning_message='',source_prediction=packed([4,1]),permutation_zero_based=[0,1,2,3],post_source_rng=packed([1,4]),standalone=dict(status='reconstructed',folds=folds,omitted_zero_based=[],all_folds_returned=True,equals_original_words=True,prediction=packed([4,1])))
    return [row],metadata


class PairGate(unittest.TestCase):
    def test_complete_capture(self):
        rows,metadata=sample()
        check_direct_rows(rows,metadata)

    def test_bad_word_or_shape(self):
        for bad in ['x','000000000000000G']:
            rows,metadata=sample()
            rows[0]['standalone']['folds'][0]['trace']['beta']['words'][0]=bad
            with self.assertRaises(GateError):
                check_direct_rows(rows,metadata)
        rows,metadata=sample()
        rows[0]['source_prediction']['shape']=[3,1]
        with self.assertRaises(GateError):
            check_direct_rows(rows,metadata)

    def test_case_fold_and_rng_identity(self):
        for mutate in (
            lambda r:r.update(id='wrong'),
            lambda r:r.update(permutation_zero_based=[0,1,1,3]),
            lambda r:r['standalone']['folds'][0].update(held_zero_based=[1,0]),
            lambda r:r.update(post_source_rng=packed([4,1])),
            lambda r:r['standalone']['folds'].pop(),
        ):
            rows,metadata=sample()
            mutate(rows[0])
            with self.assertRaises(GateError):
                check_direct_rows(rows,metadata)

    def test_source_error_retained_but_not_ordinary_smoke(self):
        rows,metadata=sample()
        row=rows[0]
        row.update(source_outcome=outcome('source_error'),source_prediction=packed([0,0]))
        row['standalone']['equals_original_words']=False
        with self.assertRaises(GateError):
            check_direct_rows(rows,metadata)
        metadata['mode']='holdout'
        check_direct_rows(rows,metadata)
        metadata['mode']='smoke'
        row['id']=metadata['cases'][0]['id']='smoke-constant'
        check_direct_rows(rows,metadata)

    def test_diagnostic_error_retained_but_not_ordinary_smoke(self):
        rows,metadata=sample()
        rows[0]['standalone']['folds'][0]['diagnostic']['standalone_robustfit']={'status':'diagnostic_error'}
        with self.assertRaises(GateError):
            check_direct_rows(rows,metadata)
        metadata['mode']='holdout'
        check_direct_rows(rows,metadata)


if __name__=='__main__':
    unittest.main()
