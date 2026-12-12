#!/usr/bin/env python3
"""Deterministic BDP retrieval; no credentials, models or non-BDP routes."""
import argparse,http.client,json,os,re,sys,time,uuid,urllib.request,urllib.parse,urllib.error
MEDIA='application/json'
BASE=os.environ.get('CHRIS_BOT_BDP_ORIGIN','https://bdp.sellsbrothers.com').rstrip('/')
MODES=['lexical','semantic','hybrid']
# One search is one call, and the endpoint offers no continuation. The client asks for this many ranked hits,
# or fewer where the endpoint's capabilities say a search (or a mode) returns fewer: it never asks beyond them.
HITS=100
# A selection is followed through at most this many pages of 100. Past that the client reports it incomplete.
PAGES=20
# Where the endpoint keeps the standard library's operations: BDP addresses a package's member at
# /sys/packages/<binding>/<memberName>. An operation's declaration is read there, and it is called there.
STDLIB='/sys/packages/stdlib/'
SEARCH=STDLIB+'search'
# The corpus's own types, as its package declares them (/sys/packages/corpus/<name>). A piece is a post, a page or a
# document: the thing Chris wrote, whole. A passage is a place in a piece, with the words at that place. The family's
# root is what every one of them is.
PIECES=['corpus/post','corpus/page','corpus/document']
PASSAGE='corpus/passage'
FAMILY='corpus'
# What a piece says of itself without its words: everything but its body.
BRIEF={'omit':['/body/body']}
# A post writes its address on the site it is published at; a document writes a whole address.
SITE='https://sellsbrothers.com'
def address(url):return SITE+url if isinstance(url,str) and url.startswith('/') else url
# `around` reads at most this many passages each way; the whole piece is `context`.
AROUND=20
# `related` compares a piece with its nearest neighbours in this many similar calls.
RELATED=3
# `check` makes at most this many lint and duplicates calls. A list that needs more is refused whole, to be checked in parts.
CHECKS=40

class BdpHttpError(RuntimeError):
    def __init__(self,status,result,retry_after=None):
        self.status=status;self.result=result
        super().__init__(f'BDP HTTP {status}{f" (Retry-After: {retry_after})" if retry_after else ""}: {json.dumps(result)}')

def wait_of(retry_after,attempt):
    """How long to wait out a 429, in seconds: what it names; five seconds and then ten when it names none or names
    a date (the zone's limit refuses for ten seconds); and None when that is more than half a minute, which is the
    caller's to decide."""
    try:seconds=float(retry_after) if retry_after is not None else 5*(attempt+1)
    except ValueError:seconds=5*(attempt+1)
    return seconds if 0<=seconds<=30 else None

