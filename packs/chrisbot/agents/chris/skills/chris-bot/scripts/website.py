#!/usr/bin/env python3
"""Read and write sellsbrothers.com through its BDP endpoint.

Reads are the website's views, read anonymously: home, topic, feed, on-this-day, pages, and any post, page or
file (read). Writes sign in: draft, publish, unpublish, edit, restore, delete and upload a picture; history, a
pinned revision and drafts are read signed in. The write credential, a Cloudflare Access service token, is read
from OpenBao for each run (or from CHRIS_BOT_BDP_AUTH) and held in memory only. See references/site.md.
"""
import argparse,datetime,difflib,hashlib,html.parser,json,os,re,subprocess,sys,urllib.error,urllib.parse,urllib.request,uuid,zoneinfo
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bdp

BASE=bdp.BASE
POST,PAGE,ASSET='chris-bot/post','chris-bot/page','chris-bot/asset'
# The site's own numbers (lib/listing.mjs): posts on a page of the home and topic listings, and in the feed.
PER_PAGE,FEED=8,31
# The two authored pages the website reads On this day's books, podcasts and videos from (lib/timeline-pages.mjs).
TIMELINE=['writing.html','podcasts-and-videos.html']
# What a list needs of a post or page: the website's own projection (web/worker/endpoint.js postFields), and draft.
LISTED=['/body/url','/body/date','/body/legacyOrder','/body/tags','/body/title','/body/redirectTo','/body/draft']
# The fields the website's renderer needs of a post (web/renderer/render.mjs), checked before every write.
REQUIRED=['title','date','url','disqus','tags']
SITE_ZONE=zoneinfo.ZoneInfo('America/Los_Angeles')
# Where the writer's service token is in OpenBao: secrets/<prefix>/<path>, fields client_id and client_secret.
WRITER=os.environ.get('CHRIS_BOT_BDP_WRITER','home-lab/chris-bot/bdp-writer')
OBO=os.environ.get('CHRIS_BOT_OBO_KV') or os.path.expanduser('~/.claude/skills/home-lab/scripts/obo_kv.py')
MEDIA_TYPES={'png':'image/png','jpg':'image/jpeg','jpeg':'image/jpeg','gif':'image/gif','webp':'image/webp','svg':'image/svg+xml','pdf':'application/pdf'}

class Conflict(Exception):
    """A write refused 412: the resource changed since the revision the edit was based on."""

# ---- the credential ----------------------------------------------------------------------------------------------
_signed=None
def header_lines(text):
    headers={}
    for i,line in enumerate(text.splitlines()):
        if not line.strip():continue
        name,sep,value=line.partition(':')
        if not sep or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+",name.strip()) or not value.strip():raise ValueError(f'Credential line {i+1} is not a `Name: value` header')
        headers[name.strip()]=value.strip()
    if not headers:raise ValueError('The credential provider gave no header')
    return headers
def run_quiet(args,what):
    """A credential step: its stdout, kept in memory. Its error is reported without anything it printed to stdout."""
    try:r=subprocess.run(args,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=120)
    except OSError as e:raise ValueError(f'{what} could not start: {e.strerror}') from None
    if r.returncode:raise ValueError(f'{what} exited {r.returncode}: {r.stderr.strip()[-400:]}')
    return r.stdout
def from_openbao():
    """The writer's service token, read from OpenBao through the home-lab client for this run alone."""
    if not os.path.isfile(OBO):raise ValueError(f'No write credential: CHRIS_BOT_BDP_AUTH is not set and the OpenBao client ({OBO}) is not here. Writing is for the site\'s author, signed in; reads need no credential.')
    prefix,_,path=WRITER.rpartition('/')
    task=run_quiet([sys.executable,OBO,'open','--prefix',prefix],'Opening OpenBao').strip().splitlines()[-1]
    try:
        # Each value comes back on a pipe, never as an argument, and is held only in this process.
        cid=run_quiet([sys.executable,OBO,'get','--task',task,path,'client_id'],'Reading the service token\'s client id').strip()
        secret=run_quiet([sys.executable,OBO,'get','--task',task,path,'client_secret'],'Reading the service token\'s secret').strip()
    finally:run_quiet([sys.executable,OBO,'close','--task',task],'Closing the OpenBao task')
    if not cid or not secret:raise ValueError(f'OpenBao secrets/{WRITER} lacks client_id or client_secret')
    return {'CF-Access-Client-Id':cid,'CF-Access-Client-Secret':secret}
