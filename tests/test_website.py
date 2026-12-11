"""The pack's site client (website.py) and the pack itself: read only.

    python3 -m unittest discover -s tests -v

The skill and the pack are published and only read (csells/sb8 plan 0024, Chris, 2026-12-05): writing the site is
Chris's alone, with his own tool, which is not part of this pack. ReadOnlyTests hold every file of the pack to the
same forbidden patterns as sb8's chris-bot/tests/skill-read-only.test.mjs. ReadTests run the client against an
endpoint that records what it was sent: reads are anonymous, each a GET or the call of an operation that reads (the
standard library's, or the corpus's own `posts`, called only when its declaration says it is safe), and the BDP
client refuses a body for anything else. The tests that run the client against the real endpoint stay in sb8.
"""
import http.server,json,os,re,subprocess,sys,tempfile,threading,unittest
from pathlib import Path
pack=Path(__file__).resolve().parents[1]/'packs/chrisbot'
skill=pack/'agents/chris/skills/chris-bot'
script=(skill/'scripts/website.py').resolve()

# What no file of the pack may say, with why (sb8 chris-bot/tests/skill-read-only.test.mjs, the same patterns).
FORBIDDEN=[
 (r'\b(?:PUT|PATCH|DELETE)\b','a write method'),
 (r'-/(?:create|import|push)\b','a write route'),
 (r'\b(?:If-Match|If-None-Match|Idempotency-Key|BDP-Provenance)\b','a write header'),
 (r'(?i)Authorization|Bearer\b|CF-Access|Cf-Access|client_secret|client_id|service token|CHRIS_BOT_BDP_AUTH|CHRIS_BOT_BDP_WRITER|credential provider|write credential','credential handling'),
 (r'(?i)OpenBao|obo_kv|\bbao\b|secrets/home-lab','OpenBao handling'),
 (r'(?i)--signed-in|\bsigned[ -]in\b|\bsign[ -]in\b|\blog(?:ged)?[ -]in\b|\blogin\b','signing in'),
 (r'website\.py\s+(?:draft|publish|unpublish|edit|restore|delete|upload|drafts)\b','a write command'),
 (r'(?i)\b(?:draft|publish|unpublish|revise|upload|restore|delete|take back)\s+(?:a|the|your|his|this)\s+(?:post|page|picture|draft)s?\b','an instruction to write'),
 (r'(?i)\b(?:read|reads|reading)\s+(?:and|or)\s+(?:write|writes|writing)\b','an instruction to write'),
]

class ReadOnlyTests(unittest.TestCase):
 def test_the_pack_carries_no_write_call_credential_or_instruction_to_write(self):
  found=[]
  for f in sorted(pack.rglob('*')):
   if not f.is_file() or '__pycache__' in f.parts:continue
   for i,line in enumerate(f.read_text().splitlines(),1):
    for pattern,why in FORBIDDEN:
     if re.search(pattern,line):found.append(f'{f.relative_to(pack)}:{i}: {why}: {line.strip()[:160]}')
    if re.search(r'\bPOST\b',line) and f.name!='bdp.py' and not re.search(r'/stdlib/[a-z]+/-/call',line):found.append(f'{f.relative_to(pack)}:{i}: a POST that is not a stdlib call')
  self.assertEqual(found,[])
 def test_the_skill_and_the_pack_say_they_only_read(self):
  for f in [skill/'SKILL.md',skill/'references/site.md']:self.assertRegex(f.read_text(),r'This skill\s+only reads',f)
  self.assertRegex(' '.join((pack/'README.md').read_text().split()),r'The skill and this pack only read')
  self.assertRegex(' '.join((pack/'agents/chris/prompt.template.md').read_text().split()),r'this skill and pack only read it')
 def test_the_patterns_find_what_the_pack_once_carried(self):
  once=["send('PUT','/media/'+sha,raw=data,signed=True)","headers={'If-Match':f'\"{rev}\"'}","'CF-Access-Client-Id':cid",'from_openbao()',
        'python3 website.py draft --title T','history ID --signed-in','Writes need Chris\'s Cloudflare Access service token','publish the post']
  for line in once:self.assertTrue(any(re.search(p,line) for p,_ in FORBIDDEN),line)

