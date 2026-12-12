"""The pack's skill client, run as the agent runs it.

    python3 -m unittest discover -s tests -v

These are the hermetic tests of the skill's client in csells/sb8
(chris-bot/tests/skill-client.test.py: ClientTests, SearchModeTests,
StdlibTests and FailureTests), held to the copy of bdp.py in this pack. Each gives the client a
local endpoint whose answers the test chooses; none needs the network or the
corpus. The tests that run the client against the real service over the real
corpus stay in sb8.
"""
import http.server,importlib.util,io,json,os,shutil,socket,subprocess,sys,tempfile,threading,time,unittest,urllib.error,urllib.parse
from unittest.mock import patch
from pathlib import Path
skill=Path(__file__).resolve().parents[1]/'packs/chrisbot/agents/chris/skills/chris-bot'
p=(skill/'scripts/bdp.py').resolve()
spec=importlib.util.spec_from_file_location('bdp_client',p);client=importlib.util.module_from_spec(spec);spec.loader.exec_module(client)

class Run:
 """One command: its exit code, parsed output, stderr and the requests it made."""
 def __init__(self,origin,*args,stdin=None,script=p):
  with tempfile.TemporaryDirectory() as d:
   log=Path(d)/'http.jsonl'
   r=subprocess.run([sys.executable,str(script),*args],capture_output=True,text=True,input=stdin,timeout=300,
                    env={**os.environ,'CHRIS_BOT_BDP_ORIGIN':origin,'CHRIS_BOT_HTTP_LOG':str(log)})
   self.requests=[json.loads(l) for l in log.read_text().splitlines()] if log.exists() else []
  self.code,self.err,self.text=r.returncode,r.stderr,r.stdout
  self.out=json.loads(r.stdout) if r.stdout.strip() else None
 def keys(self):return [i['body']['key'] for i in self.out['items']]

class Endpoint:
 """A local endpoint whose answers the test chooses, and which keeps what it was asked."""
 def __init__(self,routes):
  self.asked=[];outer=self
  class Handler(http.server.BaseHTTPRequestHandler):
   def answer(self,method):
    body=self.rfile.read(int(self.headers.get('Content-Length') or 0))
    outer.asked.append({'method':method,'path':self.path,'body':json.loads(body) if body else None})
    # A route is asked for whole, or by its path whatever its query (a read that says what to leave out).
    route=routes.get(self.path) or routes.get(self.path.split('?')[0])
    status,headers,payload=route(outer.asked[-1]) if callable(route) else route if route else (404,{},{'code':'resource-not-found','retry':'never'})
    raw=payload if isinstance(payload,bytes) else json.dumps(payload).encode()
    # 'Cut-Short': the connection ends before the whole body the length promised has been sent.
    self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)+(64 if 'Cut-Short' in headers else 0)))
    for k,v in headers.items():
     if k!='Cut-Short':self.send_header(k,v)
    self.end_headers();self.wfile.write(raw)
   def do_GET(self):self.answer('GET')
   def do_POST(self):self.answer('POST')
   def log_message(self,*a):pass
  self.server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler)
  self.origin='http://127.0.0.1:%d'%self.server.server_address[1]
  threading.Thread(target=self.server.serve_forever,daemon=True).start()
 def __enter__(self):return self
 def __exit__(self,*a):self.server.shutdown();self.server.server_close()
 def calls(self,path):return [a for a in self.asked if a['path']==path]

NEWEST=[{'field':['body','published'],'direction':'desc'}]
def offer(*modes,maxLimit=500,modeLimits=None,more=('metadata','more')):
 """What an endpoint's capabilities say of search, as the real one says it."""
 return {'modes':list(modes),'maxLimit':maxLimit,'modeLimits':{'semantic':50} if modeLimits is None else modeLimits,'sort':{'orders':[NEWEST],'modes':['lexical']},**({'more':list(more)} if more else {})}
def capabilities(*modes,**kw):return (200,{},{'id':{'id':OFFER[1:]},'type':'operation','metadata':{'capabilities':offer(*modes,**kw)}})
def success(value,more=None):
 """A search reply. `more` is said in the reply's metadata, and in the header, as the real endpoint says it."""
 return (200,{} if more is None else {'Chris-Bot-More-Results':more},{'outcome':{'kind':'success','value':value},**({} if more is None else {'metadata':{'more':more=='true'}})})
def searching(caps,answer):
 """A search route that holds a request to the limits `caps` states, as the real endpoint does, then gives `answer`."""
 def route(asked):
  mode,limit=argument(asked,'mode'),argument(asked,'limit')
  most=caps['modeLimits'].get(mode,caps['maxLimit'])
  if limit>most:return problem(400,'limit-exceeded',detail=f'A {mode} search returns at most {most} passages')
  return answer(asked) if callable(answer) else answer
 return route
def problem(status,code,retry='never',detail='',headers=None):return (status,headers or {},{'status':status,'code':code,'retry':retry,'detail':detail})
def passage(ident,key,published='2020-01-01',kind='blog',ordinal=0):
 """A passage as the endpoint gives one: a place in a piece, which it names by reference and by key."""
 return {'id':{'id':'opaque-passage/'+ident},'type':'corpus/passage','body':{'piece':{'id':'opaque/'+key},'key':key,'kind':kind,'published':published,'ordinal':ordinal,'text':ident}}
def hit(ident,key,score,**kw):return {'resource':passage(ident,key,**kw),'score':score,'snippet':'…'+ident+'…'}
def argument(asked,name):return next((a['value'] for a in asked['body']['arguments'] if a['name']==name),None)
SEARCH,QUERY,CAPS='/sys/packages/stdlib/search/-/call','/sys/packages/stdlib/query/-/call','/sys/capabilities'
# Where stdlib/search's capability metadata is discovered: the operation's declaration, at the address
# Core gives a package member (/sys/packages/<binding>/<memberName>).
OFFER='/sys/packages/stdlib/search'