# A call of an operation: one of the standard library's, or one of the corpus's own package, which the client makes
# only after the operation's declaration says it is safe (operation, below).
CALL=re.compile(r'^/sys/packages/(?:stdlib|corpus)/[a-z]+/-/call$')
def exchange(path,body=None):
    """One request: the decoded answer and its response headers. Anything but a 200 with a JSON body raises."""
    target=urllib.parse.urljoin(BASE+'/',path)
    if urllib.parse.urlsplit(target).netloc!=urllib.parse.urlsplit(BASE).netloc:raise ValueError('Cross-origin BDP request refused')
    # The skill only reads: the one request with a body is the call of an operation that reads.
    if body is not None and not CALL.search(urllib.parse.urlsplit(target).path):raise ValueError('This client only reads: a request with a body is the call of an operation that reads ('+STDLIB+'<operation>/-/call)')
    headers={'Accept':MEDIA,'User-Agent':''}
    if body is not None:headers['Content-Type']=MEDIA
    req=urllib.request.Request(target,headers=headers,data=None if body is None else json.dumps(body).encode())
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req,timeout=90) as r:raw=r.read().decode();status=r.status;got=r.headers
        except urllib.error.HTTPError as e:
            status=e.code;raw=e.read().decode();got=e.headers
        except http.client.IncompleteRead as e:
            # The connection ended before the whole answer arrived. There is nothing to decode, and asking again can help.
            if attempt<2:time.sleep(2**attempt);continue
            raise RuntimeError(f'BDP sent an incomplete answer three times (the last time {len(e.partial)} bytes of {target} arrived, fewer than it said). Not a miss: try again.') from e
        try:result=json.loads(raw);decoded=True
        except json.JSONDecodeError:result={'detail':raw[:400]};decoded=False
        kept={k:got.get(k) for k in ('Retry-After',) if got.get(k) is not None}
        log=os.environ.get('CHRIS_BOT_HTTP_LOG')
        if log:
            with open(log,'a') as f:f.write(json.dumps({'url':target,'method':'GET' if body is None else 'POST','request':body,'status':status,'headers':kept,'response':result,'attempt':attempt+1})+'\n')
        # Too many requests (the zone's rate limit, or the endpoint's): the request was not answered. Wait as long as
        # it says and ask again, twice at most.
        if status==429 and attempt<2:
            wait=wait_of(kept.get('Retry-After'),attempt)
            if wait is not None:time.sleep(wait);continue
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
    result,_=exchange(STDLIB+name+'/-/call',{'arguments':[{'name':k,'value':v} for k,v in args.items()],'idempotencyKey':uuid.uuid4().hex})
    outcome=result.get('outcome') if isinstance(result,dict) else None
    if not isinstance(outcome,dict) or outcome.get('kind')!='success':raise ValueError('BDP operation did not succeed: '+json.dumps(result))
    return outcome['value'],result
def call(name,args):return invoke(name,args)[0]
def operation(address,args):
    """The value of one of the corpus's own operations, at the address the endpoint declares it. It is called only if
    its declaration says it is safe: an operation that changes nothing."""
    declared=request(address)
    if declared.get('type')!='operation' or declared.get('body',{}).get('safe') is not True:raise ValueError(f'This client only reads: {address} is not declared as a safe operation, so it is not called')
    result,_=exchange(address+'/-/call',{'arguments':[{'name':k,'value':v} for k,v in args.items()],'idempotencyKey':uuid.uuid4().hex})
    outcome=result.get('outcome') if isinstance(result,dict) else None
    if not isinstance(outcome,dict) or outcome.get('kind')!='success':raise ValueError('BDP operation did not succeed: '+json.dumps(result))
    return outcome['value']
class Retired(Exception):
    """The endpoint no longer keeps a channel: what it read has been written since (410)."""
def pull_path(channel):
    """Where a channel the endpoint named is read: at its id under this endpoint, never another."""
    ident=channel.get('id') if isinstance(channel,dict) else None
    if not isinstance(ident,str) or not ident:raise ValueError('BDP returned part of an answer and named no channel that holds the rest')
    if channel.get('scope') and channel['scope'].rstrip('/')!=BASE:raise ValueError('Cross-origin BDP request refused')
    return '/'+'/'.join(urllib.parse.quote(part,safe='') for part in ident.split('/'))+'/-/pull'
def rest(first,get=request):
    """What follows a first answer. An answer with no cursor is whole. One with a cursor names the channel that holds
    everything, and the rest are that channel's windows after the cursor, to the window that carries none. A window
    can be short, or empty, and still not be the last: only a window without a cursor ends it."""
    after=first.get('cursor')
    if not after:return []
    path=pull_path(first.get('channel'));items=[];seen={after}
    for _ in range(PAGES):
        try:window=get(path+'?'+urllib.parse.urlencode({'after':after,'limit':'100'}))
        except BdpHttpError as e:
            if e.status==410:raise Retired() from None
            raise
        items.extend(window['items']);after=window.get('cursor')
        if not after:return items
        if after in seen:raise ValueError('BDP repeated a continuation cursor')
        seen.add(after)
    raise ValueError(f'Incomplete selection: the endpoint was still returning a cursor after {PAGES} windows ({len(items)} more resources read). A partial selection is not reported as the whole; narrow it.')
