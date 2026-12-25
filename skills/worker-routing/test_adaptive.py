import json, pathlib, subprocess, sys, tempfile, unittest, time
class Routing(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log=pathlib.Path(tmp.name)/'log'
        self.log.touch()
    def cli(self,*args,fail=False):
        p=subprocess.run([sys.executable,str(pathlib.Path(__file__).with_name('perf.py')),'--log',str(self.log),*args],capture_output=True,text=True)
        self.assertEqual(p.returncode!=0,fail,p.stderr+p.stdout)
        return p.stdout
    def add(self,effort='medium',*more):
        self.cli('add','--type','audit','--model','neon','--effort',effort,'--complexity','3','--task','same','--attempts','0','--interventions','0','--note','ok','--outcome','pass','--blocker','none','--ktok','1',*more)
        return json.loads(self.log.read_text().splitlines()[-1])
    def test_same_name(self):
        first=self.add()
        self.add('high')
        args=['rework','--task','same','--cycles','1','--note','bug']
        self.cli(*args,fail=True)
        self.cli(*args,'--run-id',first['run_id'])
        result=self.cli('route','--type','audit','--complexity','3')
        self.assertIn('neon-medium: 1/0/0 p/pt/f, 1 reworked',result)
        self.assertIn('neon-high: 1/0/0 p/pt/f, 0 reworked',result)
    def route(self,kind,*args):
        return self.cli('route','--complexity','3','--type',kind,*args).splitlines()[0]
    def test_roles(self):
        self.assertTrue(self.route('frontend','--orchestrator','codex').startswith('route: astra-medium'))
        self.assertTrue(self.route('media-check','--orchestrator','codex').startswith('route: astra-medium'))
        self.assertTrue(self.route('coding','--orchestrator','codex').startswith('route: none'))
        self.assertTrue(self.route('review','--orchestrator','codex','--only','neon-high').startswith('route: none'))
        self.assertTrue(self.route('review','--orchestrator','codex').startswith('route: sonnet-high'))
        self.assertTrue(self.route('coding','--orchestrator','codex','--only','opus-high').startswith('route: none'))
        self.assertTrue(self.route('fact-check','--orchestrator','codex').startswith('route: helium-high'))
        self.assertTrue(self.route('fact-check','--orchestrator','codex','--after','helium-high','neon-high').startswith('route: none'))
        self.assertTrue(self.route('pre-pr','--orchestrator','codex','--after','helium-high','neon-high').startswith('route: sonnet-high'))
    def test_time_to_acceptance(self):
        for _ in range(5):
            self.add('medium','--wall-min','20')
            self.add('high','--wall-min','3')
        self.assertTrue(self.route('audit').startswith('route: neon-high'))
    def test_automatic_time(self):
        r=self.add('medium','--started-at',str(time.time()-120))
        self.assertAlmostEqual(r['wall_min'],2,places=1)
    def test_native_usage(self):
        f=self.log.with_suffix('.events')
        f.write_text('prefix\n'+json.dumps(dict(type='turn.completed',usage=dict(input_tokens=3200,cached_input_tokens=2000,output_tokens=400)))+'\n')
        row=self.add('high','--events',str(f))
        self.assertEqual((row['uncached_input'],row['cached_input'],row['output_tokens'],row['ktok']),(1200,2000,400,4))
    def test_legacy(self):
        def old(e):
            return dict(type='audit',model='neon-gemini-4',effort=e,complexity=3,task='reuse',outcome='pass',ktok=2)
        self.log.write_text(''.join(json.dumps(x)+'\n' for x in [old('medium'),dict(kind='rework',task='reuse'),old('high')]))
        out=self.cli('route','--complexity','3','--type','audit')
        self.assertIn('neon-high: 1/0/0 p/pt/f, 0 reworked',out)
    def test_external_worker_duration(self):
        events=self.log.with_suffix('.jsonl')
        subprocess.run(['bash',str(pathlib.Path(__file__).with_name('run-external.sh')),str(events),'0','echo','ready'],check=True)
        row=self.add('medium','--events',str(events))
        self.assertIsNotNone(row['wall_min'])
    def test_attack_respects_allowed_pairs(self):
        self.assertTrue(self.route('attack','--orchestrator','claude').startswith('route: helium-high'))
        self.assertTrue(self.route('attack','--orchestrator','claude','--after','helium-high').startswith('route: neon-high'))
        self.assertTrue(self.route('attack','--orchestrator','claude','--only','opus-high').startswith('route: opus-high'))
    def test_codex_attacks_fall_back_to_claude_like_claude_does(self):
        for orchestrator in ('claude','codex'):
            with self.subTest(orchestrator=orchestrator):
                self.assertTrue(self.route('attack','--orchestrator',orchestrator).startswith('route: helium-high'))
                self.assertTrue(self.route('attack','--orchestrator',orchestrator,'--after','helium-high','neon-high').startswith('route: sonnet-high'))