class ClientTests(unittest.TestCase):
 def test_safe_call_uses_the_core_023_action_fence(self):
  with patch.object(client,'exchange',return_value=({'outcome':{'kind':'success','value':7}},{})) as exchange:
   self.assertEqual(client.call('count',{}),7)
   self.assertEqual(exchange.call_args.args[0],'/sys/packages/stdlib/count/-/call')
 def test_selection_keeps_the_endpoints_order_and_two_passages_a_piece(self):
  hits=[hit('a%d'%i,'release-post',30-i) for i in range(9)]+[hit('t1','tweet-1',20,kind='tweet'),hit('launch','launch-post',19)]
  chosen=client.choose(hits,12,2)
  self.assertEqual([h['resource']['id']['id'] for h in chosen],['opaque-passage/a0','opaque-passage/a1','opaque-passage/t1','opaque-passage/launch'])
  self.assertEqual([h['resource']['id']['id'] for h in client.choose(hits,2,1)],['opaque-passage/a0','opaque-passage/t1'])
 def test_what_a_search_may_ask_is_read_from_the_endpoints_capabilities(self):
  caps=offer('lexical','semantic','hybrid')
  self.assertEqual([client.most_hits(caps,m) for m in ['lexical','semantic','hybrid']],[500,50,500])
  with self.assertRaisesRegex(ValueError,'does not say how many results'):client.most_hits({'modes':['lexical']},'lexical')
  self.assertEqual(client.newest_first(caps),(NEWEST,['lexical']))
  with self.assertRaisesRegex(ValueError,'newest first'):client.newest_first({'modes':['lexical']})
  self.assertIs(client.more_in(caps,{'metadata':{'more':True}}),True)
  for reply in [{},{'metadata':{}},{'metadata':{'more':'true'}}]:
   with self.assertRaisesRegex(ValueError,'whether there are more'):client.more_in(caps,reply)
  with self.assertRaisesRegex(ValueError,'whether there are more'):client.more_in({**caps,'more':None},{'metadata':{'more':True}})
 def test_the_client_follows_references_and_never_builds_or_reads_into_an_id(self):
  code=p.read_text()
  self.assertNotRegex(code,r'\bbase64\b',p)
  self.assertNotRegex(code,r'''['"](sources|texts|passages|collections|relations|tags|years)/['"]''',p)
  self.assertNotRegex(code,r'''\b(sorted|\.sort)\(.*published''',p)
 def test_the_client_asks_for_nothing_the_corpus_no_longer_has(self):
  # Plan 0025: one copy of a piece. There is no source or text beside it, a list has no entries, a passage names its
  # piece (not a source id or a count of chunks), nothing relates one passage to the next, and no query follows a
  # relationship. Held of both scripts.
  for script in [p,p.with_name('website.py')]:
   code=script.read_text()
   for gone in [r'corpus/source',r'corpus/text',r'source_id',r'chunk_count',r'next-passage',r'contains-passage',r'''['"]entries['"]''',r'''['"]via['"]''',r'''['"]markdown['"]\]''',r'/-/export']:
    self.assertNotRegex(code,gone,script)
 def test_a_body_is_sent_only_to_an_operation_that_reads(self):
  # The standard library's operations read. One of the corpus's own is called only after its declaration says it is
  # safe, and nothing else is ever sent a body.
  for path in ['/sys/packages/stdlib/search/-/call','/sys/packages/corpus/posts/-/call']:self.assertTrue(client.CALL.search(path),path)
  for path in ['/-/create','/-/import','/about.md','/sys/packages/corpus/posts','/sys/packages/other/x/-/call','/media/abc']:self.assertFalse(client.CALL.search(path),path)
  declared={'type':'operation','body':{'safe':False}}
  with patch.object(client,'request',return_value=declared),patch.object(client,'exchange') as exchange:
   with self.assertRaisesRegex(ValueError,'only reads'):client.operation('/sys/packages/corpus/posts',{})
   exchange.assert_not_called()
  with patch.object(client,'request',return_value={'type':'operation','body':{'safe':True}}),patch.object(client,'exchange',return_value=({'outcome':{'kind':'success','value':{'items':[],'total':0}}},{})) as exchange:
   self.assertEqual(client.operation('/sys/packages/corpus/posts',{'count':8}),{'items':[],'total':0})
   self.assertEqual(exchange.call_args.args[0],'/sys/packages/corpus/posts/-/call')
 def test_the_skill_cites_an_undated_page_without_a_date(self):
  text=' '.join((skill/'SKILL.md').read_text().split())
  self.assertIn('About and Consulting pages have no date',text);self.assertIn('Cite them by title and link with no date',text)
 def test_transient_read_failure_is_retried_without_changing_the_query(self):
  failure=urllib.error.HTTPError('https://example.org/',502,'Bad Gateway',{},io.BytesIO(b'Bad Gateway'))
  response=io.BytesIO(b'{"ok":true}');response.status=200;response.headers={};self.addCleanup(failure.close)
  with patch.object(client.urllib.request,'urlopen',side_effect=[failure,response]) as opener,patch.object(client.time,'sleep') as sleep:
   self.assertEqual(client.request('/'),{'ok':True})
   self.assertEqual(opener.call_count,2)
   self.assertEqual(opener.call_args_list[0].args[0].full_url,opener.call_args_list[1].args[0].full_url)
   sleep.assert_called_once()
 def test_guard_catches_current_views_inferred_from_old_positions(self):
  self.assertIn('undated-current-position',client.review_draft('My view has changed: I now recommend HTML first.'))
  self.assertEqual(client.review_draft('In 2015, I recommended HTML. I cannot establish my current view from published work.'),[])
 def test_guard_distinguishes_missing_evidence_from_absolute_absence(self):
  self.assertIn('unsupported-absence-claim',client.review_draft("I never gave a reason for leaving."))
  self.assertIn('unsupported-absence-claim',client.review_draft('I never wrote a post about that.'))
  self.assertEqual(client.review_draft("I cannot establish the reason from the sources I found."),[])

 def test_nothing_in_the_skill_or_the_scripts_names_the_removed_search_field(self):
  files=[f for f in skill.rglob('*') if f.is_file() and '__pycache__' not in f.parts]
  self.assertGreaterEqual(len(files),5)
  for f in files:self.assertNotRegex(f.read_text(),r'''search['",.\s\]\[]+compact''',f)

 def test_the_skill_says_to_rephrase_a_search_refused_as_too_broad(self):
  for f in [skill/'SKILL.md',skill/'references/bdp.md']:
   text=' '.join(f.read_text().split())
   self.assertIn('Too broad, not a miss',text,f);self.assertRegex(text,r'Search again with a more specific term',f)

class SearchModeTests(unittest.TestCase):
 """Which search the client asks for, given what an endpoint says it offers."""
 def search(self,modes,*args):
  with Endpoint({OFFER:capabilities(*modes),SEARCH:searching(offer(*modes),success([hit('a','one',2.5)],'false'))}) as e:
   return Run(e.origin,'search','go_router',*args),e
 def test_hybrid_is_used_when_the_endpoint_offers_it(self):
  run,e=self.search(['lexical','semantic','hybrid'])
  self.assertEqual((run.code,run.out['mode']),(0,'hybrid'),run.err)
  self.assertEqual(argument(e.calls(SEARCH)[0],'mode'),'hybrid')
 def test_word_search_is_used_when_hybrid_is_not_offered(self):
  for modes in (['lexical'],['lexical','semantic']):
   run,e=self.search(modes)
   self.assertEqual((run.code,run.out['mode']),(0,'lexical'),run.err)
   self.assertEqual(argument(e.calls(SEARCH)[0],'mode'),'lexical')
 def test_a_named_mode_is_sent_as_named_within_the_limit_the_endpoint_states_for_it(self):
  run,e=self.search(['lexical','semantic','hybrid'],'--mode','semantic')
  self.assertEqual(run.code,0,run.err)
  self.assertEqual([argument(e.calls(SEARCH)[0],'mode'),argument(e.calls(SEARCH)[0],'limit')],['semantic',50],'a semantic search asks for no more than the 50 the endpoint returns')
  self.assertEqual(len(e.calls(OFFER)),1)
  run,e=self.search(['lexical','semantic','hybrid'],'--mode','hybrid')
  self.assertEqual(argument(e.calls(SEARCH)[0],'limit'),100)
  run,e=self.search(['lexical','semantic','hybrid'],'--mode','semantic','--limit','60')
  self.assertEqual((run.code,run.text),(1,''));self.assertIn('--limit must be between 1 and 50',run.err);self.assertEqual(e.calls(SEARCH),[])
 def test_an_endpoint_that_states_a_smaller_limit_is_asked_for_no_more(self):
  with Endpoint({OFFER:capabilities('lexical',maxLimit=30),SEARCH:searching(offer('lexical',maxLimit=30),success([hit('a','one',2.5)],'false'))}) as e:
   run=Run(e.origin,'search','go_router')
   self.assertEqual((run.code,argument(e.calls(SEARCH)[0],'limit')),(0,30),run.err)
 def test_recent_asks_the_endpoint_for_newest_first_in_a_mode_it_offers_that_in(self):
  run,e=self.search(['lexical','hybrid'],'--recent')
  self.assertEqual(run.code,0,run.err)
  self.assertEqual([argument(e.calls(SEARCH)[0],'mode'),argument(e.calls(SEARCH)[0],'sort')],['lexical',NEWEST])
  self.assertIn('newest first',run.out['selection'])
  run,e=self.search(['lexical','hybrid'],'--recent','--mode','hybrid')
  self.assertEqual((run.code,run.text),(1,''));self.assertIn('newest first only in mode lexical',run.err);self.assertEqual(e.calls(SEARCH),[])
 def test_an_endpoint_that_advertises_no_search_is_an_error(self):
  with Endpoint({OFFER:(200,{},{'metadata':{}}),SEARCH:success([])}) as e:
   run=Run(e.origin,'search','go_router')
   self.assertEqual((run.code,run.text),(1,''))
   self.assertIn('search',run.err)
   self.assertEqual(e.calls(SEARCH),[])

