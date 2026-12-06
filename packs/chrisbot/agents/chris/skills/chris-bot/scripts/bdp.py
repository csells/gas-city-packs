#!/usr/bin/env python3
"""Deterministic BDP retrieval; no credentials, models or non-BDP routes."""
import argparse,json,os,re,sys,time,uuid,urllib.request,urllib.parse,urllib.error
MEDIA='application/json'
BASE=os.environ.get('CHRIS_BOT_BDP_ORIGIN','https://bdp.sellsbrothers.com').rstrip('/')
MODES=['lexical','semantic','hybrid']
# One search is one call, and the endpoint offers no continuation. The client asks for this many ranked hits,
# or fewer where the endpoint's capabilities say a search (or a mode) returns fewer: it never asks beyond them.
HITS=100
# A selection is followed through at most this many pages of 100. Past that the client reports it incomplete.
PAGES=20
# Where the endpoint describes stdlib/search: its discovery extension (not Core, which since 0.2.3 RC3.1 discovers no
# operations; RC4's stdlib profile will).
SEARCH='/sys/operations/stdlib/search'

class BdpHttpError(RuntimeError):
    def __init__(self,status,result,retry_after=None):
        self.status=status;self.result=result
        super().__init__(f'BDP HTTP {status}{f" (Retry-After: {retry_after})" if retry_after else ""}: {json.dumps(result)}')

CALL=re.compile(r'^/stdlib/[a-z]+/-/call$')
def exchange(path,body=None):
    """One request: the decoded answer and its response headers. Anything but a 200 with a JSON body raises."""
    target=urllib.parse.urljoin(BASE+'/',path)
    if urllib.parse.urlsplit(target).netloc!=urllib.parse.urlsplit(BASE).netloc:raise ValueError('Cross-origin BDP request refused')
    # The skill only reads: the one request with a body is a stdlib call, a read.
    if body is not None and not CALL.search(urllib.parse.urlsplit(target).path):raise ValueError('This client only reads: a request with a body is a stdlib call (/stdlib/<operation>/-/call)')
    headers={'Accept':MEDIA,'User-Agent':''}
    if body is not None:headers['Content-Type']=MEDIA
    req=urllib.request.Request(target,headers=headers,data=None if body is None else json.dumps(body).encode())
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req,timeout=90) as r:raw=r.read().decode();status=r.status;got=r.headers
        except urllib.error.HTTPError as e:
            status=e.code;raw=e.read().decode();got=e.headers
        try:result=json.loads(raw);decoded=True
        except json.JSONDecodeError:result={'detail':raw[:400]};decoded=False
        kept={k:got.get(k) for k in ('Retry-After',) if got.get(k) is not None}
        log=os.environ.get('CHRIS_BOT_HTTP_LOG')
        if log:
            with open(log,'a') as f:f.write(json.dumps({'url':target,'method':'GET' if body is None else 'POST','request':body,'status':status,'headers':kept,'response':result,'attempt':attempt+1})+'\n')
        # A Problem says whether trying again can help. A gateway failure that says nothing may be transient.
        final=isinstance(result,dict) and result.get('retry') in ('never','after-state-change')
        if status in [502,503,504] and not final and attempt<2:
            time.sleep(2**attempt);continue
        if status!=200:raise BdpHttpError(status,result,kept.get('Retry-After'))
        if not decoded:raise ValueError('BDP answered 200 with a body that is not JSON: '+raw[:200])
        return result,got
def request(path,body=None):return exchange(path,body)[0]

def condition(kind,**fields):return {'kind':'cond','condition':{'kind':kind,**fields}}
def compare(name,op,value):return condition('compare',field=['body',*name.split('.')],op=op,value=value)
def invoke(name,args):
    """The operation's value and the whole reply it came in."""
    result,_=exchange('/stdlib/'+name+'/-/call',{'arguments':[{'name':k,'value':v} for k,v in args.items()],'idempotencyKey':uuid.uuid4().hex})
    outcome=result.get('outcome') if isinstance(result,dict) else None
    if not isinstance(outcome,dict) or outcome.get('kind')!='success':raise ValueError('BDP operation did not succeed: '+json.dumps(result))
    return outcome['value'],result
