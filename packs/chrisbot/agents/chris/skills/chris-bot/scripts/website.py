#!/usr/bin/env python3
"""Read sellsbrothers.com through its BDP endpoint, as any reader does: anonymously.

The website's views: home, topic, feed, on-this-day, pages, and any post, page or file (read), and a post's public
history. This skill only reads; nothing here changes the site. See references/site.md.
"""
import argparse,datetime,html.parser,json,os,re,sys,urllib.error,urllib.parse,urllib.request
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bdp

BASE=bdp.BASE
POST_TYPE,PAGE_TYPE,ASSET_TYPE='chris-bot/post','chris-bot/page','chris-bot/asset'
# The site's own numbers (lib/listing.mjs): posts on a page of the home and topic listings, and in the feed.
PER_PAGE,FEED=8,31
# The two authored pages the website reads On this day's books, podcasts and videos from (lib/timeline-pages.mjs).
TIMELINE=['writing.html','podcasts-and-videos.html']
# What a list needs of a post or page: the website's own projection (web/worker/endpoint.js postFields), and draft.
LISTED=['/body/url','/body/date','/body/legacyOrder','/body/tags','/body/title','/body/redirectTo','/body/draft']

# ---- the wire ----------------------------------------------------------------------------------------------------
def address(ident):return '/'+'/'.join(urllib.parse.quote(part,safe='') for part in ident.split('/'))
def send(path,*,accept='application/json'):
    """One anonymous GET. Returns (status, headers, decoded JSON or text). A status but 200 raises BdpHttpError; a read
    that fails at the gateway is tried again."""
    target=urllib.parse.urljoin(BASE+'/',path.lstrip('/'))
    if urllib.parse.urlsplit(target).netloc!=urllib.parse.urlsplit(BASE).netloc:raise ValueError('Cross-origin BDP request refused')
    for attempt in range(3):
        req=urllib.request.Request(target,headers={'Accept':accept,'User-Agent':''},method='GET')
        try:
            with urllib.request.urlopen(req,timeout=120) as r:status,got,text=r.status,r.headers,r.read().decode()
        except urllib.error.HTTPError as e:status,got,text=e.code,e.headers,e.read().decode()
        try:value=json.loads(text) if text and 'json' in (got.get('Content-Type') or '') and 'jsonl' not in (got.get('Content-Type') or '') else text
        except json.JSONDecodeError:value=text
        log=os.environ.get('CHRIS_BOT_HTTP_LOG')
        if log:
            with open(log,'a') as f:f.write(json.dumps({'url':target,'method':'GET','status':status,'response':value if isinstance(value,dict) else str(value)[:400],'attempt':attempt+1})+'\n')
        retry=isinstance(value,dict) and value.get('retry') in ('never','after-state-change')
        if status in (502,503,504) and not retry and attempt<2:continue
        break
    if status!=200:raise bdp.BdpHttpError(status,value if isinstance(value,dict) else {'detail':str(value)[:400]},got.get('Retry-After'))
    return status,got,value

def resource(ident,*,revision=None):
    """A post, page or file by its id or published address, as a reader sees it."""
    path=address(ident)+(f'?revision={urllib.parse.quote(str(revision))}' if revision is not None else '')
    try:return send(path)[2]
    except bdp.BdpHttpError as e:
        if e.status==404:raise ValueError(f'{ident}: not found') from None
        if e.status==410:raise ValueError(f'{ident}: deleted') from None
        raise
def exported(kind):
    """Every current resource of a type, projected to what a list needs, in one export read whole."""
    q=urllib.parse.urlencode({'where':json.dumps([{'kind':'is-type','type':{'type':kind},'match':'exact'}]),'select':json.dumps({'include':LISTED})})
    text=send('/-/export?'+q,accept='application/jsonl')[2]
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
    shown=[p for p in posts if p['type']==POST_TYPE and p['body'].get('url') and not p['body'].get('draft') and not p['body'].get('redirectTo')]
    lo=lambda p:p['body'].get('legacyOrder');path=lambda p:'./content/'+p['id']['id']
    return sorted(shown,key=lambda p:(-moment(p['body']['date']),lo(p) if lo(p) is not None else -1,path(p).casefold(),path(p)))