def whole(ask,get=request):
    """Everything a question selects: its first answer and what follows it. The endpoint stops keeping a channel when
    the corpus is written, so the question is asked again from its start; three times running is an error."""
    for _ in range(3):
        first=ask()
        try:return first['items']+rest(first,get)
        except Retired:continue
    raise ValueError('The corpus was written three times while this was being read. Not a miss: try again.')
def query(where,sort=None,select=None):
    """Every resource a predicate selects, in the endpoint's order or the one asked for.
    A selection the endpoint cannot bound is refused (400 limit-exceeded), with the indexed fields that would narrow it."""
    def ask():
        try:return call('query',{'where':where,**({'sort':sort} if sort else {}),**({'select':select} if select else {}),'limit':100})
        except BdpHttpError as e:
            if isinstance(e.result,dict) and e.result.get('code')=='limit-exceeded':raise ValueError('Unbounded selection, not a miss: '+str(e.result.get('detail') or 'the endpoint cannot bound this query.')) from e
            raise
    return {'items':whole(ask)}

def search_offer():
    """How the endpoint says it can be searched (the capability metadata of stdlib/search, discovered at
    /sys/packages/stdlib/search): its modes, how many hits a search and each mode may return, where a reply says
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
    order=next((o for o in sort.get('orders') or [] if isinstance(o,list) and len(o)==1 and isinstance(o[0],dict) and o[0].get('field')==['body','published'] and o[0].get('direction')=='desc'),None)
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
def piece_of(hit):
    """The piece a search hit is a place in, by the reference the passage carries."""
    return hit['resource']['body']['piece']['id']
def choose(hits,limit,per_piece):
    """The hits in the endpoint's order, keeping at most per_piece passages of one piece."""
    chosen=[];seen={}
    for h in hits:
        piece=piece_of(h)
        if seen.get(piece,0)>=per_piece:continue
        chosen.append(h);seen[piece]=seen.get(piece,0)+1
        if len(chosen)>=limit:break
    return chosen
def follow(ref,select=None):
    """A resource by the reference the endpoint gave: its id, or its address on this endpoint."""
    if isinstance(ref,dict):ref=ref['id']
    if ref.startswith(('http://','https://')):
        if not ref.startswith(BASE+'/'):raise ValueError('Cross-origin BDP request refused')
        ref=ref[len(BASE)+1:]
    return request('/'+'/'.join(urllib.parse.quote(part,safe='') for part in ref.split('/'))+('?'+urllib.parse.urlencode({'select':json.dumps(select)}) if select else ''))
def a_piece():return condition('compare',field=['type'],op='in',value=PIECES)
def a_passage():return condition('is-type',type={'type':PASSAGE},match='exact')
def by_key(key,select=None):
    """The piece a key (body.key) names, as the endpoint finds it: one indexed request. A passage carries its
    piece's key too, so the request says it wants the piece."""
    where=[{'kind':'compare','field':['type'],'op':'in','value':PIECES},{'kind':'compare','field':['body','key'],'op':'eq','value':key}]
    items=request('/-/enumerate?'+urllib.parse.urlencode({'where':json.dumps(where),'limit':'1',**({'select':json.dumps(select)} if select else {})}))['items']
    if not items:raise BdpHttpError(404,{'code':'resource-not-found','detail':f'The endpoint holds no piece {key}'})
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
    # A bound holds only of a date (BDP Core 0.2.3, gastownhall/bdp#766): an undated passage meets neither.
    if args.until:filters.append(compare('published','lt',args.until))
    # One piece, by its key: the index is limited to its passages before anything is ranked.
    if args.within:filters.append(compare('key','eq',args.within))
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
    limit=args.limit if args.limit is not None else (min(50,asking) if args.pieces else 12)
    # One piece asked for by name is shown as far as the limit goes; otherwise no piece crowds out the others.
    chosen=choose(hits,limit,1 if args.pieces else limit if args.within else 2)
    said='newest first: everything the words match, put in date order by the endpoint' if order else 'endpoint ranking'
    if args.pieces:
        # Each hit names its piece by reference; those are the pieces asked for, each without its body (`text` reads that).
        ids=[piece_of(h) for h in chosen]
        found={r['id']['id']:r for r in query(among(ids),select=BRIEF)['items']} if ids else {}
        if set(found)!=set(ids):raise ValueError('Incomplete piece acquisition')
        per={}
        for h in hits:per[piece_of(h)]=per.get(piece_of(h),0)+1
        items=[{**found[i],'match':{'score':h['score'],'snippet':h['snippet'],'passage':h['resource']['id']['id'],'hits':per[i]}} for i,h in zip(ids,chosen)]
        selection=said+'; one entry per piece, by its first passage'
    else:
        items=[{**h['resource'],'match':{'score':h['score'],'snippet':h['snippet']}} for h in chosen]
        selection=said+('; the passages of one piece' if args.within else '; at most two passages per piece')
    result={'mode':mode,'ranked':len(hits),'shown':len(items),'more':more,'selection':selection}
    if more and filters and len(hits)<asking:result['note']=f'Short, not complete: the endpoint applied the filters to its best-ranked matches only and {len(hits)} passed. More matches exist beyond them. Make the search text more specific to reach them.'
    return {**result,'items':items}