def call(name,args):return invoke(name,args)[0]
def query(where,sort=None):
    """Every resource a predicate selects, in the endpoint's order or the one asked for. A page is full while the selection goes on; only head:true ends it.
    A selection the endpoint cannot bound is refused (400 limit-exceeded), with the indexed fields that would narrow it."""
    items=[];after=None;seen=set()
    for _ in range(PAGES):
        try:page=call('query',{'where':where,**({'sort':sort} if sort else {}),'request':{'limit':100,**({'after':after} if after else {})}})
        except BdpHttpError as e:
            if isinstance(e.result,dict) and e.result.get('code')=='limit-exceeded':raise ValueError('Unbounded selection, not a miss: '+str(e.result.get('detail') or 'the endpoint cannot bound this query.')) from e
            raise
        items.extend(page['items'])
        if page.get('head'):return {'items':items}
        after=page.get('cursor')
        if not after:raise ValueError('BDP returned a page that is neither the last nor continued by a cursor')
        if after in seen:raise ValueError('BDP repeated a continuation cursor')
        seen.add(after)
    raise ValueError(f'Incomplete selection: the endpoint was still returning a cursor after {PAGES} pages ({len(items)} resources read). A partial selection is not reported as the whole; narrow it.')

def search_offer():
    """How the endpoint says it can be searched (the capability metadata of stdlib/search, discovered at
    /sys/operations/stdlib/search): its modes, how many hits a search and each mode may return, where a reply says
    whether there are more, and the orders it can put matches in."""
    try:offered=request(SEARCH)['metadata']['capabilities']
    except (KeyError,TypeError):offered=None
    if not isinstance(offered,dict) or not isinstance(offered.get('modes'),list) or not offered['modes']:raise ValueError(f'This endpoint does not advertise stdlib/search modes at {SEARCH}, so the client cannot search it')
    return offered
def best_mode(offered):
    for mode in ('hybrid','lexical'):
        if mode in offered:return mode
    raise ValueError('The endpoint offers only these search modes: '+', '.join(offered)+'. Name one with --mode.')
def most_hits(offered,mode):
    """The most hits one search in this mode may return, as the endpoint states it."""
    most=(offered.get('modeLimits') or {}).get(mode,offered.get('maxLimit'))
    if not isinstance(most,int) or isinstance(most,bool) or most<1:raise ValueError(f'The endpoint does not say how many results a {mode} search may return (maxLimit or modeLimits at '+SEARCH+')')
    return most
def newest_first(offered):
    """The order the endpoint offers for everything a search matches, newest first, and the modes it is offered in."""
    sort=offered.get('sort') or {}
    order=next((o for o in sort.get('orders') or [] if isinstance(o,list) and len(o)==1 and isinstance(o[0],dict) and o[0].get('field')==['body','published'] and o[0].get('order')=='desc'),None)
    modes=[m for m in sort.get('modes') or [] if m in offered['modes']]
    if not order or not modes:raise ValueError('This endpoint does not offer its matches newest first (stdlib/search sort at '+SEARCH+'), so --recent cannot be answered')
    return order,modes
def more_in(offered,reply):
    """Whether the endpoint has more than it returned, read from the reply where its capabilities say it says so."""
    path=offered.get('more');value=reply
    if not isinstance(path,list) or not path:value=None
    else:
        for step in path:value=value.get(step) if isinstance(value,dict) else None
    if not isinstance(value,bool):raise ValueError('The endpoint did not say whether there are more results than it returned (stdlib/search more at '+SEARCH+', and the reply it names)')
    return value
def kinds():
    """The kinds of work the endpoint holds, as its archive lists them."""
    return [s['kind'] for s in request('/archive')['body']['shelves']]
