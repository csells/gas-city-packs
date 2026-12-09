"""The pack's skill client, run as the agent runs it.

    python3 -m unittest discover -s tests -v

These are the hermetic tests of the skill's client in csells/sb8
(chris-bot/tests/skill-client.test.py: ClientTests, SearchModeTests,
StdlibTests and FailureTests), held to the copy of bdp.py in this pack. Each gives the client a
local endpoint whose answers the test chooses; none needs the network or the
corpus. The tests that run the client against the real service over the real
corpus stay in sb8.
"""
import http.server,importlib.util,io,json,os,shutil,socket,subprocess,sys,tempfile,threading,unittest,urllib.error,urllib.parse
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
 def sources(self):return [i['body']['source_id'] for i in self.out['items']]

class Endpoint:
 """A local endpoint whose answers the test chooses, and which keeps what it was asked."""
 def __init__(self,routes):
  self.asked=[];outer=self
  class Handler(http.server.BaseHTTPRequestHandler):
   def answer(self,method):
    body=self.rfile.read(int(self.headers.get('Content-Length') or 0))
    outer.asked.append({'method':method,'path':self.path,'body':json.loads(body) if body else None})
    route=routes.get(self.path)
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

NEWEST=[{'field':['body','published'],'order':'desc'}]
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
def passage(ident,source,published='2020-01-01',kind='blog'):
 return {'id':{'id':'passages/'+ident},'type':'chris-bot/passage','body':{'source_id':source,'kind':kind,'published':published,'ordinal':0,'text':ident}}
def hit(ident,source,score,**kw):return {'resource':passage(ident,source,**kw),'score':score,'snippet':'…'+ident+'…'}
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
 def test_selection_keeps_the_endpoints_order_and_two_passages_a_source(self):
  hits=[hit('a%d'%i,'release-post',30-i) for i in range(9)]+[hit('t1','tweet-1',20,kind='tweet'),hit('launch','launch-post',19)]
  chosen=client.choose(hits,12,2)
  self.assertEqual([h['resource']['id']['id'] for h in chosen],['passages/a0','passages/a1','passages/t1','passages/launch'])
  self.assertEqual([h['resource']['id']['id'] for h in client.choose(hits,2,1)],['passages/a0','passages/t1'])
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
  self.assertNotRegex(code,r'''['"](sources|texts|passages|collections|relations)/['"]''',p)
  self.assertNotRegex(code,r'''\b(sorted|\.sort)\(.*published''',p)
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

def source(n):return (200,{},{'id':{'id':'opaque/eA'},'type':'chris-bot/source','body':{'source_id':'x','chunk_count':n,'attribution':{'confidence':'high'}}})
def page(asked,items,cursor=None):return success({'items':items,'head':cursor is None,**({'cursor':cursor} if cursor else {})})
def part(n):return {**passage('p%d'%n,'x'),'body':{'source_id':'x','ordinal':n}}

def declared(name,**caps):
 """A stdlib operation's declaration, with the bounds its capabilities state."""
 return (200,{},{'id':{'id':'sys/packages/stdlib/'+name},'type':'operation','metadata':{'capabilities':caps}})
def listing(ident,slug,*keys,kind='chris-bot/tag'):
 """A list of pieces as the endpoint keeps one: a topic's or a collection's, each entry naming its source by reference."""
 return {'id':{'id':ident},'type':kind,'body':{'slug':slug,'name':slug.upper(),'title':slug.upper(),'entries':[{'source':{'id':'sources/'+k},'source_id':'blog:'+k,'title':'Title of '+k,'published':'2004-01-0%d'%(i%9+1),'url':'https://example.org/'+k} for i,k in enumerate(keys)]}}
def piece(key,*topics,collection=None):
 return (200,{},{'id':{'id':'sources/'+key},'type':'chris-bot/source','body':{'source_id':'blog:'+key,'title':'Title of '+key,'summary':'What '+key+' says','published':'2004-01-05','url':'https://example.org/'+key,'topics':[{'slug':t,'name':t.upper()} for t in topics],**({'collection':{'collection':{'id':collection}}} if collection else {})}})