def read_piece(piece,unverified):
    if piece['type'] not in PIECES:raise ValueError('This reads a piece (a post, a page or a document). A passage names its piece: give its body.key, or the reference at its body.piece')
    if piece['body'].get('attribution',{}).get('confidence')=='unverified' and not unverified:raise ValueError('Unverified transcript: use --unverified only to examine the transcript as an artifact, never as verified personal testimony.')
    return piece
def is_key(ref):
    """A key a piece goes by (body.key, such as blog:2011/12706), rather than a reference the endpoint gave."""
    return not ref.startswith(('http://','https://')) and ':' in ref.split('/')[0]
def piece_named(ref,unverified,select=None):
    """The piece a key or a reference names."""
    return read_piece(by_key(ref,select) if is_key(ref) else follow(ref,select),unverified)
def passages_of(piece,ordinals=None):
    """A piece's passages in the order of their numbers, as the endpoint holds them: one indexed read a page."""
    of=[a_passage(),compare('piece.id','eq',piece),*([compare('ordinal','in',ordinals)] if ordinals is not None else [])]
    return query({'kind':'all','of':of},sort=[{'field':['body','ordinal']}])['items']
def context(ref,unverified=False):
    """A piece without its body, and its passages in order: what a search ranks, each a place in the body."""
    piece=piece_named(ref,unverified,BRIEF)
    passages=passages_of(piece['id']['id'])
    # The selection ended, so nothing is missing from its end; numbered from 0 without a gap, nothing from its middle.
    if [r['body']['ordinal'] for r in passages]!=list(range(len(passages))):raise ValueError('Incomplete context: the piece\'s passages are not numbered from 0 without a gap')
    return {'piece':piece,'passages':passages}
def listed_only(piece):
    """A piece the endpoint has only the listing of (a talk with no recording to transcribe, a book with no manuscript)."""
    b=piece['body'];link=(b.get('listing') or {}).get('links') or [{'url':b.get('url')}]
    raise ValueError(f"Listed only: the endpoint has the listing of {b['key']} ({b['title']}) and none of its words. Cite it as listed, at {link[0]['url']}; quote nothing from it.")
# A picture written into a body as its own bytes is left out of what is shown: it is not words.
INLINE=re.compile(r'''(data:[\w/+.-]+;\w+,)[A-Za-z0-9+/=]{200,}''')
def text(ref,unverified=False):
    """The whole piece in one request: the piece is its own text. A post's or a page's body is what Chris wrote, in
    the format it names (html or markdown); a document's is Markdown."""
    piece=piece_named(ref,unverified);b=piece['body']
    if b.get('listed_only'):listed_only(piece)
    body,inline=INLINE.subn(lambda m:m.group(1)+'…',b['body'])
    return {'piece':{**piece,'body':{k:v for k,v in b.items() if k!='body'}},'format':b.get('format') or 'markdown','body':body,**({'omitted':f'{inline} picture(s) written into the body as data'} if inline else {})}