def choose(hits,limit,per_source):
    """The hits in the endpoint's order, keeping at most per_source passages of one source."""
    chosen=[];seen={}
    for h in hits:
        # A resource written since the corpus was last derived is a hit of its own (a post, not a passage), by its id.
        source=h['resource']['body'].get('source_id') or h['resource']['id']['id']
        if seen.get(source,0)>=per_source:continue
        chosen.append(h);seen[source]=seen.get(source,0)+1
        if len(chosen)>=limit:break
    return chosen
def follow(ref):
    """A resource by the reference the endpoint gave: its id, or its address on this endpoint."""
    if isinstance(ref,dict):ref=ref['id']
    if ref.startswith(('http://','https://')):
        if not ref.startswith(BASE+'/'):raise ValueError('Cross-origin BDP request refused')
        ref=ref[len(BASE)+1:]
    return request('/'+'/'.join(urllib.parse.quote(part,safe='') for part in ref.split('/')))
def by_key(key,select=None):
    """The source a key (body.source_id) names, as the endpoint finds it: one indexed list request."""
    where=[{'kind':'is-type','type':{'type':'chris-bot/source'},'match':'exact'},{'kind':'compare','field':['body','source_id'],'op':'eq','value':key}]
    items=request('/-/list?'+urllib.parse.urlencode({'where':json.dumps(where),'limit':'1',**({'select':json.dumps(select)} if select else {})}))['items']
    if not items:raise BdpHttpError(404,{'code':'resource-not-found','detail':f'The endpoint holds no source {key}'})
    return items[0]

def search(args):
    offered=search_offer()
    if args.recent:
        order,date_modes=newest_first(offered)
        if args.mode and args.mode not in date_modes:raise ValueError(f'The endpoint puts matches newest first only in mode {", ".join(date_modes)}; --recent cannot be asked in mode {args.mode}')
        mode=args.mode or date_modes[0]
    else:order,mode=None,args.mode or best_mode(offered['modes'])
    asking=min(HITS,most_hits(offered,mode))
    if args.limit is not None and not 1<=args.limit<=asking:raise ValueError(f'--limit must be between 1 and {asking}: a {mode} search on this endpoint returns at most {asking} hits')
    if args.kind:
        held=kinds()
        if args.kind not in held:raise ValueError(f'The endpoint has no kind {args.kind!r}; its kinds are: {", ".join(held)}')
    filters=[]
    if not args.fiction:filters.append(compare('genre','ne','fiction'))
    if not args.unverified:filters.append(compare('attribution.confidence','ne','unverified'))
    for key,value in [('kind',args.kind),('voice',args.voice)]:
        if value:filters.append(compare(key,'eq',value))
    if args.since:filters.append(compare('published','ge',args.since))
    if args.until:filters.append(compare('published','lt',args.until))
    asked={'text':' '.join(args.terms),'mode':mode,'select':{'omit':[]},'limit':asking,**({'sort':order} if order else {})}
    if filters:asked['where']={'kind':'all','of':filters}
    try:hits,reply=invoke('search',asked)
    except BdpHttpError as e:
        # Words so common the endpoint will not rank them: a refusal of these words, not a finding that nothing was said.
        # Known by its Problem code and the limit it names; its status is 400 since BDP Core 0.2.3's third candidate.
        if isinstance(e.result,dict) and e.result.get('code')=='limit-exceeded' and e.result.get('limit')=='search-work':
            raise ValueError('Too broad, not a miss: '+str(e.result.get('detail') or 'the endpoint refused to rank words this common.')+' Search again with a more specific term (a name, a technology, a distinctive word from the question); do not report that nothing was found.') from e
        if mode=='lexical':raise
        raise RuntimeError(f'{e}\nThe {mode} search failed and was not answered as another mode. Use --mode lexical to ask for word search.') from e
    if not isinstance(hits,list):raise ValueError('The endpoint answered a search with something other than a list of hits')
    more=more_in(offered,reply)
    # The endpoint applies a filter to a window of its best-ranked matches, so a filtered search can come back short, or empty, with more beyond it.
    if not hits and more:raise ValueError('Not a miss: the endpoint applied the filters to its best-ranked matches only, none passed, and it says more matches exist beyond them. Make the search text more specific, or drop --kind, --voice, --since or --until.')
    limit=args.limit if args.limit is not None else (min(50,asking) if args.sources else 12)
    chosen=choose([h for h in hits if h['resource']['type']=='chris-bot/passage'] if args.sources else hits,limit,1 if args.sources else 2)
    said='newest first: everything the words match, put in date order by the endpoint' if order else 'endpoint ranking'
    if args.sources:
        # Each hit names its source by reference; those are the sources asked for.
        ids=[h['resource']['body']['source']['id'] for h in chosen]
        found={r['id']['id']:r for r in query(condition('compare',field=['id','id'],op='in',value=ids))['items']} if ids else {}
        if set(found)!=set(ids):raise ValueError('Incomplete source acquisition')
        per={}
        for h in hits:
            if h['resource']['type']=='chris-bot/passage':per[h['resource']['body']['source_id']]=per.get(h['resource']['body']['source_id'],0)+1
        items=[{**found[i],'match':{'score':h['score'],'snippet':h['snippet'],'passage':h['resource']['id']['id'],'hits':per[h['resource']['body']['source_id']]}} for i,h in zip(ids,chosen)]
        selection=said+'; one entry per source, by its first passage'
    else:
        items=[{**h['resource'],'match':{'score':h['score'],'snippet':h['snippet']}} for h in chosen]
        selection=said+'; at most two passages per source'
    result={'mode':mode,'ranked':len(hits),'shown':len(items),'more':more,'selection':selection}
    if more and filters and len(hits)<asking:result['note']=f'Short, not complete: the endpoint applied the filters to its best-ranked matches only and {len(hits)} passed. More matches exist beyond them. Make the search text more specific to reach them.'
    return {**result,'items':items}