class HostTests(unittest.TestCase):
 def test_the_pack_names_bdp_sellsbrothers_com_and_never_the_old_host(self):
  self.assertIn("'https://bdp.sellsbrothers.com'",(skill/'scripts/bdp.py').read_text())
  for f in [pack/'README.md',pack/'agents/chris/prompt.template.md']:self.assertIn('https://bdp.sellsbrothers.com/',f.read_text(),f)
  for f in pack.rglob('*'):
   if f.is_file() and '__pycache__' not in f.parts:self.assertNotIn('chris-bot.sellsbrothers.com',f.read_text(),f)

class Recorder:
 """An endpoint with no posts that records each request's method, path and headers. It declares the corpus's `posts`
 operation, safe or not as asked, and answers its call with an empty page of the site's order."""
 def __init__(self,safe=True):
  self.asked=[];outer=self
  class Handler(http.server.BaseHTTPRequestHandler):
   def answer(self):
    n=int(self.headers.get('Content-Length') or 0);self.rfile.read(n)
    outer.asked.append({'method':self.command,'path':self.path,'headers':{k.lower():v for k,v in self.headers.items()}})
    if self.path=='/sys/packages/corpus/posts':value={'id':{'id':'sys/packages/corpus/posts'},'type':'operation','body':{'safe':safe}}
    elif self.path=='/sys/packages/corpus/posts/-/call':value={'outcome':{'kind':'success','value':{'items':[],'total':0}}}
    else:value={'outcome':{'kind':'success','value':{'items':[],'head':True}}}
    raw=json.dumps(value).encode()
    self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
   do_POST=do_GET=answer
   def log_message(self,*a):pass
  self.server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler);self.origin='http://127.0.0.1:%d'%self.server.server_address[1]
  threading.Thread(target=self.server.serve_forever,daemon=True).start()
 def __enter__(self):return self
 def __exit__(self,*a):self.server.shutdown();self.server.server_close()

def run(origin,*args):
 e={k:v for k,v in os.environ.items() if not k.startswith('CHRIS_BOT_')};e['CHRIS_BOT_BDP_ORIGIN']=origin
 return subprocess.run([sys.executable,str(script),*args],capture_output=True,text=True,timeout=120,env=e)

class ReadTests(unittest.TestCase):
 def test_reads_are_anonymous_and_a_body_goes_only_to_an_operation_that_reads(self):
  with Recorder() as e:
   r=run(e.origin,'home')
   self.assertEqual(r.returncode,0,r.stderr)
   self.assertEqual(json.loads(r.stdout)['items'],[])
   self.assertEqual([(a['method'],a['path']) for a in e.asked],[('GET','/sys/packages/corpus/posts'),('POST','/sys/packages/corpus/posts/-/call')])
   for asked in e.asked:
    self.assertFalse([h for h in asked['headers'] if h in ('authorization','cf-access-jwt-assertion') or h.startswith('cf-access-client')],asked)
 def test_an_operation_not_declared_safe_is_not_called(self):
  with Recorder(safe=False) as e:
   r=run(e.origin,'home')
   self.assertEqual(r.returncode,1);self.assertIn('This client only reads',r.stderr)
   self.assertEqual([(a['method'],a['path']) for a in e.asked],[('GET','/sys/packages/corpus/posts')])
 def test_the_client_has_no_write_command(self):
  for command in ['draft','publish','unpublish','edit','restore','delete','upload','drafts']:
   r=run('http://127.0.0.1:9',command,'x')
   self.assertEqual(r.returncode,2,command);self.assertIn('invalid choice',r.stderr)
 def test_the_bdp_client_sends_a_body_only_to_the_call_of_an_operation(self):
  sys.path.insert(0,str(skill/'scripts'))
  try:
   import bdp
   with self.assertRaisesRegex(ValueError,'This client only reads'):bdp.exchange('/-/create',{'type':'x'})
  finally:sys.path.remove(str(skill/'scripts'))

if __name__=='__main__':unittest.main()