def bounds(name,*keys):
    """What one call of a stdlib operation reads and returns, as its declaration's capability metadata states it."""
    try:offered=request(STDLIB+name)['metadata']['capabilities']
    except (KeyError,TypeError):offered={}
    for key in keys:
        if not isinstance(offered.get(key),int) or isinstance(offered.get(key),bool) or offered[key]<1:raise ValueError(f'The endpoint does not state {key} for stdlib/{name} (at {STDLIB}{name}), so the client cannot size its calls to it')
    return [offered[key] for key in keys]
def among(ids):return condition('compare',field=['id','id'],op='in',value=ids)
def named(listed):return listed['body'].get('name') or listed['body'].get('title')
# What a list shows of a piece: every field but its words and how the site lays it out.
SHOWN=['key','kind','subkind','title','published','section','summary','url','authors','topics','listing']
LISTED={'include':['/body/'+key for key in (*SHOWN,'listed_only','collection')]}
def shown(piece):
    """A piece as a list shows it."""
    b=piece['body']
    return {'piece':piece['id'],**{key:b.get(key) for key in SHOWN},'url':address(b.get('url')),'has_text':not b.get('listed_only')}
def pieces_on(listed):
    """The predicate for the pieces on a list, and the order the list is read in. A list says what exists and how many;
    its pieces are a query: a tag's by the forms the tag is written in, a collection's by the collection they name, a
    year's by their dates."""
    b=listed['body'];kind=listed['type']
    if kind=='corpus/tag':return [condition('contains-any',field=['body','tags'],values=b['forms'])],'published',b['count']
    if kind=='corpus/collection':return [compare('collection.id','eq',listed['id']['id'])],'key' if b['order']=='reading' else 'published',b['count']
    if kind=='corpus/year':return [compare('published','ge',b['year']),compare('published','lt',str(int(b['year'])+1))],'published',b['total']
    raise ValueError('This needs a list of pieces: a collection, a topic or a year, by the reference the endpoint gave')
def lists_of(piece):
    """The lists a piece is in: its topics', found by their slugs in one request, or else its collection. A
    piece under no topic and in no collection is in none."""
    slugs=[t['slug'] for t in piece['body'].get('topics') or []]
    if slugs:
        where=[{'kind':'is-type','type':{'type':'corpus/tag'},'match':'exact'},{'kind':'compare','field':['body','slug'],'op':'in','value':slugs}]
        found=request('/-/enumerate?'+urllib.parse.urlencode({'where':json.dumps(where),'limit':str(len(slugs))}))['items']
        if {l['body']['slug'] for l in found}!=set(slugs):raise ValueError('Incomplete topic lists: the endpoint did not return the list of every topic the piece names')
        return sorted(found,key=lambda l:slugs.index(l['body']['slug']))
    if piece['body'].get('collection'):return [follow(piece['body']['collection'])]
    return []
def beside(listed,piece,most):
    """The pieces nearest one piece on a list, nearest first on each side, as (piece, how many places away). A list read
    by date is asked for the pieces at or before the piece's day, newest first, and those at or after it, oldest first;
    one read in another order (a book's chapters) is short, and is read whole in that order."""
    of,order,count=pieces_on(listed);me=piece['id']['id'];where=lambda *more:{'kind':'all','of':[a_piece(),*of,*more]}
    if order!='published':
        whole=query(where(),sort=[{'field':['body',order]}],select=LISTED)['items'];ids=[r['id']['id'] for r in whole]
        if me not in ids:raise ValueError(f"Incomplete list: {listed['id']['id']} does not list {piece['body']['key']}, which names it")
        return [(r,abs(at-ids.index(me))) for at,r in enumerate(whole) if r['id']['id']!=me]
    day=piece['body'].get('published')
    # An undated piece has no place in an order of dates.
    if not day:return []
    out=[]
    for op,direction in (('le','desc'),('ge','asc')):
        page=call('query',{'where':where(compare('published',op,day)),'sort':[{'field':['body','published'],'direction':direction}],'select':LISTED,'limit':most+1})
        out+=[(r,at+1) for at,r in enumerate(r for r in page['items'] if r['id']['id']!=me)]
    return out