def topic_slug(name):return re.sub(r'^-+|-+$','',re.sub(r'[^\w—-]+','-',name.lower()))
def paged(items,page,where):
    pages=max(1,-(-len(items)//PER_PAGE))
    if not 1<=page<=pages:raise ValueError(f'{where} has {pages} page(s); there is no page {page}')
    return pages,items[(page-1)*PER_PAGE:page*PER_PAGE]
def home(page):
    posts=blog(exported(POST_TYPE));pages,shown=paged(posts,page,'The home listing')
    return {'view':'home','address':'/' if page==1 else f'/page/{page}','page':page,'pages':pages,'posts':len(posts),'items':[listed(p) for p in shown]}
def topic(name,page):
    slug=topic_slug(name.removeprefix('/tagged/'))
    posts=[p for p in blog(exported(POST_TYPE)) if slug in {topic_slug(t) for t in p['body'].get('tags') or []}]
    pages,shown=paged(posts,page,f'Topic {slug}')
    return {'view':'topic','topic':slug,'address':f'/tagged/{slug}'+('' if page==1 else f'/page/{page}'),'page':page,'pages':pages,'posts':len(posts),'items':[listed(p) for p in shown]}
def feed():return {'view':'feed','address':'/feed.rss','items':[listed(p) for p in blog(exported(POST_TYPE))[:FEED]]}
def pages():
    found=[r for r in exported(PAGE_TYPE) if r['body'].get('url') and not r['body'].get('draft')]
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
    posts=[p for p in blog(exported(POST_TYPE)) if str(p['body']['date'])[5:10]==day]
    items=[]
    for ident in TIMELINE:
        try:page=resource(ident)
        except ValueError:continue  # a site without the page has fewer anniversaries, as the website has
        items+=[{k:i[k] for k in ('year','title','url','excerpt','kind','action')} for i in timeline_items(page['body']['body']) if i['date'][5:10]==day]
    return {'view':'on-this-day','day':day,'posts':[{**listed(p),'year':int(str(p['body']['date'])[:4])} for p in posts],'items':items}
def read(ref,revision):
    """A post, page or file by its id, its published address, or its address on sellsbrothers.com."""
    if ref.startswith(('http://','https://')):
        parts=urllib.parse.urlsplit(ref)
        if parts.netloc not in ('sellsbrothers.com','www.sellsbrothers.com'):raise ValueError('An address is on sellsbrothers.com, or an id of the endpoint')
        ref=parts.path
    r=resource(urllib.parse.unquote(ref.lstrip('/')),revision=revision)
    return {'id':r['id']['id'],'rev':r['id'].get('rev'),'type':r['type'],'body':r['body']}
# ---- history -----------------------------------------------------------------------------------------------------
def history(ident):
    """A post's public revisions, oldest first: what a reader may see of its history."""
    revisions=[];after=None
    for _ in range(bdp.PAGES):
        q={'limit':'100',**({'after':after} if after else {})}
        try:page=send(address(ident)+'/-/revisions?'+urllib.parse.urlencode(q))[2]
        except bdp.BdpHttpError as e:
            if e.status==404:raise ValueError(f'{ident}: not found') from None
            raise
        for r in page['items']:
            p=r.get('provenance') or {};b=r.get('body')
            revisions.append({'rev':r['id']['rev'],'committedAt':p.get('committedAt'),'by':[x.get('id') for x in p.get('principals') or []],'inception':p.get('inception'),
                              **({'message':p['message']} if p.get('message') else {}),'deleted':not b,**({'title':b.get('title'),'url':b.get('url')} if b else {})})
        if page.get('head') or not page.get('cursor'):return {'id':ident,'revisions':revisions}
        after=page['cursor']
    raise ValueError(f'{ident} has more than {bdp.PAGES*100} revisions; history stopped rather than report part of it')

def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter);subs=p.add_subparsers(dest='command',required=True)
    s=subs.add_parser('home',help='The home listing: the posts, newest first, a page at a time');s.add_argument('--page',type=int,default=1)
    s=subs.add_parser('topic',help='A topic: the posts with a tag');s.add_argument('name');s.add_argument('--page',type=int,default=1)
    subs.add_parser('feed',help='The feed: the newest posts');subs.add_parser('pages',help='The site\'s pages')
    s=subs.add_parser('on-this-day',help='Posts, books and talks published on this day in earlier years');s.add_argument('day',help='MM-DD')
    s=subs.add_parser('read',help='A post, page or file by id or address');s.add_argument('ref');s.add_argument('--revision')
    s=subs.add_parser('history',help='A post\'s public revisions');s.add_argument('id')
    a=p.parse_args()
    if getattr(a,'page',1)<1:p.error('--page starts at 1')
    c=a.command
    result=(home(a.page) if c=='home' else topic(a.name,a.page) if c=='topic' else feed() if c=='feed' else pages() if c=='pages' else on_this_day(a.day) if c=='on-this-day'
            else read(a.ref,a.revision) if c=='read' else history(a.id))
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':
    try:main()
    except (RuntimeError,ValueError,OSError) as e:print(str(e),file=sys.stderr);sys.exit(1)
    except (KeyError,IndexError,TypeError) as e:print(f'Unexpected BDP representation: {type(e).__name__}: {e}',file=sys.stderr);sys.exit(1)