def read_source(source,unverified):
    if source['type']!='chris-bot/source':raise ValueError('Context requires a source Bead')
    if source['body'].get('attribution',{}).get('confidence')=='unverified' and not unverified:raise ValueError('Unverified transcript: use --unverified only to examine the transcript as an artifact, never as verified personal testimony.')
    return source
def is_key(ref):
    """A key a source goes by (body.source_id, such as blog:2011/12706), rather than a reference the endpoint gave."""
    return not ref.startswith(('http://','https://')) and ':' in ref.split('/')[0]
def source_of(ref,unverified):
    """The source a key or a reference names."""
    return read_source(by_key(ref) if is_key(ref) else follow(ref),unverified)
def context(ref,unverified=False):
    source=source_of(ref,unverified)
    contained={'kind':'via','edge':'chris-bot/contains-passage','direction':'in','where':condition('compare',field=['id','id'],op='eq',value=source['id']['id'])}
    # In the source's own order, as the endpoint gives it.
    passages=query({'kind':'all','of':[condition('is-type',type={'type':'chris-bot/passage'},match='exact'),compare('source_id','eq',source['body']['source_id']),contained]},sort=[{'field':['body','ordinal']}])['items']
    if [r['body']['ordinal'] for r in passages]!=list(range(source['body']['chunk_count'])):raise ValueError('Incomplete linked source context')
    return {'source':source,'passages':passages}
def listed_only(source):
    """A piece the endpoint has only the listing of (a talk with no recording to transcribe, a book with no manuscript)."""
    b=source['body'];link=(b.get('listing') or {}).get('links') or [{'url':b.get('url')}]
    raise ValueError(f"Listed only: the endpoint has the listing of {b['source_id']} ({b['title']}) and none of its words. Cite it as listed, at {link[0]['url']}; quote nothing from it.")