def found_like(piece,unverified):
    """The pieces one search for a piece's title and summary finds, best first, and what the endpoint said if it would
    not rank those words. A list says a piece is filed with another; the search says it is about the same thing."""
    offered=search_offer();mode=best_mode(offered['modes']);b=piece['body']
    asked={'text':' '.join(x for x in (b.get('title'),b.get('summary')) if x),'mode':mode,'select':{'include':['/body/piece']},'limit':min(HITS,most_hits(offered,mode))}
    if not unverified:asked['where']={'kind':'all','of':[compare('attribution.confidence','ne','unverified')]}
    try:hits=call('search',asked)
    except BdpHttpError as e:
        # Words so common the endpoint will not rank them: said in the answer, and the lists are gone by alone.
        if isinstance(e.result,dict) and e.result.get('code')=='limit-exceeded' and e.result.get('limit')=='search-work':
            return [],'The endpoint would not rank a search for this piece\'s title and summary ('+str(e.result.get('detail') or 'its words are too common')+'), so it is compared only with the pieces listed with it.'
        raise
    if not isinstance(hits,list):raise ValueError('The endpoint answered a search with something other than a list of hits')
    ids=[]
    for h in hits:
        other=piece_of(h)
        if other!=piece['id']['id'] and other not in ids:ids.append(other)
    return ids,None
def related(ref,limit,unverified=False):
    """The pieces most like one piece. Compared first are those a search for its title and summary finds, then those
    nearest it on its lists. The endpoint's similar ranks the pairs of a whole selection and returns the best of them,
    so the piece is sent with only as many others as leave room for every pair."""
    piece=piece_named(ref,unverified,BRIEF);me=piece['id']['id'];lists=lists_of(piece)
    pairs,=bounds('similar','maxLimit')
    n=int(((8*pairs+1)**.5-1)/2)
    if limit is not None and not 1<=limit<=n*RELATED:raise ValueError(f'--limit must be between 1 and {n*RELATED}: the piece is compared with at most that many others')
    slugs={l['body']['slug']:named(l) for l in lists if l['type']=='corpus/tag'};filed={l['id']['id']:named(l) for l in lists if l['type']!='corpus/tag'}
    near={};entry={}
    for listed in lists:
        for other,away in beside(listed,piece,n*RELATED):
            i=other['id']['id'];near[i]=min(near.get(i,away),away);entry[i]=other
    # The lists of the piece that another piece is on too, read from what that piece says of itself.
    def shared(other):
        b=entry[other]['body']
        return [name for slug,name in slugs.items() if slug in {t['slug'] for t in b.get('topics') or []}]+[name for i,name in filed.items() if (b.get('collection') or {}).get('id')==i]
    found,note=found_like(piece,unverified)
    # The search's best fill all but one of the calls, the lists' nearest the last, and what is left of the search
    # only the room the lists leave: a list of the piece's own is never crowded out by a search of common words.
    first=found[:n*(RELATED-1)]
    listed=sorted((other for other in near if other not in first),key=lambda other:(-len(shared(other)),near[other]))
    candidates=[*first,*listed[:n],*(other for other in found if other not in first and other not in listed[:n]),*listed[n:]]
    candidates=list(dict.fromkeys(candidates))
    if not candidates:raise ValueError(f"The endpoint lists {piece['body']['key']} under no topic and in no collection, and a search for its title and summary finds no other piece, so there are no pieces to compare it with")
    compared=candidates[:n*RELATED]
    score={}
    for start in range(0,len(compared),n):
        for pair in call('similar',{'type':FAMILY,'fields':[['body','title'],['body','summary'],['body','tags']],'where':among([me,*compared[start:start+n]]),'threshold':0,'limit':pairs}):
            a,b=pair['a']['id'],pair['b']['id']
            if me in (a,b) and pair['score']>0:score[b if a==me else a]=pair['score']
    best=sorted((other for other in compared if other in score),key=lambda other:-score[other])[:limit or 5]
    # A piece the search found and no list gave is read for what a list shows of it.
    unlisted=[other for other in best if other not in entry]
    if unlisted:
        read={r['id']['id']:r for r in query(among(unlisted),select=LISTED)['items']}
        if set(read)!=set(unlisted):raise ValueError('Incomplete answer: the endpoint did not return every piece its search found')
        entry.update(read)
    b=piece['body']
    return {'piece':{**{key:b.get(key) for key in ('key','title','published')},'url':address(b.get('url'))},'lists':[named(l) for l in lists],'found':len(found),'candidates':len(candidates),'compared':len(compared),
            'selection':'the best of the pieces a search for its title and summary finds, and of the pieces nearest it on its lists (a topic\'s by date, a book\'s by chapter) those that share most of its lists; ranked by the endpoint\'s word similarity of title, summary and tags. Not every piece on the subject: search for that.',
            **({'note':note} if note else {}),
            'items':[{**shown(entry[other]),'match':{'score':score[other],'shared':shared(other)}} for other in best]}
