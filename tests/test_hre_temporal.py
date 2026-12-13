import copy
import unittest
from historical_kernel.temporal import interval, query, t0, validate_ledger

class TemporalTests(unittest.TestCase):
    def setUp(self):
        self.e=dict(id='e',review_status='reviewed',source_role='contemporaneous',record_time=['1938-05-20']*2,edition_time=['1938-05-20']*2,event_time=['1938-05-19']*2)
        self.a=dict(evidence_id='e',actor_id='a',review_status='reviewed',proof_ids=['p'],available_time=['1938-05-21']*2)
    def test_valid(self): self.assertTrue(t0(self.e,self.a,'a','1938-05-26')[0])
    def test_exclusions(self):
        cases=[('e','source_role','retrospective'),('e','source_role','later_edition'),('e','review_status','draft'),('e','record_time',None),('e','edition_time',None),('e','edition_time',['1952-01-01','1952-12-31']),('e','record_time',['1938-05-26']*2),('e','event_time',['1938-05-25','1938-05-27']),('a','available_time',None),('a','available_time',['1938-05-26']*2),('a','available_time',['1938-05-25','1938-05-27']),('a','available_time',['1938-05-19']*2),('a','actor_id','b'),('a','proof_ids',[]),('a','review_status','draft'),('a','evidence_id','another')]
        for target,key,value in cases:
            with self.subTest(target=target,key=key,value=value):
                e,a=copy.deepcopy(self.e),copy.deepcopy(self.a)
                (e if target=='e' else a)[key]=value
                self.assertFalse(t0(e,a,'a','1938-05-26')[0])
    def test_interval_errors(self):
        for x in [['1938-02-30']*2,['1938-05-27','1938-05-26'],['1938','1938'],['19380520']*2,[]]:
            with self.subTest(x=x), self.assertRaises(ValueError): interval(x)
    def test_proof_from_future(self):
        e=dict(self.e,locator_id='l'); p=dict(e,id='p',edition_time=['1938-06-01']*2)
        ledger=dict(evidence=[e,p],actors=[{'id':'a'}],availability=[self.a],claims=[])
        self.assertFalse(query(ledger,{'l':{}},'a','1938-05-26')[0]['admitted'])
    def test_self_proof(self):
        ledger=dict(evidence=[dict(self.e,locator_id='l')],actors=[{'id':'a'}],availability=[dict(self.a,proof_ids=['e'])],claims=[])
        with self.assertRaises(ValueError): validate_ledger(ledger,{'l':{}})