def topics_route(*slugs):
 """The one list request that finds topics' lists by their slugs."""
 where=[{'kind':'is-type','type':{'type':'chris-bot/tag'},'match':'exact'},{'kind':'compare','field':['body','slug'],'op':'in','value':list(slugs)}]
 return '/-/list?'+urllib.parse.urlencode({'where':json.dumps(where),'limit':str(len(slugs))})
def ids_asked(asked):return argument(asked,'where')['condition']['value']
def found(ident,key,score=1.0):
 """A search hit as the real endpoint gives one: a passage that names its source by reference."""
 h=hit(ident,'blog:'+key,score);h['resource']['body']['source']={'id':'sources/'+key};return h
def searched(*hits):
 """The two routes of a search: what the endpoint says of it, and what it finds."""
 return {OFFER:capabilities('lexical','hybrid'),SEARCH:searching(offer('lexical','hybrid'),success(list(hits),'false'))}
def call_path(name):return '/sys/packages/stdlib/'+name+'/-/call'
def decl_path(name):return '/sys/packages/stdlib/'+name

class StdlibTests(unittest.TestCase):
 """The standard library's other operations, as the skill uses them: similar for the pieces like one piece, graph for
 the passages around a hit, lint and duplicates to check a list of pieces. Each call is sized to what the operation's
 declaration says one call reads and returns."""
 def failed(self,run,*said):
  self.assertEqual((run.code,run.text),(1,''),run.err);self.assertNotIn('Traceback',run.err)
  for words in said:self.assertIn(words,run.err)
 def similar(self,scores):
  """An endpoint's similar: the best pairs of the whole selection, at most `limit` of them."""
  def route(asked):
   ids=ids_asked(asked);pairs=[{'a':{'id':a},'b':{'id':b},'score':scores.get(b[8:],0.0) if a=='sources/me' else scores.get(a[8:],0.0) if b=='sources/me' else 0.9} for i,a in enumerate(ids) for b in ids[i+1:]]
   return success(sorted(pairs,key=lambda q:-q['score'])[:argument(asked,'limit')])
  return route
 def test_related_compares_first_the_pieces_a_search_for_the_piece_s_title_and_summary_finds(self):
  # The piece is in a topic with eight others. A search for its title and summary finds p7 (twice), a piece listed
  # nowhere with it, the piece itself and p8.
  a=listing('tags/a','a','p1','p2','p3','me','p4','p5','p6','p7','p8')
  def sources(asked):return page(asked,[piece(i[8:])[2] for i in ids_asked(asked)])
  with Endpoint({'/sources/me':piece('me','a'),topics_route('a'):(200,{},{'items':[a],'head':True}),**searched(found('h1','p7'),found('h2','x1'),found('h3','p7'),found('h4','me'),found('h5','p8')),QUERY:sources,
                 decl_path('similar'):declared('similar',similarityModes=['lexical'],maxResources=250,maxLimit=3),call_path('similar'):self.similar({'x1':0.9,'p7':0.5,'p3':0.2})}) as e:
   run=Run(e.origin,'related','sources/me')
   self.assertEqual(run.code,0,run.err)
   asked=e.calls(SEARCH)
   self.assertEqual(len(asked),1)
   self.assertEqual({k:argument(asked[0],k) for k in ('text','mode','limit')},{'text':'Title of me What me says','mode':'hybrid','limit':100})
   self.assertEqual(argument(asked[0],'where'),{'kind':'all','of':[client.compare('attribution.confidence','ne','unverified')]})
   # What the search found goes first, in its order; then the nearest in the list's own order, up to what three calls hold.
   self.assertEqual([ids_asked(c) for c in e.calls(call_path('similar'))],[['sources/me','sources/p7','sources/x1'],['sources/me','sources/p8','sources/p3'],['sources/me','sources/p4','sources/p2']])
   self.assertEqual([ids_asked(c) for c in e.calls(QUERY)],[['sources/x1']],'the one piece no list gave is read')
   self.assertEqual([(i['source_id'],i['title'],i['source'],i['match']) for i in run.out['items']],
                    [('blog:x1','Title of x1',{'id':'sources/x1'},{'score':0.9,'shared':[]}),('blog:p7','Title of p7',{'id':'sources/p7'},{'score':0.5,'shared':['A']}),('blog:p3','Title of p3',{'id':'sources/p3'},{'score':0.2,'shared':['A']})])
   self.assertEqual((run.out['lists'],run.out['found'],run.out['candidates'],run.out['compared']),(['A'],3,9,6))
   self.assertIn('search',run.out['selection'])
   self.assertEqual([a['path'] for a in e.asked if a['method']=='GET'],['/sources/me',topics_route('a'),OFFER,decl_path('similar')])
   # An unverified transcript is searched for only when asked.
   Run(e.origin,'related','sources/me','--unverified')
   self.assertIsNone(argument(e.calls(SEARCH)[1],'where'))
 def test_related_keeps_a_call_for_the_pieces_listed_with_it_however_many_the_search_finds(self):
  # Six found, in a topic of four others: the search's best fill two of the three calls, the list's nearest the third,
  # and what is left of the search only the room the list leaves.
  a=listing('tags/a','a','p1','p2','me','p3','p4')
  def sources(asked):return page(asked,[piece(i[8:])[2] for i in ids_asked(asked)])
  with Endpoint({'/sources/me':piece('me','a'),topics_route('a'):(200,{},{'items':[a],'head':True}),**searched(*[found('h%d'%i,'x%d'%i) for i in range(1,7)]),QUERY:sources,
                 decl_path('similar'):declared('similar',maxResources=250,maxLimit=3),call_path('similar'):self.similar({'p2':0.7,'x1':0.3})}) as e:
   run=Run(e.origin,'related','sources/me')
   self.assertEqual(run.code,0,run.err)
   self.assertEqual([ids_asked(c) for c in e.calls(call_path('similar'))],[['sources/me','sources/x1','sources/x2'],['sources/me','sources/x3','sources/x4'],['sources/me','sources/p2','sources/p3']])
   self.assertEqual(([i['source_id'] for i in run.out['items']],run.out['found'],run.out['candidates'],run.out['compared']),(['blog:p2','blog:x1'],6,10,6))
 def test_related_of_a_piece_in_no_list_goes_by_the_search_alone(self):
  def sources(asked):return page(asked,[piece(i[8:])[2] for i in ids_asked(asked)])
  routes={'/sources/me':piece('me'),QUERY:sources,decl_path('similar'):declared('similar',maxResources=250,maxLimit=100),call_path('similar'):self.similar({'x1':0.4})}
  with Endpoint({**routes,**searched(found('h1','x1'))}) as e:
   run=Run(e.origin,'related','sources/me')
   self.assertEqual(run.code,0,run.err)
   self.assertEqual(([i['source_id'] for i in run.out['items']],run.out['lists']),(['blog:x1'],[]))
  with Endpoint({**routes,**searched()}) as e:
   self.failed(Run(e.origin,'related','sources/me'),'no pieces to compare')
   self.assertEqual(e.calls(call_path('similar')),[])
 def test_related_goes_by_the_lists_and_says_so_where_the_endpoint_will_not_rank_the_piece_s_words(self):
  a=listing('tags/a','a','p1','me','p2')
  refused=(400,{},{'status':400,'code':'limit-exceeded','limit':'search-work','retry':'never','detail':'These words are too common to rank'})
  with Endpoint({'/sources/me':piece('me','a'),topics_route('a'):(200,{},{'items':[a],'head':True}),OFFER:capabilities('lexical','hybrid'),SEARCH:refused,
                 decl_path('similar'):declared('similar',maxResources=250,maxLimit=100),call_path('similar'):self.similar({'p1':0.3,'p2':0.5})}) as e:
   run=Run(e.origin,'related','sources/me')
   self.assertEqual(run.code,0,run.err)
   self.assertEqual(([i['source_id'] for i in run.out['items']],run.out['found']),(['blog:p2','blog:p1'],0))
   self.assertIn('too common to rank',run.out['note'])
  # Any other failure of the search is the command's failure.
  with Endpoint({'/sources/me':piece('me','a'),topics_route('a'):(200,{},{'items':[a],'head':True}),OFFER:capabilities('lexical','hybrid'),SEARCH:problem(500,'internal'),
                 decl_path('similar'):declared('similar',maxResources=250,maxLimit=100),call_path('similar'):self.similar({'p1':0.3})}) as e:
   self.failed(Run(e.origin,'related','sources/me'),'500')
 def test_related_fills_what_the_search_did_not_find_with_the_nearest_pieces_of_a_piece_s_topics(self):
  # In topic a the piece has eight neighbours; p3 is also in topic b, with p9.
  a=listing('tags/a','a','p1','p2','p3','me','p4','p5','p6','p7','p8');b=listing('tags/b','b','p3','me','p9')
  scores={'p3':0.2,'p4':0.6,'p9':0.4,'p2':0.1,'p5':0.6,'p1':0.0}
  with Endpoint({'/sources/me':piece('me','a','b'),topics_route('a','b'):(200,{},{'items':[a,b],'head':True}),**searched(),
                 decl_path('similar'):declared('similar',similarityModes=['lexical'],maxResources=250,maxLimit=3),call_path('similar'):self.similar(scores)}) as e:
   run=Run(e.origin,'related','sources/me','--limit','4')
   self.assertEqual(run.code,0,run.err)
   calls=e.calls(call_path('similar'))
   # Three pairs fit in one answer, so the piece goes with two others at a time: every pair of a call is returned, and
   # none of the piece's is crowded out. The pieces sharing most topics go first, then the nearest in a list's order.
   self.assertEqual([ids_asked(c) for c in calls],[['sources/me','sources/p3','sources/p4'],['sources/me','sources/p9','sources/p2'],['sources/me','sources/p5','sources/p1']])
   for c in calls:
    self.assertEqual({k:argument(c,k) for k in ('type','fields','threshold','limit')},{'type':'chris-bot/source','fields':[['body','title'],['body','summary'],['body','tags']],'threshold':0,'limit':3})
   # Ranked by the endpoint's score; equal scores keep the nearer piece first; a piece that shares no word is left out.
   self.assertEqual([i['source_id'] for i in run.out['items']],['blog:p4','blog:p5','blog:p9','blog:p3'])
   self.assertEqual([i['match'] for i in run.out['items']][:3],[{'score':0.6,'shared':['A']},{'score':0.6,'shared':['A']},{'score':0.4,'shared':['B']}])
   self.assertEqual(run.out['items'][3]['match'],{'score':0.2,'shared':['A','B']})
   self.assertEqual((run.out['source']['source_id'],run.out['lists'],run.out['candidates'],run.out['compared']),('blog:me',['A','B'],9,6))
   self.assertEqual([a['path'] for a in e.asked if a['method']=='GET'],['/sources/me',topics_route('a','b'),OFFER,decl_path('similar')])
   self.assertEqual((run.out['found'],e.calls(QUERY)),(0,[]))
 def test_related_of_a_piece_with_no_topic_goes_by_its_collection(self):
  c=listing('collections/blog/2004','2004','p1','me','p2',kind='chris-bot/collection')
  with Endpoint({'/sources/me':piece('me',collection='collections/blog/2004'),'/collections/blog/2004':(200,{},c),**searched(),
                 decl_path('similar'):declared('similar',maxResources=250,maxLimit=100),call_path('similar'):self.similar({'p1':0.3,'p2':0.5})}) as e:
   run=Run(e.origin,'related','sources/me')
   self.assertEqual(run.code,0,run.err)
   self.assertEqual([ids_asked(c) for c in e.calls(call_path('similar'))],[['sources/me','sources/p1','sources/p2']])
   self.assertEqual([i['source_id'] for i in run.out['items']],['blog:p2','blog:p1']);self.assertEqual(run.out['lists'],['2004'])
 def test_related_is_refused_where_the_endpoint_does_not_say_how_many_pairs_a_call_returns(self):
  a=listing('tags/a','a','p1','me')
  with Endpoint({'/sources/me':piece('me','a'),topics_route('a'):(200,{},{'items':[a],'head':True}),**searched(),decl_path('similar'):declared('similar',maxResources=250),call_path('similar'):self.similar({})}) as e:
   self.failed(Run(e.origin,'related','sources/me'),'maxLimit','stdlib/similar')
   self.assertEqual(e.calls(call_path('similar')),[])
 def test_related_reports_a_topic_list_the_endpoint_did_not_return(self):
  with Endpoint({'/sources/me':piece('me','a','b'),topics_route('a','b'):(200,{},{'items':[listing('tags/a','a','p1','me')],'head':True})}) as e:
   self.failed(Run(e.origin,'related','sources/me'),'Incomplete topic lists')
 def test_around_is_the_passages_before_and_after_a_hit_in_one_graph_call(self):
  def at(n):return {'id':{'id':'passages/p%d'%n},'type':'chris-bot/passage','body':{'source_id':'blog:one','ordinal':n,'text':'passage %d'%n}}
  graph=success({'nodes':[{'resource':at(5),'depth':0},{'resource':at(6),'depth':1},{'resource':at(4),'depth':1}],'edges':[]})
  with Endpoint({'/passages/p5':(200,{},at(5)),call_path('graph'):graph}) as e:
   run=Run(e.origin,'around','passages/p5')
   self.assertEqual(run.code,0,run.err)
   asked=e.calls(call_path('graph'))[0]
   self.assertEqual({k:argument(asked,k) for k in ('roots','edgeTypes','direction','depth','select')},{'roots':[{'id':'passages/p5'}],'edgeTypes':['chris-bot/next-passage'],'direction':'both','depth':1,'select':{'omit':[]}})
   self.assertEqual([r['body']['ordinal'] for r in run.out['passages']],[4,5,6]);self.assertEqual((run.out['passage'],run.out['source_id']),('passages/p5','blog:one'))
   self.assertEqual(len(e.asked),2)
  with Endpoint({'/passages/p5':(200,{},at(5)),call_path('graph'):success({'nodes':[{'resource':at(5),'depth':0},{'resource':at(7),'depth':1}],'edges':[]})}) as e:
   self.failed(Run(e.origin,'around','passages/p5'),'Incomplete')
  with Endpoint({'/sources/me':piece('me')}) as e:
   self.failed(Run(e.origin,'around','sources/me'),'a passage')
 def checking(self,dups=(),findings=()):
  def lint(asked):return success([{'resource':{'id':i},'findings':['A source has a title']} for i in ids_asked(asked) if i[8:] in findings])
  def duplicates(asked):
   members=[i for i in ids_asked(asked) if i[8:] in dups]
   return success([{'members':[{'id':i} for i in members]}] if len(members)>1 else [])
  return lint,duplicates
 def test_check_lints_a_list_s_pieces_and_compares_every_two_of_them_within_what_a_call_reads(self):
  lint,duplicates=self.checking(dups=('s1','s4','s5'),findings=('s2',))
  c=listing('collections/blog/2004','2004','s1','s2','s3','s4','s5',kind='chris-bot/collection')
  with Endpoint({'/collections/blog/2004':(200,{},c),decl_path('lint'):declared('lint',maxResources=2,maxLimit=3),decl_path('duplicates'):declared('duplicates',maxResources=4),
                 call_path('lint'):lint,call_path('duplicates'):duplicates}) as e:
   run=Run(e.origin,'check','collections/blog/2004')
   self.assertEqual(run.code,0,run.err)
   # A lint call reads two here, and so can return every finding of what it read.
   self.assertEqual([ids_asked(a) for a in e.calls(call_path('lint'))],[['sources/s1','sources/s2'],['sources/s3','sources/s4'],['sources/s5']])
   self.assertEqual([argument(a,'limit') for a in e.calls(call_path('lint'))],[2,2,2])
   # A duplicates call compares four: the list in halves of that, and every two halves together, so that any two
   # pieces are compared in some call.
   half=[['sources/s1','sources/s2'],['sources/s3','sources/s4'],['sources/s5']]
   self.assertEqual([ids_asked(a) for a in e.calls(call_path('duplicates'))],[half[0]+half[1],half[0]+half[2],half[1]+half[2]])
   self.assertEqual({k:argument(e.calls(call_path('duplicates'))[0],k) for k in ('type','fields')},{'type':'chris-bot/source','fields':[['body','title'],['body','published']]})
   self.assertEqual((run.out['list'],run.out['pieces'],run.out['calls']),('collections/blog/2004',5,6))
   self.assertEqual(run.out['findings'],[{'source_id':'blog:s2','title':'Title of s2','published':'2004-01-02','url':'https://example.org/s2','findings':['A source has a title']}])
   # One group, though three calls each saw two of its three.
   self.assertEqual([[m['source_id'] for m in g] for g in run.out['duplicates']],[['blog:s1','blog:s4','blog:s5']])
 def test_check_of_a_short_list_is_one_call_of_each(self):
  lint,duplicates=self.checking()
  with Endpoint({'/tags/a':(200,{},listing('tags/a','a','s1','s2','s3')),decl_path('lint'):declared('lint',maxResources=250,maxLimit=100),decl_path('duplicates'):declared('duplicates',maxResources=250),
                 call_path('lint'):lint,call_path('duplicates'):duplicates}) as e:
   run=Run(e.origin,'check','tags/a')
   self.assertEqual(run.code,0,run.err)
   self.assertEqual((len(e.calls(call_path('lint'))),len(e.calls(call_path('duplicates'))),run.out['findings'],run.out['duplicates'],run.out['calls']),(1,1,[],[],2))
 def test_check_refuses_a_list_too_long_to_check_whole_and_checks_none_of_it(self):
  lint,duplicates=self.checking()
  c=listing('collections/tweet/2010','2010',*['s%d'%i for i in range(60)],kind='chris-bot/collection')
  with Endpoint({'/collections/tweet/2010':(200,{},c),decl_path('lint'):declared('lint',maxResources=2,maxLimit=100),decl_path('duplicates'):declared('duplicates',maxResources=4),
                 call_path('lint'):lint,call_path('duplicates'):duplicates}) as e:
   self.failed(Run(e.origin,'check','collections/tweet/2010'),'Too long to check whole','60 pieces')
   self.assertEqual(e.calls(call_path('lint'))+e.calls(call_path('duplicates')),[])
 def test_check_needs_a_list_of_pieces(self):
  with Endpoint({'/sources/me':piece('me')}) as e:
   self.failed(Run(e.origin,'check','sources/me'),'a list of pieces')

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
 def test_too_many_requests_says_how_long_to_wait(self):
  with Endpoint({OFFER:capabilities('lexical'),SEARCH:problem(429,'rate-limited','after-delay','Too many requests',{'Retry-After':'7'})}) as e:
   self.failed(Run(e.origin,'search','go_router','--mode','lexical'),'BDP HTTP 429','Retry-After: 7','rate-limited')
   self.assertEqual(len(e.calls(SEARCH)),1)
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
 def test_a_short_or_empty_page_with_a_cursor_is_followed_to_the_last(self):
  # In the order the endpoint was asked for: the client sorts nothing itself.
  pages=[lambda a:page(a,[],'c1'),lambda a:page(a,[part(0)],'c2'),lambda a:page(a,[part(1),part(2)])]
  with Endpoint({'/opaque/eA':source(3),QUERY:lambda asked:pages.pop(0)(asked)}) as e:
   run=Run(e.origin,'context','opaque/eA')
   self.assertEqual((run.code,[r['body']['ordinal'] for r in run.out['passages']]),(0,[0,1,2]),run.err)
   self.assertEqual([argument(a,'request').get('after') for a in e.calls(QUERY)],[None,'c1','c2'])
 def test_a_selection_unfinished_at_the_stated_bound_is_reported_not_returned_in_part(self):
  # Thirty-one pages of one passage each would complete this source; the client stops at twenty.
  served=[]
  def more(asked):n=len(served);served.append(n);return page(asked,[part(n)],None if n==30 else 'c%d'%n)
  with Endpoint({'/opaque/eA':source(31),QUERY:more}) as e:
   self.failed(Run(e.origin,'context','opaque/eA'),'Incomplete selection','20 pages')
   self.assertEqual(len(e.calls(QUERY)),20)
 def test_a_page_that_neither_ends_nor_continues_is_reported(self):
  with Endpoint({'/opaque/eA':source(3),QUERY:success({'items':[part(0)],'head':False})}) as e:
   self.failed(Run(e.origin,'context','opaque/eA'),'neither the last nor continued')
 def test_a_repeated_cursor_is_reported(self):
  with Endpoint({'/opaque/eA':source(3),QUERY:success({'items':[],'head':False,'cursor':'same'})}) as e:
   self.failed(Run(e.origin,'context','opaque/eA'),'repeated a continuation cursor')
 def test_a_context_missing_a_passage_is_reported(self):
  with Endpoint({'/opaque/eA':source(3),QUERY:success({'items':[part(0),part(2)],'head':True})}) as e:
   self.failed(Run(e.origin,'context','opaque/eA'),'Incomplete linked source context')

if __name__=='__main__':unittest.main()
