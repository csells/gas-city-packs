"""The pack's site client (website.py), run as the agent runs it.

    python3 -m unittest discover -s tests -v

These are the hermetic tests of csells/sb8's chris-bot/tests/skill-site.test.py (CredentialTests and
DocumentationTests), held to this pack's copy: the write credential is read from OpenBao through the home-lab
client (a stand-in here) and sent as Access headers to an endpoint that records them. The tests that run the client
against the real endpoint stay in sb8, where CHRIS_BOT_SKILL_SITE can point them at this copy.
"""
import http.server,json,os,shutil,subprocess,sys,tempfile,threading,unittest
from pathlib import Path
skill=Path(__file__).resolve().parents[1]/'packs/chrisbot/agents/chris/skills/chris-bot'
script=(skill/'scripts/website.py').resolve()

class Run:
 """One command: its exit code, parsed output, stderr and the requests it logged."""
 def __init__(self,origin,*args,auth=None,stdin=None,env=None):
  with tempfile.TemporaryDirectory() as d:
   log=Path(d)/'http.jsonl'
   e={k:v for k,v in os.environ.items() if not k.startswith('CHRIS_BOT_')}
   e.update({'CHRIS_BOT_BDP_ORIGIN':origin,'CHRIS_BOT_HTTP_LOG':str(log),'CHRIS_BOT_OBO_KV':'/nonexistent/obo_kv.py',**({'CHRIS_BOT_BDP_AUTH':auth} if auth else {}),**(env or {})})
   r=subprocess.run([sys.executable,str(script),*args],capture_output=True,text=True,input=stdin,timeout=120,env=e)
   self.log=log.read_text() if log.exists() else ''
   self.requests=[json.loads(l) for l in self.log.splitlines()]
  self.code,self.err,self.text=r.returncode,r.stderr,r.stdout
  self.out=json.loads(r.stdout) if r.stdout.strip() else None
 def writes(self):return [q for q in self.requests if q['method']!='GET']

class DocumentationTests(unittest.TestCase):
 def test_the_skill_states_the_412_rule_and_the_credential_rule(self):
  top=' '.join((skill/'SKILL.md').read_text().split());site=' '.join((skill/'references/site.md').read_text().split())
  self.assertIn('references/site.md',top);self.assertIn('refused (412)',top);self.assertIn('OpenBao',top)
  for words in ['Nothing was written and nothing is tried again','Never rerun the write with the new revision on your own',
                'reads it from OpenBao for each run','never print it','Reads never send it']:self.assertIn(words,site)
  for command in ['home','topic','feed','on-this-day','read','pages','draft','upload','publish','edit','unpublish','delete','history','restore','drafts']:
   self.assertRegex(site,r'`'+command+r'[ `]',command)

class HostTests(unittest.TestCase):
 def test_the_pack_names_bdp_sellsbrothers_com_and_never_the_old_host(self):
  pack=skill.parents[3]
  self.assertIn("'https://bdp.sellsbrothers.com'",(skill/'scripts/bdp.py').read_text())
  for f in [pack/'README.md',pack/'agents/chris/prompt.template.md']:self.assertIn('https://bdp.sellsbrothers.com/',f.read_text(),f)
  for f in pack.rglob('*'):
   if f.is_file() and '__pycache__' not in f.parts:self.assertNotIn('chris-bot.sellsbrothers.com',f.read_text(),f)

class Recorder:
 """An endpoint that records each request's method, path and headers, and answers a create."""
 def __init__(self):
  self.asked=[];outer=self
  class Handler(http.server.BaseHTTPRequestHandler):
   def answer(self):
    n=int(self.headers.get('Content-Length') or 0);self.rfile.read(n)
    outer.asked.append({'method':self.command,'path':self.path,'headers':{k.lower():v for k,v in self.headers.items()}})
    raw=json.dumps({'scope':'x','id':'2026/x.md','rev':'1'}).encode()
    self.send_response(201);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
   do_POST=do_GET=answer
   def log_message(self,*a):pass
  self.server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler);self.origin='http://127.0.0.1:%d'%self.server.server_address[1]
  threading.Thread(target=self.server.serve_forever,daemon=True).start()
 def __enter__(self):return self
 def __exit__(self,*a):self.server.shutdown();self.server.server_close()

FAKE_OBO='''import json,os,sys
log=os.environ['FAKE_OBO_LOG'];args=sys.argv[1:]
open(log,'a').write(json.dumps(args)+'\\n')
if args[0]=='open':print('t1234abcd')
elif args[0]=='get':
 if os.environ.get('FAKE_OBO_FAIL'):sys.exit('obo_kv: guest step failed (1): no such secret')
 sys.stdout.write({'client_id':'id-from-openbao.access','client_secret':'secret-from-openbao'}[args[-1]])
elif args[0]=='close':print('closed')
'''
class CredentialTests(unittest.TestCase):
 """By default the write credential is read from OpenBao for the run, through the home-lab client."""
 def setUp(self):
  self.dir=Path(tempfile.mkdtemp());self.obo=self.dir/'obo_kv.py';self.obo.write_text(FAKE_OBO);self.log=self.dir/'obo.log'
 def tearDown(self):shutil.rmtree(self.dir,ignore_errors=True)
 def run_draft(self,origin,**env):
  return Run(origin,'draft','--title','From OpenBao','--body-file','-',stdin='# From OpenBao\n',
             env={'CHRIS_BOT_OBO_KV':str(self.obo),'FAKE_OBO_LOG':str(self.log),**env})
 def calls(self):return [json.loads(l) for l in self.log.read_text().splitlines()]
 def test_the_service_token_is_read_from_openbao_and_sent_as_access_headers(self):
  with Recorder() as e:
   run=self.run_draft(e.origin)
   self.assertEqual(run.code,0,run.err)
   sent=e.asked[0]['headers']
   self.assertEqual((sent.get('cf-access-client-id'),sent.get('cf-access-client-secret')),('id-from-openbao.access','secret-from-openbao'))
  self.assertEqual(self.calls(),[['open','--prefix','home-lab/chris-bot'],['get','--task','t1234abcd','bdp-writer','client_id'],
                                 ['get','--task','t1234abcd','bdp-writer','client_secret'],['close','--task','t1234abcd']])
  for where in (run.log,run.text,run.err):self.assertNotIn('secret-from-openbao',where)
 def test_the_openbao_task_is_closed_after_a_failed_read(self):
  with Recorder() as e:
   run=self.run_draft(e.origin,FAKE_OBO_FAIL='1')
   self.assertEqual((run.code,run.text,e.asked),(1,'',[]),run.err);self.assertIn('no such secret',run.err)
  self.assertEqual(self.calls()[-1],['close','--task','t1234abcd'])

if __name__=='__main__':unittest.main()
