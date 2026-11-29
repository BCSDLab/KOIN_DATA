import importlib.util
from pathlib import Path
import tempfile
import unittest
from flask import Flask

spec=importlib.util.spec_from_file_location('gold_cache_candidate',Path(__file__).with_name('superset_config.py'))
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class GoldCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.app=Flask(__name__)
        self.a=module.GoldOnlyFileSystemCache(self.temp.name,default_timeout=60,mode=0o600)
        self.b=module.GoldOnlyFileSystemCache(self.temp.name,default_timeout=60,mode=0o600)

    def request(self,dataset):
        return self.app.test_request_context('/api/v1/chart/data',method='POST',json={'datasource':{'id':dataset,'type':'table'}})

    def test_gold_cache_shared_across_worker_instances(self):
        with self.request(34):
            self.assertTrue(self.a.set('key',{'value':1691}))
            self.assertEqual(self.b.get('key'),{'value':1691})

    def test_non_gold_cannot_read_or_write_cached_data(self):
        with self.request(34):self.a.set('key',1691)
        with self.request(1):
            self.assertIsNone(self.b.get('key'))
            self.assertFalse(self.b.set('other',22))
            self.assertFalse(self.b.add('third',22))
        with self.request(34):
            self.assertIsNone(self.a.get('other'))
            self.assertIsNone(self.a.get('third'))

    def test_no_request_context_is_not_cached(self):
        self.assertFalse(self.a.set('key',1691));self.assertIsNone(self.b.get('key'))

    def test_wrong_datasource_shape_is_not_cached(self):
        with self.app.test_request_context(json={'datasource':{'id':34,'type':'query'}}):
            self.assertFalse(self.a.set('key',1691))
        with self.app.test_request_context(json={'datasource':{'id':'34','type':'table'}}):
            self.assertFalse(self.a.set('key',1691))

    def test_cache_factory_uses_the_same_scoping(self):
        cache=module.GoldOnlyFileSystemCache.factory(self.app,module.DATA_CACHE_CONFIG,[],{})
        with self.request(1):self.assertFalse(cache.set('not_gold',1))


if __name__=='__main__':unittest.main()