def credential():
    """The writer's headers, resolved once a run. CHRIS_BOT_BDP_AUTH is env:NAME or cmd:COMMAND printing header lines."""
    global _signed
    if _signed is None:
        spec=os.environ.get('CHRIS_BOT_BDP_AUTH')
        if not spec:_signed=from_openbao()
        elif spec.startswith('env:'):
            if not os.environ.get(spec[4:]):raise ValueError(f'Credential variable {spec[4:]} is not set')
            _signed=header_lines(os.environ[spec[4:]])
        elif spec.startswith('cmd:'):_signed=header_lines(run_quiet(['/bin/sh','-c',spec[4:]],'The credential command'))
        else:raise ValueError('CHRIS_BOT_BDP_AUTH is env:NAME or cmd:COMMAND')
    return _signed

# ---- the wire ----------------------------------------------------------------------------------------------------
def address(ident):return '/'+'/'.join(urllib.parse.quote(part,safe='') for part in ident.split('/'))
def send(method,path,body=None,*,signed=False,headers=None,raw=None,accept='application/json',expect=(200,)):
    """One request. Returns (status, headers, decoded JSON or text). A status outside `expect` raises BdpHttpError;
    a read that fails at the gateway is tried again. Request headers are never logged."""
    target=urllib.parse.urljoin(BASE+'/',path.lstrip('/'))
    if urllib.parse.urlsplit(target).netloc!=urllib.parse.urlsplit(BASE).netloc:raise ValueError('Cross-origin BDP request refused')
    sent={'Accept':accept,'User-Agent':'',**(headers or {})}
    data=raw
    if body is not None:data=json.dumps(body).encode();sent.setdefault('Content-Type','application/json')
    if signed:sent.update(credential())
    for attempt in range(3 if method=='GET' else 1):
        req=urllib.request.Request(target,data=data,headers=sent,method=method)
        try:
            with urllib.request.urlopen(req,timeout=120) as r:status,got,text=r.status,r.headers,r.read().decode()
        except urllib.error.HTTPError as e:status,got,text=e.code,e.headers,e.read().decode()
        try:value=json.loads(text) if text and 'json' in (got.get('Content-Type') or '') and 'jsonl' not in (got.get('Content-Type') or '') else text
        except json.JSONDecodeError:value=text
        log=os.environ.get('CHRIS_BOT_HTTP_LOG')
        if log:
            with open(log,'a') as f:f.write(json.dumps({'url':target,'method':method,'signed':signed,'request':body,'status':status,'response':value if isinstance(value,dict) else str(value)[:400],'attempt':attempt+1})+'\n')
        retry=isinstance(value,dict) and value.get('retry') in ('never','after-state-change')
        if status in (502,503,504) and not retry and attempt<2:continue
        break
    if status not in expect:raise bdp.BdpHttpError(status,value if isinstance(value,dict) else {'detail':str(value)[:400]},got.get('Retry-After'))
    return status,got,value

def resource(ident,*,signed=False,revision=None):
    """A post, page or file by its id or published address, as the endpoint gives it."""
    path=address(ident)+(f'?revision={urllib.parse.quote(str(revision))}' if revision is not None else '')
    try:return send('GET',path,signed=signed)[2]
    except bdp.BdpHttpError as e:
        if e.status==404:raise ValueError(f'{ident}: not found'+('' if signed else ' (a draft is read with --signed-in)')) from None
        if e.status==410:raise ValueError(f'{ident}: deleted') from None
        raise
def exported(kind,*,signed=False):
    """Every current resource of a type, projected to what a list needs, in one export read whole."""
    q=urllib.parse.urlencode({'where':json.dumps([{'kind':'is-type','type':kind,'match':'exact'}]),'select':json.dumps({'include':LISTED})})
    text=send('GET','/-/export?'+q,signed=signed,accept='application/jsonl')[2]
    lines=[json.loads(l) for l in text.splitlines() if l.strip()]
    if not lines or lines[0].get('kind')!='export-begin' or lines[-1].get('kind')!='export-end':raise ValueError(f'The export of {kind} did not arrive whole')
    records=lines[1:-1]
    if lines[-1].get('count')!=len(records):raise ValueError(f'The export of {kind} counted {lines[-1].get("count")} and carried {len(records)}')
    # A deleted resource stays in an export as its id alone.
    return [r for r in records if r.get('body')]