def whole(n,key='x'):
 """A piece, as a read of it by reference answers."""
 return (200,{},{'id':{'id':'opaque/eA'},'type':'corpus/document','body':{'key':key,'title':'A piece','attribution':{'confidence':'high'}}})
# A channel the endpoint names in an answer that does not hold everything, and where it is pulled.
CHANNEL={'id':'sys/channels/abc'};PULL='/sys/channels/abc/-/pull'
def page(asked,items,cursor=None):
 """A query's first answer: every item, or the first of them with the channel that holds the rest and where these stop."""
 return success({'items':items,**({'cursor':cursor,'channel':CHANNEL} if cursor else {})})
def window(items,cursor=None):return (200,{},{'items':items,**({'cursor':cursor} if cursor else {})})
def after(asked):return urllib.parse.parse_qs(urllib.parse.urlsplit(asked['path']).query)['after'][0]
def pulls(e):return [a['path'] for a in e.asked if a['path'].startswith(PULL)]
def part(n):return passage('p%d'%n,'x',ordinal=n)

def declared(name,**caps):
 """A stdlib operation's declaration, with the bounds its capabilities state."""
 return (200,{},{'id':{'id':'sys/packages/stdlib/'+name},'type':'operation','metadata':{'capabilities':caps}})
def piece(key,*topics,collection=None,published='2004-01-05',kind='corpus/post'):
 """A piece as the endpoint gives one: what was written, and what the corpus says of it (its key, its topics, where it is filed)."""
 return {'id':{'id':'opaque/'+key},'type':kind,'body':{'key':'blog:'+key,'title':'Title of '+key,'summary':'What '+key+' says','published':published,'url':'/'+key,'tags':[t.upper() for t in topics],
         'topics':[{'slug':t,'name':t.upper(),'tag':{'id':'opaque-tag/'+t}} for t in topics],**({'collection':{'id':collection}} if collection else {}),'body':'The words of '+key}}
def tag(slug,count):
 """A topic as the endpoint keeps one: what it is called, the forms it is written in and how many pieces it has. No pieces."""
 return {'id':{'id':'opaque-tag/'+slug},'type':'corpus/tag','body':{'slug':slug,'name':slug.upper(),'forms':[slug.upper(),slug],'count':count}}
def collection(ident,title,count,order='date'):return {'id':{'id':ident},'type':'corpus/collection','body':{'key':ident,'title':title,'count':count,'order':order}}
def topics_route(*slugs):
 """The one request that finds topics' lists by their slugs."""
 where=[{'kind':'is-type','type':{'type':'corpus/tag'},'match':'exact'},{'kind':'compare','field':['body','slug'],'op':'in','value':list(slugs)}]
 return '/-/enumerate?'+urllib.parse.urlencode({'where':json.dumps(where),'limit':str(len(slugs))})
def ids_asked(asked):return argument(asked,'where')['condition']['value']
def found(ident,key,score=1.0):return hit(ident,'blog:'+key,score)
def found_piece(h):
 """found() names its piece by key; these tests' pieces are at opaque/<key without its kind>."""
 h['resource']['body']['piece']={'id':'opaque/'+h['resource']['body']['key'].split(':')[1]};return h
def searched(*hits):
 """The two routes of a search: what the endpoint says of it, and what it finds."""
 return {OFFER:capabilities('lexical','hybrid'),SEARCH:searching(offer('lexical','hybrid'),success([found_piece(h) for h in hits],'false'))}
def call_path(name):return '/sys/packages/stdlib/'+name+'/-/call'
def decl_path(name):return '/sys/packages/stdlib/'+name

def member(value,field):
 for step in field:
  if not isinstance(value,dict) or step not in value:return None,False
  value=value[step]
 return value,True
def holds(where,r):
 """Whether a resource meets a predicate, for the predicates the client sends."""
 if where['kind']=='all':return all(holds(e,r) for e in where['of'])
 c=where['condition']
 if c['kind']=='is-type':return r['type']==c['type']['type']
 value,present=member(r,c['field'])
 if not present:return False
 if c['kind']=='contains-any':return any(v in value for v in c['values'])
 return {'eq':lambda:value==c['value'],'in':lambda:value in c['value'],'le':lambda:value<=c['value'],'ge':lambda:value>=c['value'],'lt':lambda:value<c['value']}[c['op']]()
class Corpus:
 """An endpoint's query over a few pieces: the predicate tested on each, the order and the limit as asked, with only
 the fields the selector includes. It keeps no list of a topic's or a collection's pieces: a list's pieces are a query."""
 def __init__(self,*resources):self.resources=list(resources)
 def __call__(self,asked):
  chosen=[r for r in self.resources if holds(argument(asked,'where'),r)]
  for key in reversed(argument(asked,'sort') or [{'field':['id','id']}]):chosen.sort(key=lambda r:member(r,key['field'])[0],reverse=key.get('direction')=='desc')
  limit=argument(asked,'limit');select=argument(asked,'select')
  if select and 'include' in select:chosen=[{**r,'body':{k:v for k,v in r['body'].items() if '/body/'+k in select['include']}} for r in chosen]
  return success({'items':chosen[:limit],**({'cursor':'more','channel':CHANNEL} if len(chosen)>limit else {})})
def dated(*keys,topics=('a',),start=1):
 """Pieces under some topics, a day apart, oldest first."""
 return [piece(k,*topics,published='2004-01-%02d'%(start+i)) for i,k in enumerate(keys)]

