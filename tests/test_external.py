import unittest
from copy import deepcopy
from mediakiosk.config import load,validate

class ExternalConfigTests(unittest.TestCase):
    def setUp(self):
        self.cfg=load('/nonexistent/mediakiosk.json'); self.app=self.cfg['applications'][0]
        self.app.update(type='external',executable='/usr/bin/python3',arguments=['-c','print("literal; $(text)")'])
    def test_literal_arguments(self):self.assertIs(validate(self.cfg),self.cfg)
    def test_invalid_arguments(self):
        for args in ('--app URL',[None],['bad\0value'],None):
            self.app['arguments']=args
            self.assertRaises(ValueError,validate,self.cfg)
    def test_invalid_executable(self):
        for exe in ('',None,'-oops','bad\0value'):
            self.app['executable']=exe
            self.assertRaises(ValueError,validate,self.cfg)