# ---- the website's views -------------------------------------------------------------------------------------------
def moment(value):
    """A post's date as the website orders it (JavaScript's Date): a bare day is UTC, a time without an offset local."""
    when=datetime.datetime.fromisoformat(value.replace('Z','+00:00'))
    if when.tzinfo is None:when=when.replace(tzinfo=datetime.timezone.utc) if len(value)==10 else when.astimezone()
    return when.timestamp()
def listed(r):
    b=r['body'];return {'id':r['id']['id'],'rev':r['id'].get('rev'),'title':b.get('title'),'url':b.get('url'),'date':b.get('date'),'tags':b.get('tags') or []}
def blog(posts):
    """The posts the website lists, newest first: published, with an address, not retired (lib/list-views.mjs)."""
    shown=[p for p in posts if p['type']==POST and p['body'].get('url') and not p['body'].get('draft') and not p['body'].get('redirectTo')]
    lo=lambda p:p['body'].get('legacyOrder');path=lambda p:'./content/'+p['id']['id']
    return sorted(shown,key=lambda p:(-moment(p['body']['date']),lo(p) if lo(p) is not None else -1,path(p).casefold(),path(p)))
def topic_slug(name):return re.sub(r'^-+|-+$','',re.sub(r'[^\w—-]+','-',name.lower()))
def paged(items,page,where):
    pages=max(1,-(-len(items)//PER_PAGE))
    if not 1<=page<=pages:raise ValueError(f'{where} has {pages} page(s); there is no page {page}')
    return pages,items[(page-1)*PER_PAGE:page*PER_PAGE]
def home(page):
    posts=blog(exported(POST));pages,shown=paged(posts,page,'The home listing')
    return {'view':'home','address':'/' if page==1 else f'/page/{page}','page':page,'pages':pages,'posts':len(posts),'items':[listed(p) for p in shown]}
def topic(name,page):
    slug=topic_slug(name.removeprefix('/tagged/'))
    posts=[p for p in blog(exported(POST)) if slug in {topic_slug(t) for t in p['body'].get('tags') or []}]
    pages,shown=paged(posts,page,f'Topic {slug}')
    return {'view':'topic','topic':slug,'address':f'/tagged/{slug}'+('' if page==1 else f'/page/{page}'),'page':page,'pages':pages,'posts':len(posts),'items':[listed(p) for p in shown]}
def feed():return {'view':'feed','address':'/feed.rss','items':[listed(p) for p in blog(exported(POST))[:FEED]]}
def pages():
    found=[r for r in exported(PAGE) if r['body'].get('url') and not r['body'].get('draft')]
    return {'view':'pages','items':sorted([listed(r) for r in found],key=lambda r:r['url'])}

class Tree(html.parser.HTMLParser):
    """A small element tree, enough to read the timeline pages' entries as the website does (lib/timeline-items.mjs)."""
    VOID={'area','base','br','col','embed','hr','img','input','link','meta','source','track','wbr'}
    def __init__(self):
        super().__init__(convert_charrefs=True);self.root={'tag':None,'attrs':{},'children':[]};self.stack=[self.root]
    def handle_starttag(self,tag,attrs):
        node={'tag':tag,'attrs':dict(attrs),'children':[]};self.stack[-1]['children'].append(node)
        if tag not in self.VOID:self.stack.append(node)
    def handle_endtag(self,tag):
        for i in range(len(self.stack)-1,0,-1):
            if self.stack[i]['tag']==tag:del self.stack[i:];break
    def handle_data(self,data):self.stack[-1]['children'].append(data)
def classes(n):return (n['attrs'].get('class') or '').split()
def elements(n):return [c for c in n['children'] if isinstance(c,dict)]
def descendants(n):
    for c in elements(n):yield c;yield from descendants(c)
def text_of(n):return ''.join(c if isinstance(c,str) else text_of(c) for c in n['children'])
TIMELINE_KIND={'book':'Book','article':'Article','podcast':'Podcast','video':'Video','talk':'Talk','interview':'Interview','webcast':'Webcast'}
TIMELINE_ACTION={'book':'See the book','article':'Read the article','podcast':'Listen to the episode','video':'Watch the video','talk':'Watch the talk','interview':'Check out the interview','webcast':'Check out the webcast'}
def timeline_items(markup):
    tree=Tree();tree.feed(markup);tree.close();items=[]
    for ul in (n for n in descendants(tree.root) if n['tag']=='ul' and 'books' in classes(n)):
        for li in (n for n in elements(ul) if n['tag']=='li' and 'book-year' not in classes(n)):
            meta=next((n for n in descendants(li) if 'book-meta' in classes(n)),None)
            time=next((n for n in descendants(meta) if n['tag']=='time'),None) if meta else None
            date=(time or {'attrs':{}})['attrs'].get('datetime') or ''
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',date):continue
            c=classes(li);kind='book' if 'book' in c else 'article' if 'article' in c else next((m.group(1) for m in map(lambda x:re.match(r'talk-(\w+)',x),c) if m),None)
            title=next((n for n in descendants(li) if 'book-title' in classes(n)),None)
            note=' '.join(text_of(n) for n in descendants(li) if 'book-note' in classes(n))
            items.append({'date':date,'year':int(date[:4]),'title':text_of(title).strip() if title else '','url':title['attrs'].get('href') if title else None,
                          'kind':TIMELINE_KIND.get(kind,''),'excerpt':re.sub(r'\s+',' ',note).strip(),'action':TIMELINE_ACTION.get(kind,'Check it out')})
    return items
def on_this_day(day):
    if not re.fullmatch(r'\d{2}-\d{2}',day):raise ValueError('A day is MM-DD, such as 12-05')
    posts=[p for p in blog(exported(POST)) if str(p['body']['date'])[5:10]==day]
    items=[]
    for ident in TIMELINE:
        try:page=resource(ident)
        except ValueError:continue  # a site without the page has fewer anniversaries, as the website has
        items+=[{k:i[k] for k in ('year','title','url','excerpt','kind','action')} for i in timeline_items(page['body']['body']) if i['date'][5:10]==day]
    return {'view':'on-this-day','day':day,'posts':[{**listed(p),'year':int(str(p['body']['date'])[:4])} for p in posts],'items':items}
def read(ref,signed,revision):
    """A post, page or file by its id, its published address, or its address on sellsbrothers.com."""
    if ref.startswith(('http://','https://')):
        parts=urllib.parse.urlsplit(ref)
        if parts.netloc not in ('sellsbrothers.com','www.sellsbrothers.com'):raise ValueError('An address is on sellsbrothers.com, or an id of the endpoint')
        ref=parts.path
    r=resource(urllib.parse.unquote(ref.lstrip('/')),signed=signed,revision=revision)
    return {'id':r['id']['id'],'rev':r['id'].get('rev'),'type':r['type'],'body':r['body']}
def drafts():
    found=[r for kind in (POST,PAGE) for r in exported(kind,signed=True) if r['body'].get('draft')]
    return {'view':'drafts','items':[{**listed(r),'type':r['type']} for r in found]}

# ---- history -----------------------------------------------------------------------------------------------------
def history(ident,signed):
    revisions=[];after=None
    for _ in range(bdp.PAGES):
        q={'limit':'100',**({'after':after} if after else {})}
        try:page=send('GET',address(ident)+'/-/revisions?'+urllib.parse.urlencode(q),signed=signed)[2]
        except bdp.BdpHttpError as e:
            if e.status==404:raise ValueError(f'{ident}: not found'+('' if signed else ' (a draft\'s history is read with --signed-in)')) from None
            raise
        for r in page['items']:
            p=r.get('provenance') or {};b=r.get('body')
            revisions.append({'rev':r['id']['rev'],'committedAt':p.get('committedAt'),'by':[x.get('id') for x in p.get('principals') or []],'inception':p.get('inception'),
                              **({'message':p['message']} if p.get('message') else {}),'deleted':not b,**({'draft':bool(b.get('draft')),'title':b.get('title'),'url':b.get('url')} if b else {})})
        if page.get('head') or not page.get('cursor'):return {'id':ident,'revisions':revisions}
        after=page['cursor']
    raise ValueError(f'{ident} has more than {bdp.PAGES*100} revisions; history stopped rather than report part of it')

# ---- writes ------------------------------------------------------------------------------------------------------
def provenance(message):return {'BDP-Provenance':json.dumps({'message':message})} if message else {}
def check_post(body,kind=POST):
    """Refuses, before anything is sent, a post the website's renderer could not render."""
    if kind!=POST:return
    missing=[f for f in REQUIRED if f not in body or body[f] in (None,'')]
    if missing:raise ValueError('A post needs '+', '.join(missing)+': the website renders none without them. Nothing was written.')
    if not isinstance(body['tags'],list) or not all(isinstance(t,str) for t in body['tags']):raise ValueError('tags is a list of strings (it may be empty). Nothing was written.')
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}',body['date']):raise ValueError(f'date is a timestamp with its offset, such as 2026-12-05T10:00:00-08:00, not {body["date"]!r}. Nothing was written.')
    if not re.fullmatch(r'/[^\s?#]+',body['url']):raise ValueError(f'url is the published address, such as /a-new-post, not {body["url"]!r}. Nothing was written.')
def now():return datetime.datetime.now(SITE_ZONE).replace(microsecond=0).isoformat()
def slug_of(title):
    slug=re.sub(r'^-+|-+$','',re.sub(r'[^a-z0-9]+','-',title.lower()))
    if not slug:raise ValueError('The title gives no address; name one with --slug')
    return slug
def body_text(path):
    text=sys.stdin.read() if path=='-' else Path(path).read_text()
    if not text.strip():raise ValueError('The post\'s text is empty. Nothing was written.')
    return text
def written(r,**more):return {'id':r['id'],'rev':r['rev'],**more}
def guarded(method,ident,rev,base,*,body=None,raw=None,headers=None,expect=(200,)):
    """A write conditional on `rev`. A 412 is reported with what changed since `base`, and never tried again."""
    try:return send(method,address(ident),body,signed=True,raw=raw,headers={'If-Match':f'"{rev}"',**(headers or {})},expect=expect)[2]
    except bdp.BdpHttpError as e:
        if e.status!=412:raise
        raise Conflict(conflict_report(ident,rev,base)) from None
def conflict_report(ident,rev,base):
    try:current=resource(ident,signed=True)
    except ValueError as e:return f'Refused (412): {ident} changed since revision {rev}: {e}. Nothing was written; nothing was tried again.'
    lines=[f'Refused (412): {ident} changed since revision {rev}; it is now at revision {current["id"]["rev"]}. Nothing was written, and nothing was tried again.',
           'Show the author what changed, then edit again from the current revision if they still want to:']
    old,new=base['body'],current['body']
    for f in sorted(set(old)|set(new)):
        if f=='body' or old.get(f)==new.get(f):continue
        lines.append(f'  {f}: {json.dumps(old.get(f),ensure_ascii=False)} -> {json.dumps(new.get(f),ensure_ascii=False)}')
    if old.get('body')!=new.get('body'):
        lines.append('  text:');lines+=['    '+l.rstrip('\n') for l in difflib.unified_diff((old.get('body') or '').splitlines(True),(new.get('body') or '').splitlines(True),f'revision {rev}',f'revision {current["id"]["rev"]}',n=1)]
    return '\n'.join(lines)
def at(ident,rev):
    """The revision an edit is based on: the one named, or the current one."""
    return resource(ident,signed=True,revision=rev) if rev else resource(ident,signed=True)

def draft(a):
    date=a.date or now();slug=a.slug or slug_of(a.title);text=body_text(a.body_file)
    if not re.match(r'\s*#\s',text) and a.format=='markdown':raise ValueError('The text starts with its H1 (# The title), as every post on the site does. Nothing was written.')
    ident=f'{date[:4]}/{slug}.md'
    body={'title':a.title,'date':date,'url':'/'+slug,'disqus':'entry_'+uuid.uuid4().hex,'tags':a.tag or [],'draft':True,'format':a.format,'body':text,**({'description':a.description} if a.description else {})}
    check_post(body)
    try:r=send('POST','/-/create',{'requestedId':{'kind':'exact','value':ident},'type':POST,'body':body},signed=True,headers={'Idempotency-Key':uuid.uuid4().hex,**provenance(a.message)},expect=(200,201))[2]
    except bdp.BdpHttpError as e:
        if e.status==409:raise ValueError(f'{ident} is taken: choose another --slug. Nothing was written.') from None
        raise
    return written(r,url=body['url'],disqus=body['disqus'],date=date,draft=True)
def patch(ident,base,ops,message):
    r=guarded('PATCH',ident,base['id']['rev'],base,body=None,raw=json.dumps(ops).encode(),headers={'Content-Type':'application/json-patch+json',**provenance(message)})
    return r
def publish(a):
    base=at(a.id,a.rev);b=dict(base['body'])
    if base['type'] not in (POST,PAGE):raise ValueError(f'{a.id} is a {base["type"]}, not a post or page')
    if not b.get('draft'):raise ValueError(f'{a.id} is already published' if not Path(a.id).name.startswith('[') else f'{a.id} is a draft by its file name, which cannot change')
    b.pop('draft')
    ops=[{'op':'remove','path':'/body/draft'}]
    if a.now:b['date']=now();ops.append({'op':'add','path':'/body/date','value':b['date']})
    check_post(b,base['type'])
    r=patch(a.id,base,ops,a.message)
    return written(r,url=b.get('url'),draft=False,date=b.get('date'))
def unpublish(a):
    base=at(a.id,a.rev)
    if base['body'].get('draft'):raise ValueError(f'{a.id} is already a draft')
    r=patch(a.id,base,[{'op':'add','path':'/body/draft','value':True}],a.message)
    return written(r,url=base['body'].get('url'),draft=True)
def edit(a):
    base=resource(a.id,signed=True,revision=a.rev);b=dict(base['body']);ops=[]
    def put(field,value):
        if value is None:
            if field in b:b.pop(field);ops.append({'op':'remove','path':'/body/'+field})
        elif b.get(field)!=value:b[field]=value;ops.append({'op':'add','path':'/body/'+field,'value':value})
    for field in ('title','date','url','description'):
        if getattr(a,field) is not None:put(field,getattr(a,field))
    if a.tag is not None or a.no_tags:put('tags',[] if a.no_tags else a.tag)
    if a.body_file:put('body',body_text(a.body_file))
    elif a.title is not None and b.get('format','markdown')=='markdown':
        # Readers see the text's H1 (the site keeps it in the text): a new title retitles the H1 that was the old one.
        text=base['body'].get('body') or '';old=base['body'].get('title')
        heading=re.match(r'(\s*#[ \t]+)(.*?)([ \t]*\n)',text)
        if heading and heading.group(2)==old:put('body',heading.group(1)+a.title+heading.group(3)+text[heading.end():])
    for item in a.set or []:
        field,sep,value=item.partition('=')
        if not sep or field in ('body','draft'):raise ValueError(f'--set is FIELD=JSON for another field (not body or draft): {item!r}')
        try:put(field,None if value=='' else json.loads(value))
        except json.JSONDecodeError:raise ValueError(f'--set {field}: the value is JSON (a string is quoted: {field}=\'"text"\')') from None
    if not ops:raise ValueError('Nothing to change: name a field, --tag or --body-file')
    check_post(b,base['type'])
    r=patch(a.id,base,ops,a.message)
    return written(r,changed=[o['path'][len('/body/'):] for o in ops])
def restore(a):
    old=resource(a.id,signed=True,revision=a.revision);base=at(a.id,a.rev)
    check_post(old['body'],old['type'])
    r=guarded('PUT',a.id,base['id']['rev'],base,body={'type':old['type'],'body':old['body']},headers=provenance(a.message or f'Restored revision {a.revision}'))
    return written(r,restored=str(a.revision))
def delete(a):
    base=resource(a.id,signed=True,revision=a.rev)
    r=guarded('DELETE',a.id,a.rev,base,headers=provenance(a.message))
    return {'id':a.id,'rev':r.get('rev') if isinstance(r,dict) else None,'deleted':True}
def upload(a):
    post=resource(a.post,signed=True)
    if post['type'] not in (POST,PAGE):raise ValueError(f'{a.post} is not a post or page')
    data=Path(a.file).read_bytes()
    name=a.name or Path(a.file).name;name=re.sub(r'[^a-z0-9._-]+','-',name.lower()).strip('-')
    ext=name.rpartition('.')[2]
    if ext not in MEDIA_TYPES:raise ValueError(f'{name}: a picture is one of '+', '.join(sorted(MEDIA_TYPES)))
    post_id=a.post;folder,_,file=post_id.rpartition('/');stem=file.rpartition('.')[0] or file
    ident=f'{folder}/_images/{stem}/{name}' if folder else f'_images/{stem}/{name}'
    sha=hashlib.sha256(data).hexdigest()
    send('PUT','/media/'+sha,raw=data,signed=True,headers={'Content-Type':MEDIA_TYPES[ext]},expect=(200,201))
    body={'path':ident,'url':'/'+ident,'mediaType':MEDIA_TYPES[ext],'size':len(data),'sha256':sha,'media':'/media/'+sha}
    try:send('POST','/-/create',{'requestedId':{'kind':'exact','value':ident},'type':ASSET,'body':body},signed=True,headers={'Idempotency-Key':uuid.uuid4().hex,**provenance(a.message)},expect=(200,201))
    except bdp.BdpHttpError as e:
        if e.status!=409:raise
        held=resource(ident,signed=True)
        if held['body'].get('sha256')!=sha:raise ValueError(f'{ident} already holds another file: choose another --name. The bytes are stored; no file resource was written.') from None
    return {'id':ident,'url':body['url'],'mediaType':body['mediaType'],'size':len(data),'sha256':sha,'markdown':f'![{a.alt or ""}]({body["url"]})'}

def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter);subs=p.add_subparsers(dest='command',required=True)
    s=subs.add_parser('home',help='The home listing: the posts, newest first, a page at a time');s.add_argument('--page',type=int,default=1)
    s=subs.add_parser('topic',help='A topic: the posts with a tag');s.add_argument('name');s.add_argument('--page',type=int,default=1)
    subs.add_parser('feed',help='The feed: the newest posts');subs.add_parser('pages',help='The site\'s pages')
    s=subs.add_parser('on-this-day',help='Posts, books and talks published on this day in earlier years');s.add_argument('day',help='MM-DD')
    s=subs.add_parser('read',help='A post, page or file by id or address');s.add_argument('ref');s.add_argument('--revision');s.add_argument('--signed-in',action='store_true')
    s=subs.add_parser('history',help='A post\'s revisions');s.add_argument('id');s.add_argument('--signed-in',action='store_true')
    subs.add_parser('drafts',help='The drafts (signed in)')
    s=subs.add_parser('draft',help='Write a new post as a draft');s.add_argument('--title',required=True);s.add_argument('--slug');s.add_argument('--date');s.add_argument('--tag',action='append')
    s.add_argument('--description');s.add_argument('--format',choices=['markdown','html'],default='markdown');s.add_argument('--body-file',required=True,help='The text, starting with its H1; - for stdin')
    for name,h in [('publish','Publish a draft'),('unpublish','Take a post back to a draft')]:
        s=subs.add_parser(name,help=h);s.add_argument('id');s.add_argument('--rev',help='The revision the author saw (default: the current one)')
        if name=='publish':s.add_argument('--now',action='store_true',help='Date the post now')
    s=subs.add_parser('edit',help='Change a post\'s fields or text');s.add_argument('id');s.add_argument('--rev',required=True,help='The revision the edit is based on')
    for f in ('title','date','url','description'):s.add_argument('--'+f)
    s.add_argument('--tag',action='append');s.add_argument('--no-tags',action='store_true');s.add_argument('--body-file');s.add_argument('--set',action='append',metavar='FIELD=JSON')
    s=subs.add_parser('restore',help='Make an earlier revision current again');s.add_argument('id');s.add_argument('--revision',required=True);s.add_argument('--rev')
    s=subs.add_parser('delete',help='Delete a post (its history is kept)');s.add_argument('id');s.add_argument('--rev',required=True)
    s=subs.add_parser('upload',help='Upload a picture for a post');s.add_argument('file');s.add_argument('--post',required=True);s.add_argument('--name');s.add_argument('--alt')
    for name in ('draft','publish','unpublish','edit','restore','delete','upload'):subs.choices[name].add_argument('--message',help='Why, recorded in the revision\'s provenance')
    a=p.parse_args()
    if getattr(a,'page',1)<1:p.error('--page starts at 1')
    c=a.command
    result=(home(a.page) if c=='home' else topic(a.name,a.page) if c=='topic' else feed() if c=='feed' else pages() if c=='pages' else on_this_day(a.day) if c=='on-this-day'
            else read(a.ref,a.signed_in,a.revision) if c=='read' else history(a.id,a.signed_in) if c=='history' else drafts() if c=='drafts'
            else {'draft':draft,'publish':publish,'unpublish':unpublish,'edit':edit,'restore':restore,'delete':delete,'upload':upload}[c](a))
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':
    try:main()
    except Conflict as e:print(str(e),file=sys.stderr);sys.exit(3)
    except (RuntimeError,ValueError,OSError) as e:print(str(e),file=sys.stderr);sys.exit(1)
    except (KeyError,IndexError,TypeError) as e:print(f'Unexpected BDP representation: {type(e).__name__}: {e}',file=sys.stderr);sys.exit(1)