class StdlibTests(unittest.TestCase):
 """The standard library's other operations, as the skill uses them: similar for the pieces like one piece, query for
 the pieces on a list and the passages around a hit, lint and duplicates to check a list of pieces. Each call is sized
 to what the operation's declaration says one call reads and returns."""
 def failed(self,run,*said):
  self.assertEqual((run.code,run.text),(1,''),run.err);self.assertNotIn('Traceback',run.err)
  for words in said:self.assertIn(words,run.err)
 def similar(self,scores):
  """An endpoint's similar: the best pairs of the whole selection, at most `limit` of them."""
  def route(asked):
   ids=ids_asked(asked);pairs=[{'a':{'id':a},'b':{'id':b},'score':scores.get(b[7:],0.0) if a=='opaque/me' else scores.get(a[7:],0.0) if b=='opaque/me' else 0.9} for i,a in enumerate(ids) for b in ids[i+1:]]
   return success(sorted(pairs,key=lambda q:-q['score'])[:argument(asked,'limit')])
  return route
 def routes(self,pieces,*lists,scores=None,most=3,**more):
  """An endpoint with these pieces: each read by reference, all of them by query, its lists by reference."""
  return {**{'/'+r['id']['id']:(200,{},r) for r in [*pieces,*lists]},QUERY:Corpus(*pieces),decl_path('similar'):declared('similar',similarityModes=['lexical'],maxResources=250,maxLimit=most),
          call_path('similar'):self.similar(scores or {}),**more}
 def test_related_compares_first_the_pieces_a_search_for_the_piece_s_title_and_summary_finds(self):
  # The piece is under a topic with eight others, a day apart. A search for its title and summary finds p7 (twice), a
  # piece under no topic of its own, the piece itself and p8.
  pieces=[*dated('p1','p2','p3','me','p4','p5','p6','p7','p8'),piece('x1')]
  with Endpoint({**self.routes(pieces,scores={'x1':0.9,'p7':0.5,'p3':0.2}),topics_route('a'):(200,{},{'items':[tag('a',9)]}),
                 **searched(found('h1','p7'),found('h2','x1'),found('h3','p7'),found('h4','me'),found('h5','p8'))}) as e:
   run=Run(e.origin,'related','opaque/me')
   self.assertEqual(run.code,0,run.err)
   asked=e.calls(SEARCH)
   self.assertEqual(len(asked),1)
   self.assertEqual({k:argument(asked[0],k) for k in ('text','mode','limit')},{'text':'Title of me What me says','mode':'hybrid','limit':100})
   self.assertEqual(argument(asked[0],'where'),{'kind':'all','of':[client.compare('attribution.confidence','ne','unverified')]})
   # What the search found goes first, in its order; then the nearest on the topic, by date, up to what three calls hold.
   self.assertEqual([ids_asked(c) for c in e.calls(call_path('similar'))],[['opaque/me','opaque/p7','opaque/x1'],['opaque/me','opaque/p8','opaque/p3'],['opaque/me','opaque/p4','opaque/p2']])
   # The topic's pieces are asked for by the forms the topic is written in, either side of the piece's day; then the
   # one piece no list gave is read.
   queries=e.calls(QUERY)
   self.assertEqual([[c['condition'] for c in argument(q,'where')['of']][1:] for q in queries[:2]],
                    [[{'kind':'contains-any','field':['body','tags'],'values':['A','a']},{'kind':'compare','field':['body','published'],'op':op,'value':'2004-01-04'}] for op in ('le','ge')])
   self.assertEqual([argument(q,'sort') for q in queries[:2]],[[{'field':['body','published'],'direction':'desc'}],[{'field':['body','published'],'direction':'asc'}]])
   self.assertEqual([ids_asked(q) for q in queries[2:]],[['opaque/x1']],'the one piece no list gave is read')
   self.assertTrue(all('/body/body' not in argument(q,'select')['include'] for q in queries),'no piece is read with its words')
   self.assertEqual([(i['key'],i['title'],i['piece'],i['url'],i['match']) for i in run.out['items']],
                    [('blog:x1','Title of x1',{'id':'opaque/x1'},'https://sellsbrothers.com/x1',{'score':0.9,'shared':[]}),('blog:p7','Title of p7',{'id':'opaque/p7'},'https://sellsbrothers.com/p7',{'score':0.5,'shared':['A']}),
                     ('blog:p3','Title of p3',{'id':'opaque/p3'},'https://sellsbrothers.com/p3',{'score':0.2,'shared':['A']})])
   self.assertEqual((run.out['piece']['key'],run.out['lists'],run.out['found'],run.out['candidates'],run.out['compared']),('blog:me',['A'],3,9,6))
   self.assertIn('search',run.out['selection'])
   self.assertEqual([a['path'].split('?')[0] for a in e.asked if a['method']=='GET'],['/opaque/me','/-/enumerate',decl_path('similar'),OFFER])
   self.assertIn('omit',urllib.parse.unquote(e.asked[0]['path']),'the piece is read without its words')
   # An unverified transcript is searched for only when asked.
   Run(e.origin,'related','opaque/me','--unverified')
   self.assertIsNone(argument(e.calls(SEARCH)[1],'where'))
 def test_related_keeps_a_call_for_the_pieces_listed_with_it_however_many_the_search_finds(self):
  # Six found, under a topic of four others: the search's best fill two of the three calls, the topic's nearest the
  # third, and what is left of the search only the room the topic leaves.
  pieces=[*dated('p1','p2','me','p3','p4'),*[piece('x%d'%i) for i in range(1,7)]]
  with Endpoint({**self.routes(pieces,scores={'p2':0.7,'x1':0.3}),topics_route('a'):(200,{},{'items':[tag('a',5)]}),**searched(*[found('h%d'%i,'x%d'%i) for i in range(1,7)])}) as e:
   run=Run(e.origin,'related','opaque/me')
   self.assertEqual(run.code,0,run.err)
   self.assertEqual([ids_asked(c) for c in e.calls(call_path('similar'))],[['opaque/me','opaque/x1','opaque/x2'],['opaque/me','opaque/x3','opaque/x4'],['opaque/me','opaque/p2','opaque/p3']])
   self.assertEqual(([i['key'] for i in run.out['items']],run.out['found'],run.out['candidates'],run.out['compared']),(['blog:p2','blog:x1'],6,10,6))
 def test_related_of_a_piece_in_no_list_goes_by_the_search_alone(self):
  pieces=[piece('me'),piece('x1')]
  with Endpoint({**self.routes(pieces,scores={'x1':0.4},most=100),**searched(found('h1','x1'))}) as e:
   run=Run(e.origin,'related','opaque/me')
   self.assertEqual(run.code,0,run.err)
   self.assertEqual(([i['key'] for i in run.out['items']],run.out['lists']),(['blog:x1'],[]))
  with Endpoint({**self.routes(pieces,most=100),**searched()}) as e:
   self.failed(Run(e.origin,'related','opaque/me'),'no pieces to compare')
   self.assertEqual(e.calls(call_path('similar')),[])
 def test_related_goes_by_the_lists_and_says_so_where_the_endpoint_will_not_rank_the_piece_s_words(self):
  pieces=dated('p1','me','p2')
  refused=(400,{},{'status':400,'code':'limit-exceeded','limit':'search-work','retry':'never','detail':'These words are too common to rank'})
  with Endpoint({**self.routes(pieces,scores={'p1':0.3,'p2':0.5},most=100),topics_route('a'):(200,{},{'items':[tag('a',3)]}),OFFER:capabilities('lexical','hybrid'),SEARCH:refused}) as e:
   run=Run(e.origin,'related','opaque/me')
   self.assertEqual(run.code,0,run.err)
   self.assertEqual(([i['key'] for i in run.out['items']],run.out['found']),(['blog:p2','blog:p1'],0))
   self.assertIn('too common to rank',run.out['note'])
  # Any other failure of the search is the command's failure.
  with Endpoint({**self.routes(pieces,scores={'p1':0.3},most=100),topics_route('a'):(200,{},{'items':[tag('a',3)]}),OFFER:capabilities('lexical','hybrid'),SEARCH:problem(500,'internal')}) as e:
   self.failed(Run(e.origin,'related','opaque/me'),'500')
 def test_related_fills_what_the_search_did_not_find_with_the_nearest_pieces_of_a_piece_s_topics(self):
  # Under topic a the piece has eight neighbours, a day apart; p3 is also under topic b, with p9, which is nearest in date.
  by={k:piece(k,'a',published='2004-01-%02d'%(i+1)) for i,k in enumerate(['p1','p2','p3','me','p4','p5','p6','p7','p8'])}
  by['p3']=piece('p3','a','b',published='2004-01-03');by['me']=piece('me','a','b',published='2004-01-04');by['p9']=piece('p9','b',published='2004-01-04')
  scores={'p3':0.2,'p4':0.6,'p9':0.4,'p2':0.1,'p5':0.6,'p1':0.0}
  with Endpoint({**self.routes(list(by.values()),scores=scores),topics_route('a','b'):(200,{},{'items':[tag('a',9),tag('b',3)]}),**searched()}) as e:
   run=Run(e.origin,'related','opaque/me','--limit','4')
   self.assertEqual(run.code,0,run.err)
   calls=e.calls(call_path('similar'))
   # Three pairs fit in one answer, so the piece goes with two others at a time: every pair of a call is returned, and
   # none of the piece's is crowded out. The pieces sharing most topics go first, then the nearest in date.
   self.assertEqual([ids_asked(c) for c in calls],[['opaque/me','opaque/p3','opaque/p4'],['opaque/me','opaque/p9','opaque/p2'],['opaque/me','opaque/p5','opaque/p1']])
   for c in calls:
    self.assertEqual({k:argument(c,k) for k in ('type','fields','threshold','limit')},{'type':'corpus','fields':[['body','title'],['body','summary'],['body','tags']],'threshold':0,'limit':3})
   # Ranked by the endpoint's score; equal scores keep the nearer piece first; a piece that shares no word is left out.
   self.assertEqual([i['key'] for i in run.out['items']],['blog:p4','blog:p5','blog:p9','blog:p3'])
   self.assertEqual([i['match'] for i in run.out['items']][:3],[{'score':0.6,'shared':['A']},{'score':0.6,'shared':['A']},{'score':0.4,'shared':['B']}])
   self.assertEqual(run.out['items'][3]['match'],{'score':0.2,'shared':['A','B']})
   self.assertEqual((run.out['piece']['key'],run.out['lists'],run.out['candidates'],run.out['compared']),('blog:me',['A','B'],9,6))
   self.assertEqual((run.out['found'],[ids_asked(q) for q in e.calls(QUERY)[4:]]),(0,[]),'two queries a topic, and no piece to read besides')
 def test_related_of_a_piece_with_no_topic_goes_by_its_collection_in_the_order_it_is_read(self):
  # A year of posts is read by date: the pieces either side of the piece's day.
  year=collection('opaque-list/2004','2004',3)
  pieces=[piece(k,collection='opaque-list/2004',published='2004-01-0%d'%(i+1)) for i,k in enumerate(['p1','me','p2'])]
  with Endpoint({**self.routes(pieces,year,scores={'p1':0.3,'p2':0.5},most=100),**searched()}) as e:
   run=Run(e.origin,'related','opaque/me')
   self.assertEqual(run.code,0,run.err)
   self.assertEqual([ids_asked(c) for c in e.calls(call_path('similar'))],[['opaque/me','opaque/p1','opaque/p2']])
   self.assertEqual(([i['key'] for i in run.out['items']],run.out['lists'],[i['match']['shared'] for i in run.out['items']]),(['blog:p2','blog:p1'],['2004'],[['2004'],['2004']]))
   self.assertEqual([argument(q,'where')['of'][1]['condition'] for q in e.calls(QUERY)],[{'kind':'compare','field':['body','collection','id'],'op':'eq','value':'opaque-list/2004'}]*2)
  # A book is read in the order of its chapters' keys, whatever their dates: it is read whole, in that order.
  book=collection('opaque-list/book','A Book',4,order='reading')
  chapters=[piece(k,collection='opaque-list/book',published='2007',kind='corpus/document') for k in ['c3','c1','me','c4']]
  with Endpoint({**self.routes(chapters,book,scores={'c1':0.3,'c3':0.5,'c4':0.1},most=1),**searched()}) as e:
   run=Run(e.origin,'related','opaque/me')
   self.assertEqual(run.code,0,run.err)
   self.assertEqual([argument(q,'sort') for q in e.calls(QUERY)],[[{'field':['body','key']}]])
   # One pair an answer, so one other a call: the chapters nearest it in that order first (c1, c3, c4, me).
   self.assertEqual([ids_asked(c)[1] for c in e.calls(call_path('similar'))],['opaque/c4','opaque/c3','opaque/c1'])
 def test_related_is_refused_where_the_endpoint_does_not_say_how_many_pairs_a_call_returns(self):
  with Endpoint({**self.routes(dated('p1','me'),most=None),decl_path('similar'):declared('similar',maxResources=250),topics_route('a'):(200,{},{'items':[tag('a',2)]}),**searched()}) as e:
   self.failed(Run(e.origin,'related','opaque/me'),'maxLimit','stdlib/similar')
   self.assertEqual(e.calls(call_path('similar')),[])
 def test_related_reports_a_topic_list_the_endpoint_did_not_return(self):
  with Endpoint({'/opaque/me':(200,{},piece('me','a','b')),topics_route('a','b'):(200,{},{'items':[tag('a',2)]})}) as e:
   self.failed(Run(e.origin,'related','opaque/me'),'Incomplete topic lists')
 def test_around_is_the_passages_before_and_after_a_hit_in_one_query(self):
  def at(n,key='blog:one'):return passage('p%d'%n,key,ordinal=n)
  with Endpoint({'/opaque-passage/p5':(200,{},at(5)),QUERY:Corpus(*[at(n) for n in range(9)],passage('other','blog:two',ordinal=5))}) as e:
   run=Run(e.origin,'around','opaque-passage/p5')
   self.assertEqual(run.code,0,run.err)
   asked=e.calls(QUERY)[0]
   self.assertEqual([c['condition'] for c in argument(asked,'where')['of']],[{'kind':'is-type','type':{'type':'corpus/passage'},'match':'exact'},{'kind':'compare','field':['body','piece','id'],'op':'eq','value':'opaque/blog:one'},
                                                                                {'kind':'compare','field':['body','ordinal'],'op':'in','value':[4,5,6]}])
   self.assertEqual(argument(asked,'sort'),[{'field':['body','ordinal']}])
   self.assertEqual([r['body']['ordinal'] for r in run.out['passages']],[4,5,6]);self.assertEqual((run.out['passage'],run.out['key']),('opaque-passage/p5','blog:one'))
   self.assertEqual(len(e.asked),2)
   self.assertEqual([r['body']['ordinal'] for r in Run(e.origin,'around','opaque-passage/p5','--depth','2').out['passages']],[3,4,5,6,7])
   self.failed(Run(e.origin,'around','opaque-passage/p5','--depth','21'),'--depth must be between 1 and 20')
  # The first passage has nothing before it.
  with Endpoint({'/opaque-passage/p0':(200,{},at(0)),QUERY:Corpus(*[at(n) for n in range(3)])}) as e:
   self.assertEqual([r['body']['ordinal'] for r in Run(e.origin,'around','opaque-passage/p0').out['passages']],[0,1])
  with Endpoint({'/opaque-passage/p5':(200,{},at(5)),QUERY:Corpus(at(5),at(6))}) as e:
   self.failed(Run(e.origin,'around','opaque-passage/p5'),'Incomplete')
  with Endpoint({'/opaque/me':(200,{},piece('me'))}) as e:
   self.failed(Run(e.origin,'around','opaque/me'),'a passage')
 def checking(self,dups=(),findings=()):
  def lint(asked):return success([{'resource':{'id':i},'findings':['A piece has a title']} for i in ids_asked(asked) if i[7:] in findings])
  def duplicates(asked):
   members=[i for i in ids_asked(asked) if i[7:] in dups]
   return success([{'members':[{'id':i} for i in members]}] if len(members)>1 else [])
  return lint,duplicates
 def filed(self,ident,title,*keys):
  """A collection read by date, and the pieces that name it, a day apart."""
  return collection(ident,title,len(keys)),[piece(k,collection=ident,published='2004-01-%02d'%(i+1)) for i,k in enumerate(keys)]
 def test_check_lints_a_list_s_pieces_and_compares_every_two_of_them_within_what_a_call_reads(self):
  lint,duplicates=self.checking(dups=('s1','s4','s5'),findings=('s2',))
  c,pieces=self.filed('opaque-list/2004','2004','s1','s2','s3','s4','s5')
  with Endpoint({'/opaque-list/2004':(200,{},c),QUERY:Corpus(*pieces,piece('elsewhere')),decl_path('lint'):declared('lint',maxResources=2,maxLimit=3),decl_path('duplicates'):declared('duplicates',maxResources=4),
                 call_path('lint'):lint,call_path('duplicates'):duplicates}) as e:
   run=Run(e.origin,'check','opaque-list/2004')
   self.assertEqual(run.code,0,run.err)
   # The list's pieces are a query for the pieces that name it, with only what a finding is reported by.
   asked=e.calls(QUERY)[0]
   self.assertEqual([c['condition'] for c in argument(asked,'where')['of']],[{'kind':'compare','field':['type'],'op':'in','value':['corpus/post','corpus/page','corpus/document']},{'kind':'compare','field':['body','collection','id'],'op':'eq','value':'opaque-list/2004'}])
   self.assertEqual(argument(asked,'select'),{'include':['/body/key','/body/title','/body/published','/body/url']})
   # A lint call reads two here, and so can return every finding of what it read.
   self.assertEqual([ids_asked(a) for a in e.calls(call_path('lint'))],[['opaque/s1','opaque/s2'],['opaque/s3','opaque/s4'],['opaque/s5']])
   self.assertEqual([argument(a,'limit') for a in e.calls(call_path('lint'))],[2,2,2])
   # A duplicates call compares four: the list in halves of that, and every two halves together, so that any two
   # pieces are compared in some call.
   half=[['opaque/s1','opaque/s2'],['opaque/s3','opaque/s4'],['opaque/s5']]
   self.assertEqual([ids_asked(a) for a in e.calls(call_path('duplicates'))],[half[0]+half[1],half[0]+half[2],half[1]+half[2]])
   self.assertEqual({k:argument(e.calls(call_path('duplicates'))[0],k) for k in ('type','fields')},{'type':'corpus','fields':[['body','title'],['body','published']]})
   self.assertEqual((run.out['list'],run.out['pieces'],run.out['calls']),('opaque-list/2004',5,6))
   self.assertEqual(run.out['findings'],[{'key':'blog:s2','title':'Title of s2','published':'2004-01-02','url':'https://sellsbrothers.com/s2','findings':['A piece has a title']}])
   # One group, though three calls each saw two of its three.
   self.assertEqual([[m['key'] for m in g] for g in run.out['duplicates']],[['blog:s1','blog:s4','blog:s5']])
 def test_check_of_a_short_topic_is_one_call_of_each(self):
  lint,duplicates=self.checking()
  with Endpoint({'/opaque-tag/a':(200,{},tag('a',3)),QUERY:Corpus(*dated('s1','s2','s3')),decl_path('lint'):declared('lint',maxResources=250,maxLimit=100),decl_path('duplicates'):declared('duplicates',maxResources=250),
                 call_path('lint'):lint,call_path('duplicates'):duplicates}) as e:
   run=Run(e.origin,'check','opaque-tag/a')
   self.assertEqual(run.code,0,run.err)
   self.assertEqual(argument(e.calls(QUERY)[0],'where')['of'][1]['condition'],{'kind':'contains-any','field':['body','tags'],'values':['A','a']})
   self.assertEqual((len(e.calls(call_path('lint'))),len(e.calls(call_path('duplicates'))),run.out['findings'],run.out['duplicates'],run.out['calls'],run.out['title']),(1,1,[],[],2,'A'))
 def test_check_of_a_year_is_the_pieces_published_in_it(self):
  lint,duplicates=self.checking()
  year={'id':{'id':'opaque-year/2004'},'type':'corpus/year','body':{'year':'2004','total':2}}
  pieces=[piece('s1',published='2004'),piece('s2',published='2004-12-31'),piece('later',published='2005-01-01'),piece('earlier',published='2003-12-31')]
  with Endpoint({'/opaque-year/2004':(200,{},year),QUERY:Corpus(*pieces),decl_path('lint'):declared('lint',maxResources=250,maxLimit=100),decl_path('duplicates'):declared('duplicates',maxResources=250),
                 call_path('lint'):lint,call_path('duplicates'):duplicates}) as e:
   run=Run(e.origin,'check','opaque-year/2004')
   self.assertEqual((run.code,run.out and (run.out['pieces'],run.out['title'])),(0,(2,'2004')),run.err)
   self.assertEqual(ids_asked(e.calls(call_path('lint'))[0]),['opaque/s1','opaque/s2'])
 def test_check_reports_a_list_whose_pieces_did_not_all_come(self):
  lint,duplicates=self.checking()
  c,pieces=self.filed('opaque-list/2004','2004','s1','s2','s3')
  with Endpoint({'/opaque-list/2004':(200,{},c),QUERY:Corpus(*pieces[:2]),decl_path('lint'):declared('lint',maxResources=250,maxLimit=100),decl_path('duplicates'):declared('duplicates',maxResources=250),
                 call_path('lint'):lint,call_path('duplicates'):duplicates}) as e:
   self.failed(Run(e.origin,'check','opaque-list/2004'),'Incomplete list','says it has 3 pieces','returned 2')
   self.assertEqual(e.calls(call_path('lint'))+e.calls(call_path('duplicates')),[])
 def test_check_refuses_a_list_too_long_to_check_whole_and_checks_none_of_it(self):
  lint,duplicates=self.checking()
  c,pieces=self.filed('opaque-list/2010','2010',*['s%d'%i for i in range(60)])
  with Endpoint({'/opaque-list/2010':(200,{},c),QUERY:Corpus(*pieces),decl_path('lint'):declared('lint',maxResources=2,maxLimit=100),decl_path('duplicates'):declared('duplicates',maxResources=4),
                 call_path('lint'):lint,call_path('duplicates'):duplicates}) as e:
   self.failed(Run(e.origin,'check','opaque-list/2010'),'Too long to check whole','60 pieces')
   self.assertEqual(e.calls(call_path('lint'))+e.calls(call_path('duplicates')),[])
 def test_check_needs_a_list_of_pieces(self):
  with Endpoint({'/opaque/me':(200,{},piece('me'))}) as e:
   self.failed(Run(e.origin,'check','opaque/me'),'a list of pieces')