def around(ref,depth,unverified=False):
    """The passages before and after one passage (a search hit) in its piece: the passages of that piece whose numbers
    are within `depth` of the hit's, in one indexed read."""
    if not 1<=depth<=AROUND:raise ValueError(f'--depth must be between 1 and {AROUND}: for more of a piece, read its context or its text')
    root=follow(ref)
    if root['type']!=PASSAGE:raise ValueError('Around requires a passage: a search hit, by the id the search gave')
    if root['body'].get('attribution',{}).get('confidence')=='unverified' and not unverified:raise ValueError('Unverified transcript: use --unverified only to examine the transcript as an artifact, never as verified personal testimony.')
    at=root['body']['ordinal']
    passages=passages_of(root['body']['piece']['id'],list(range(max(0,at-depth),at+depth+1)))
    ordinals=[r['body']['ordinal'] for r in passages]
    if at not in ordinals or ordinals!=list(range(ordinals[0],ordinals[0]+len(ordinals))) or ordinals[0]!=max(0,at-depth) or {r['body']['key'] for r in passages}!={root['body']['key']}:raise ValueError('Incomplete passages around the hit')
    return {'passage':root['id']['id'],'key':root['body']['key'],'passages':passages}
def check(ref):
    """A list's pieces held to the endpoint's lint rules, and those with the same title and date found. Both operations
    read a bounded selection whole, so the list goes in parts: each lint call few enough to return every finding, and
    every two halves of what a duplicates call compares together, so that any two pieces meet in some call."""
    listed=follow(ref);of,order,count=pieces_on(listed)
    pieces=query({'kind':'all','of':[a_piece(),*of]},sort=[{'field':['body',order]}],select={'include':['/body/key','/body/title','/body/published','/body/url']})['items']
    if len(pieces)!=count:raise ValueError(f"Incomplete list: {listed['id']['id']} says it has {count} pieces and the query for them returned {len(pieces)}")
    ids=[r['id']['id'] for r in pieces];entry={r['id']['id']:r['body'] for r in pieces}
    read,findings_most=bounds('lint','maxResources','maxLimit');compared,=bounds('duplicates','maxResources')
    per=min(read,findings_most);parts=[ids[i:i+per] for i in range(0,len(ids),per)]
    half=max(1,compared//2);halves=[ids[i:i+half] for i in range(0,len(ids),half)]
    together=[halves[a]+halves[b] for a in range(len(halves)) for b in range(a+1,len(halves))] or halves
    if len(parts)+len(together)>CHECKS:raise ValueError(f'Too long to check whole: {len(ids)} pieces need {len(parts)+len(together)} calls, and one check makes at most {CHECKS}. Check its parts: one year, one work or one topic.')
    brief=lambda i:{**{key:entry[i].get(key) for key in ('key','title','published')},'url':address(entry[i].get('url'))}
    findings=[{**brief(f['resource']['id']),'findings':f['findings']} for part in parts for f in call('lint',{'where':among(part),'limit':per})]
    group={}
    for selection in together:
        for found in call('duplicates',{'type':FAMILY,'fields':[['body','title'],['body','published']],'where':among(selection)}):
            members=set().union(*[group.get(m['id'],{m['id']}) for m in found['members']])
            for m in members:group[m]=members
    groups=[]
    for i in ids:
        if i in group and group[i] not in groups:groups.append(group[i])
    return {'list':listed['id']['id'],'title':named(listed) or listed['body'].get('year'),'pieces':len(ids),'calls':len(parts)+len(together),
            'checked':'each piece against the endpoint\'s lint rules; pieces of this list with the same title and date. Their passages are not linted here.',
            'findings':findings,'duplicates':[[brief(i) for i in ids if i in members] for members in groups]}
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
    s=subs.add_parser('search');s.add_argument('terms',nargs='+');s.add_argument('--pieces','--sources',dest='pieces',action='store_true',help='One entry a piece, the piece itself without its body');s.add_argument('--within',metavar='KEY',help='Search one piece only, by its key');s.add_argument('--kind',help='One of the kinds the endpoint\'s archive lists');s.add_argument('--voice',choices=['chris','coauthored','conversation']);s.add_argument('--since');s.add_argument('--until');s.add_argument('--fiction',action='store_true');s.add_argument('--unverified',action='store_true')
    s.add_argument('--limit',type=int,help='Show at most this many: no more than the endpoint returns for the mode')
    s.add_argument('--recent',action='store_true',help='Everything the words match, newest first, in the order the endpoint gives')
    s.add_argument('--mode',choices=MODES,help='Ask for this search mode instead of the best one the endpoint offers')
    c=subs.add_parser('context',help='A piece and its passages in order');c.add_argument('reference');c.add_argument('--unverified',action='store_true')
    t=subs.add_parser('text',help='Read one whole piece in a single request');t.add_argument('reference');t.add_argument('--unverified',action='store_true')
    g=subs.add_parser('get');g.add_argument('path',nargs='?',default='/')
    r=subs.add_parser('related',help='The pieces most like one piece, among those a search for it finds and those nearest it on its lists');r.add_argument('reference');r.add_argument('--limit',type=int,help='Show at most this many (5 unless said)');r.add_argument('--unverified',action='store_true')
    n=subs.add_parser('around',help='The passages before and after a search hit, in its piece');n.add_argument('reference');n.add_argument('--depth',type=int,default=1,help='How many passages each way (1 unless said)');n.add_argument('--unverified',action='store_true')
    k=subs.add_parser('check',help='Hold the pieces of one list (a collection, a topic or a year) to the endpoint\'s lint rules and find those with the same title and date');k.add_argument('reference')
    v=subs.add_parser('verify',help='Check a draft supplied on stdin for demonstrated grounding failures and an optional length bound')
    v.add_argument('--max-words',type=int,help='Flag a draft that exceeds the requested conversational word budget')
    a=p.parse_args()
    if a.command=='verify':
        draft=sys.stdin.read();flags=review_draft(draft);words=len(draft.split())
        if a.max_words is not None:
            if a.max_words<1:p.error('--max-words must be positive')
            if words>a.max_words:flags.append('over-word-budget')
        print(json.dumps({'words':words,'max_words':a.max_words,'requires_revision':flags,'scope':'Deterministic length and narrow wording checks; not factual or voice certification.','action':'Shorten an over-budget reply to the current turn. Keep historical views dated and state unknown facts without claims about never publishing them.' if flags else 'Check each claim, speaker and date against the retrieved passages.'}));return
    result=search(a) if a.command=='search' else context(a.reference,a.unverified) if a.command=='context' else text(a.reference,a.unverified) if a.command=='text' else related(a.reference,a.limit,a.unverified) if a.command=='related' else around(a.reference,a.depth,a.unverified) if a.command=='around' else check(a.reference) if a.command=='check' else request(a.path)
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':
    try:main()
    except (RuntimeError,ValueError,OSError) as e:print(str(e),file=sys.stderr);sys.exit(1)
    except (KeyError,IndexError,TypeError) as e:print(f'Unexpected BDP representation: {type(e).__name__}: {e}',file=sys.stderr);sys.exit(1)