def text(ref,unverified=False):
    """The whole piece. By its key: the source with its text filled in, in one request. By a reference: the resource
    it names, then the one its own text or source reference names."""
    if is_key(ref):
        source=by_key(ref,{'expand':['text']});whole=source['body']['text']
        if whole is None:listed_only(source)
        source={**source,'body':{**source['body'],'text':whole['id']}}
    else:
        named=follow(ref)
        if named['type']=='chris-bot/source' and named['body'].get('text') is None:listed_only(named)
        whole,source=(named,follow(named['body']['source'])) if named['type']=='chris-bot/text' else (follow(named['body']['text']),named)
    if whole['type']!='chris-bot/text':raise ValueError('Text requires a text Bead')
    return {'source':read_source(source,unverified),'markdown':whole['body']['markdown']}
def review_draft(draft):
    flags=[]
    for sentence in re.split(r'(?<=[.!?])\s+',draft):
        uncertain=re.search(r"(?:can(?:not|['’]t) (?:establish|determine|confirm)|don['’]t know)",sentence,re.I)
        current=re.search(r'\b(today|now|currently|still)\b',sentence,re.I)
        position=re.search(r"\bI(?: (?:now|currently|still|don['’]t|would|wouldn['’]t)){0,2} (?:recommend|think|prefer|believe|use|point)\b|\bmy (?:current )?view\b",sentence,re.I)
        if current and position and not uncertain:flags.append('undated-current-position')
    if re.search(r"\bI (?:never|have never|haven['’]t|didn['’]t) (?:gave|give|say|said|write|wrote|written|published|publish|explain|explained)\b",draft,re.I):flags.append('unsupported-absence-claim')
    return sorted(set(flags))

def main():
    p=argparse.ArgumentParser(description=__doc__);subs=p.add_subparsers(dest='command',required=True)
    s=subs.add_parser('search');s.add_argument('terms',nargs='+');s.add_argument('--sources',action='store_true');s.add_argument('--kind',help='One of the kinds the endpoint\'s archive lists');s.add_argument('--voice',choices=['chris','coauthored','conversation']);s.add_argument('--since');s.add_argument('--until');s.add_argument('--fiction',action='store_true');s.add_argument('--unverified',action='store_true')
    s.add_argument('--limit',type=int,help='Show at most this many: no more than the endpoint returns for the mode')
    s.add_argument('--recent',action='store_true',help='Everything the words match, newest first, in the order the endpoint gives')
    s.add_argument('--mode',choices=MODES,help='Ask for this search mode instead of the best one the endpoint offers')
    c=subs.add_parser('context');c.add_argument('reference');c.add_argument('--unverified',action='store_true')
    t=subs.add_parser('text',help='Read one whole piece in a single request');t.add_argument('reference');t.add_argument('--unverified',action='store_true')
    g=subs.add_parser('get');g.add_argument('path',nargs='?',default='/')
    v=subs.add_parser('verify',help='Check a draft supplied on stdin for demonstrated grounding failures and an optional length bound')
    v.add_argument('--max-words',type=int,help='Flag a draft that exceeds the requested conversational word budget')
    a=p.parse_args()
    if a.command=='verify':
        draft=sys.stdin.read();flags=review_draft(draft);words=len(draft.split())
        if a.max_words is not None:
            if a.max_words<1:p.error('--max-words must be positive')
            if words>a.max_words:flags.append('over-word-budget')
        print(json.dumps({'words':words,'max_words':a.max_words,'requires_revision':flags,'scope':'Deterministic length and narrow wording checks; not factual or voice certification.','action':'Shorten an over-budget reply to the current turn. Keep historical views dated and state unknown facts without claims about never publishing them.' if flags else 'Check each claim, speaker and date against the retrieved passages.'}));return
    result=search(a) if a.command=='search' else context(a.reference,a.unverified) if a.command=='context' else text(a.reference,a.unverified) if a.command=='text' else request(a.path)
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':
    try:main()
    except (RuntimeError,ValueError,OSError) as e:print(str(e),file=sys.stderr);sys.exit(1)
    except (KeyError,IndexError,TypeError) as e:print(f'Unexpected BDP representation: {type(e).__name__}: {e}',file=sys.stderr);sys.exit(1)