class FailureTests(unittest.TestCase):
 """A failure is reported as what it is: a non-zero exit, the reason on stderr and no result on stdout."""
 def failed(self,run,*said):
  self.assertEqual((run.code,run.text),(1,''),run.err);self.assertNotIn('Traceback',run.err)
  for words in said:self.assertIn(words,run.err)
 def test_a_refused_mode_is_reported_and_not_answered_as_another(self):
  with Endpoint({OFFER:capabilities('lexical'),SEARCH:problem(400,'search-mode-unsupported',detail='Search mode "semantic" is not offered; offered: lexical')}) as e:
   self.failed(Run(e.origin,'search','go_router','--mode','semantic'),'BDP HTTP 400','search-mode-unsupported','offered: lexical','not answered as another mode')
   self.assertEqual(len(e.calls(SEARCH)),1)
 def test_an_advertised_mode_that_cannot_be_served_fails_once_and_says_so(self):
  with Endpoint({OFFER:capabilities('lexical','hybrid'),SEARCH:problem(503,'temporarily-unavailable','after-state-change','Search mode hybrid is advertised but this deployment cannot serve it')}) as e:
   self.failed(Run(e.origin,'search','go_router'),'BDP HTTP 503','temporarily-unavailable','--mode lexical')
   self.assertEqual([argument(a,'mode') for a in e.calls(SEARCH)],['hybrid'])
 def test_a_failure_that_waiting_can_cure_is_tried_again(self):
  answers=[problem(503,'temporarily-unavailable','after-delay','The database is busy'),success([hit('a','one',2.5)],'false')]
  with Endpoint({OFFER:capabilities('lexical'),SEARCH:lambda asked:answers.pop(0)}) as e:
   run=Run(e.origin,'search','go_router','--mode','lexical')
   self.assertEqual((run.code,run.out['shown'],len(e.calls(SEARCH))),(0,1,2),run.err)
 def test_an_answer_cut_short_is_asked_for_again(self):
  whole=success([hit('a','one',2.5)],'false');cut=(200,{**whole[1],'Cut-Short':'1'},whole[2]);answers=[cut,whole]
  with Endpoint({OFFER:capabilities('lexical'),SEARCH:lambda asked:answers.pop(0)}) as e:
   run=Run(e.origin,'search','go_router','--mode','lexical')
   self.assertEqual((run.code,run.out['shown'],len(e.calls(SEARCH))),(0,1,2),run.err)
  with Endpoint({OFFER:capabilities('lexical'),SEARCH:cut}) as e:
   self.failed(Run(e.origin,'search','go_router','--mode','lexical'),'incomplete','three times')
   self.assertEqual(len(e.calls(SEARCH)),3)
 # A 429 is the zone's rate limit or the endpoint's: the request was not answered, and asking again after the wait
 # it names is what a reader would do (plan 0030, item 21). The client waits it out, twice at most, when the wait
 # asked is half a minute or less; a longer one is the caller's to decide, so it is reported at once.
 def test_too_many_requests_is_waited_out_and_asked_again(self):
  answers=[problem(429,'rate-limited','after-delay','Too many requests',{'Retry-After':'1'}),success([hit('a','one',2.5)],'false')]
  with Endpoint({OFFER:capabilities('lexical'),SEARCH:lambda asked:answers.pop(0)}) as e:
   started=time.monotonic();run=Run(e.origin,'search','go_router','--mode','lexical')
   self.assertEqual((run.code,run.out['shown'],len(e.calls(SEARCH))),(0,1,2),run.err)
   self.assertGreaterEqual(time.monotonic()-started,1)
 def test_a_rate_limit_that_names_no_wait_is_waited_five_seconds(self):
  answers=[(429,{'Content-Type':'text/plain'},'error code: 1015'),success([hit('a','one',2.5)],'false')]
  with Endpoint({OFFER:capabilities('lexical'),SEARCH:lambda asked:answers.pop(0)}) as e:
   run=Run(e.origin,'search','go_router','--mode','lexical')
   self.assertEqual((run.code,run.out['shown'],len(e.calls(SEARCH))),(0,1,2),run.err)
 def test_too_many_requests_three_times_says_how_long_to_wait(self):
  with Endpoint({OFFER:capabilities('lexical'),SEARCH:problem(429,'rate-limited','after-delay','Too many requests',{'Retry-After':'1'})}) as e:
   self.failed(Run(e.origin,'search','go_router','--mode','lexical'),'BDP HTTP 429','Retry-After: 1','rate-limited')
   self.assertEqual(len(e.calls(SEARCH)),3)
 def test_a_wait_of_more_than_half_a_minute_is_reported_at_once(self):
  with Endpoint({OFFER:capabilities('lexical'),SEARCH:problem(429,'rate-limited','after-delay','Too many requests',{'Retry-After':'120'})}) as e:
   self.failed(Run(e.origin,'search','go_router','--mode','lexical'),'BDP HTTP 429','Retry-After: 120','rate-limited')
   self.assertEqual(len(e.calls(SEARCH)),1)
 def test_the_website_views_wait_out_a_rate_limit_too(self):
  spec=importlib.util.spec_from_file_location('website_under_test',p.with_name('website.py'));site=importlib.util.module_from_spec(spec);sys.path.insert(0,str(p.parent))
  try:spec.loader.exec_module(site)
  finally:sys.path.pop(0)
  limited=urllib.error.HTTPError('https://example.org/',429,'Too Many Requests',{'Retry-After':'3'},io.BytesIO(b'error code: 1015'))
  class Answer:
   status=200;headers={'Content-Type':'application/json'}
   def read(self):return b'{"ok":true}'
   def __enter__(self):return self
   def __exit__(self,*a):return False
  with patch.object(site.urllib.request,'urlopen',side_effect=[limited,Answer()]) as opener,patch.object(site.bdp.time,'sleep') as sleep:
   self.assertEqual(site.send('/a-post')[2],{'ok':True})
   self.assertEqual(opener.call_count,2);sleep.assert_called_once_with(3)
 def test_a_server_error_is_reported(self):
  with Endpoint({OFFER:capabilities('lexical'),SEARCH:problem(500,'internal-error'),'/opaque/eA':problem(500,'internal-error')}) as e:
   self.failed(Run(e.origin,'search','go_router','--mode','lexical'),'BDP HTTP 500','internal-error')
   self.failed(Run(e.origin,'context','opaque/eA'),'BDP HTTP 500');self.failed(Run(e.origin,'text','opaque/eA'),'BDP HTTP 500')
 def test_an_operation_that_did_not_succeed_is_reported(self):
  for answer in [{'outcome':{'kind':'failure','problem':{'code':'limit-exceeded'}}},{'outcome':None},{}]:
   with Endpoint({OFFER:capabilities('lexical'),SEARCH:(200,{'Chris-Bot-More-Results':'false'},answer)}) as e:
    self.failed(Run(e.origin,'search','go_router','--mode','lexical'),'did not succeed')
 def test_an_answer_that_is_not_json_is_reported(self):
  with Endpoint({OFFER:capabilities('lexical'),SEARCH:(200,{},b'<html>edge error</html>')}) as e:
   self.failed(Run(e.origin,'search','go_router','--mode','lexical'),'not JSON','<html>edge error')
 def test_an_endpoint_that_cannot_be_reached_is_reported(self):
  with socket.socket() as s:s.bind(('127.0.0.1',0));closed='http://127.0.0.1:%d'%s.getsockname()[1]
  self.failed(Run(closed,'search','go_router','--mode','lexical'),'refused')
 def test_a_representation_without_what_the_client_reads_is_reported(self):
  with Endpoint({'/opaque/eA':(200,{},{'id':{'id':'opaque/eA'}})}) as e:
   self.failed(Run(e.origin,'context','opaque/eA'),'Unexpected BDP representation')
 def test_a_search_that_does_not_say_whether_there_is_more_is_reported(self):
  # A header alone is not the reply: the client reads where the capabilities say.
  with Endpoint({OFFER:capabilities('lexical'),SEARCH:(200,{'Chris-Bot-More-Results':'true'},{'outcome':{'kind':'success','value':[hit('a','one',2.5)]}})}) as e:
   self.failed(Run(e.origin,'search','go_router','--mode','lexical'),'whether there are more results')
  with Endpoint({OFFER:capabilities('lexical',more=None),SEARCH:success([hit('a','one',2.5)],'true')}) as e:
   self.failed(Run(e.origin,'search','go_router','--mode','lexical'),'whether there are more results')
 def test_a_search_too_broad_to_rank_is_reported_as_too_broad_with_the_endpoints_advice(self):
  broad=(400,{},{'status':400,'code':'limit-exceeded','retry':'never','limit':'search-work','detail':'This search is too broad: its words are so common in the archive that it cannot be ranked in time. Add a more specific word.'})
  with Endpoint({OFFER:capabilities('lexical','hybrid'),SEARCH:broad}) as e:
   run=Run(e.origin,'search','the')
   self.failed(run,'Too broad, not a miss','Add a more specific word.','Search again with a more specific term')
   self.assertNotIn('not answered as another mode',run.err)
   self.assertEqual(len(e.calls(SEARCH)),1)
 def test_a_filter_that_passes_nothing_while_more_matches_exist_is_not_a_miss(self):
  with Endpoint({OFFER:capabilities('lexical'),'/archive':(200,{},{'body':{'shelves':[{'kind':'book'},{'kind':'blog'}]}}),SEARCH:success([],'true')}) as e:
   self.failed(Run(e.origin,'search','flutter','--kind','book','--mode','lexical'),'Not a miss')
 def test_a_short_or_empty_window_with_a_cursor_is_followed_to_the_last(self):
  # In the order the endpoint was asked for: the client sorts nothing itself. The question is asked once, with no
  # place in it; what follows its answer is the channel the answer named, on from each cursor.
  windows={'c1':window([part(0)],'c2'),'c2':window([],'c3'),'c3':window([part(1),part(2)])}
  with Endpoint({'/opaque/eA':whole(3),QUERY:lambda a:page(a,[],'c1'),PULL:lambda a:windows[after(a)]}) as e:
   run=Run(e.origin,'context','opaque/eA')
   self.assertEqual((run.code,[r['body']['ordinal'] for r in run.out['passages']]),(0,[0,1,2]),run.err)
   self.assertEqual([(argument(a,'limit'),argument(a,'request'),argument(a,'after')) for a in e.calls(QUERY)],[(100,None,None)])
   self.assertEqual(pulls(e),[PULL+'?after=c1&limit=100',PULL+'?after=c2&limit=100',PULL+'?after=c3&limit=100'])
 def test_a_selection_unfinished_at_the_stated_bound_is_reported_not_returned_in_part(self):
  # Twenty-two windows of one passage each would complete this piece after its first answer; the client stops at twenty.
  def more(asked):n=int(after(asked)[1:]);return window([part(n)],None if n==22 else 'c%d'%(n+1))
  with Endpoint({'/opaque/eA':whole(23),QUERY:lambda a:page(a,[part(0)],'c1'),PULL:more}) as e:
   self.failed(Run(e.origin,'context','opaque/eA'),'Incomplete selection','20 windows')
   self.assertEqual(len(pulls(e)),20)
 def test_part_of_an_answer_with_no_channel_for_the_rest_is_reported(self):
  with Endpoint({'/opaque/eA':whole(3),QUERY:success({'items':[part(0)],'cursor':'c1'})}) as e:
   self.failed(Run(e.origin,'context','opaque/eA'),'named no channel that holds the rest')
 def test_a_channel_in_another_endpoint_is_not_followed(self):
  with Endpoint({'/opaque/eA':whole(3),QUERY:success({'items':[part(0)],'cursor':'c1','channel':{'scope':'https://elsewhere.example/','id':'sys/channels/abc'}})}) as e:
   self.failed(Run(e.origin,'context','opaque/eA'),'Cross-origin BDP request refused')
   self.assertEqual(pulls(e),[])
 def test_a_repeated_cursor_is_reported(self):
  with Endpoint({'/opaque/eA':whole(3),QUERY:lambda a:page(a,[part(0)],'same'),PULL:window([],'same')}) as e:
   self.failed(Run(e.origin,'context','opaque/eA'),'repeated a continuation cursor')
 def test_a_channel_the_endpoint_retired_is_asked_for_again_and_three_times_is_reported(self):
  # The endpoint stops keeping a channel when the corpus is written: 410. The question is asked again from its start.
  gone=problem(410,'resource-erased',detail='This channel was retired')
  answers=[gone,window([part(1),part(2)])]
  with Endpoint({'/opaque/eA':whole(3),QUERY:lambda a:page(a,[part(0)],'c1'),PULL:lambda a:answers.pop(0)}) as e:
   run=Run(e.origin,'context','opaque/eA')
   self.assertEqual((run.code,[r['body']['ordinal'] for r in run.out['passages']]),(0,[0,1,2]),run.err)
   self.assertEqual((len(e.calls(QUERY)),len(pulls(e))),(2,2))
  with Endpoint({'/opaque/eA':whole(3),QUERY:lambda a:page(a,[part(0)],'c1'),PULL:gone}) as e:
   self.failed(Run(e.origin,'context','opaque/eA'),'written three times','Not a miss')
   self.assertEqual((len(e.calls(QUERY)),len(pulls(e))),(3,3))
 def test_a_context_missing_a_passage_is_reported(self):
  with Endpoint({'/opaque/eA':whole(3),QUERY:success({'items':[part(0),part(2)]})}) as e:
   self.failed(Run(e.origin,'context','opaque/eA'),'Incomplete context')

if __name__=='__main__':unittest.main()
