# BDP Core0.2.3 workflow

The skill uses the public Core 0.2.3 endpoint at
https://bdp.sellsbrothers.com/. No endpoint configuration is needed for
normal use.
`CHRIS_BOT_BDP_ORIGIN` can select an explicit candidate for testing. Reads need no
credential, and no inference lives in this endpoint; the caller's agent supplies
reasoning and voice. Reading the site's own views is [the site workflow](site.md).

## What the corpus holds

- **A piece** is one thing Chris wrote or said, whole, and it is held once: a
  post or a page of sellsbrothers.com (`corpus/post`, `corpus/page`), or a
  document (`corpus/document`: a book chapter, an article, a talk's transcript,
  a tweet). Its `body.body` is its words: a post's or a page's as Chris wrote
  them, in the `format` it names (`html` or `markdown`); a document's in
  Markdown. Beside what was written, every piece says what the corpus works out
  of it: its `key` (the name it goes by, such as `blog:2011/12706` or
  `book:wpf-2e/13-graphics`), `kind`, `published`, `summary`, `topics`,
  `attribution`, the `collection` it is filed in, and for a document its
  `subkind` and what Chris's own list says of it (`listing`).
- **A passage** (`corpus/passage`) is a place in a piece: its `piece` (a
  reference), its number there from 0 (`ordinal`), the heading it is under, its
  `range` in the piece's body (characters, end not included) and its `text`,
  the words at that place without markup. It repeats what a reader cites it
  by, from its piece: `key`, `title`, `url`, `published`, `kind`, `voice`,
  `speakers`, `genre` and `attribution`. Search finds passages.
- **A list** says what exists and how many, and holds no pieces: the `archive`
  (totals, kinds, years, collections, tags), a collection (a book, a
  publication, a year of posts), a year and a tag. The pieces on a list are a
  query: a collection's by `body.collection.id`, a year's by `body.published`,
  a tag's by `body.tags` holding any of the tag's `forms`.

There is no second copy of a piece: nothing to follow from a hit to an
“original”, and no relationship to walk. A passage names its piece, and a
piece's passages are the passages that name it.

## The client

Use the bundled Python client, keeping retrieval backstage:

```sh
python3 <skill-dir>/scripts/bdp.py search go_router --pieces
python3 <skill-dir>/scripts/bdp.py search 'developer relations' devrel evangelist
python3 <skill-dir>/scripts/bdp.py search 'what makes a bug report useful'
python3 <skill-dir>/scripts/bdp.py search telerik --within 'KEY_FROM_RESULTS'
python3 <skill-dir>/scripts/bdp.py context 'KEY_FROM_RESULTS'
python3 <skill-dir>/scripts/bdp.py text 'KEY_FROM_RESULTS'
python3 <skill-dir>/scripts/bdp.py around 'PASSAGE_ID_FROM_RESULTS'
python3 <skill-dir>/scripts/bdp.py related 'KEY_FROM_RESULTS'
python3 <skill-dir>/scripts/bdp.py check 'COLLECTION_TOPIC_OR_YEAR_REFERENCE'
```

A key is a hit's `body.key`. Where a command takes a key it also takes a
reference the endpoint gave (a passage's `body.piece`, a piece's `id`) or its
URL, which is followed as given; the client never makes an id up.

A search is one call to the endpoint's `stdlib/search`, which ranks passages on
the words of their title, heading and text. The terms together are one search
text: a name, a few words or a whole question. Words match whole, with stemming,
so search `evangelist`, not `evangel`. `go_router`, `go-router`, `GoRouter` and
`go router` find one another; `gorouter` finds only passages that spell it joined.
The client first reads the endpoint's search capabilities (the `metadata.capabilities`
of `/sys/packages/stdlib/search`):
the modes it offers, how many hits a search and each mode returns, where a reply
says whether there are more, and the orders it offers. It uses `hybrid` when
offered, otherwise `lexical`. The output's `mode` says which; `--mode` names one.
It never asks for more hits than the capabilities state for the mode (100, or
50 for `semantic`).

Items are in the endpoint's order, at most two passages per piece; `selection`
says so. Each is a passage with `match.score` and `match.snippet` added. A
snippet is cut from one paragraph of the passage, with each word the search
matched between `<mark>` and `</mark>`; one with no mark is how the passage
opens, found by its meaning or its title and not by its words. With
`--pieces` each is a piece instead, without its words (`text` reads those),
with its `tags`, `topics`, `summary` and `description`; `match.passage` names
its best passage and `match.hits` how many of its passages matched.
`--within KEY` searches one piece: the endpoint limits its index to that
piece's passages before it ranks, and every match is shown. `--recent` asks the
endpoint for everything the words match, newest first: a word search, which the
endpoint puts in date order itself and holds to no limit on how common the
words are. There is no total: `ranked` is how many hits
the endpoint returned, at most what it states for the mode, `--limit` shows up
to that many, and `more` says whether the endpoint has others beyond them, as
the reply's `metadata.more` says.

Use `--kind`, `--voice`, `--since` and `--until` when they help. A kind is one
the endpoint's archive lists (`get archive`, `shelves`); any other is refused
before anything is searched. Kind, voice, date, and the default exclusion of
fiction and unverified transcripts are applied inside the index, before
anything is ranked. Any other condition is applied to the best-ranked matches
only: when that leaves a short result
the output carries a `note`, and when it leaves nothing while more matches exist,
the command fails and says so. Neither is a miss: make the search text more
specific.
A search of only very common words (`the`, `using`, `how to`) is refused as
too broad before anything is ranked (400 `limit-exceeded`, `limit:
search-work`): the command fails with "Too broad, not a miss" and the
endpoint's advice. Search again with a more specific term from
the question; never report that nothing was found.
Search as much as needed; reuse acquired context; no fixed search budget applies.
A miss does not prove Chris never wrote about it.

## Read the evidence

A resource has a structured `id` (`scope`, `id`, `rev`), a type path, an
`authority` naming the package its type is declared in (`sys/types/corpus`,
pinned at the version of the types; the type's own declaration, a `beadtype`,
is at `sys/packages/corpus/` plus the type's name, with its parent in
`refines` and its `supertypes`), and a domain `body`. The scope is versioned:
what Chris wrote (a post, a page, a file, a document) keeps every revision,
and what the endpoint makes when asked (the lists and the passages) has
none: its `rev` says only whether it has changed, it is not read at a
revision, and a reference to one carries no `rev`.

Read a passage's `text`, `voice`, `speakers`, `genre` and `attribution`.
`voice`, `speakers` and `genre` are its piece's. `attribution` says how the
words are known to be whose (`method`), how sure that is (`confidence`),
and who said each stretch of the passage: `spans`, each `{start, end,
speaker, first_person_facts}` with UTF-16 offsets into `text`, together the
whole of it. A span's `speaker` is `Chris Sells`, a name the piece gives,
`quoted` (a quotation he set off or ran to eight words or more), `reader`,
`shared-byline` or `unattributed`. The passage's own `first_person_facts`
is true only when every span's is, so a passage that says false may still
hold spans of his that say true: use those words and no others. `voice` is
`chris`, `coauthored` or `conversation`. In a conversation each turn opens
with its speaker's name in bold (`**Chris Sells:**`); `speakers` says
whether those names are the publisher's (`labeled`) or worked out from the
text (`inferred`). A passage that opens in the middle of a turn has that
turn's speaker on its first span. First-person facts need a span that says
so; inferred labels, fiction and others' words cannot become Chris's
memories. `--unverified`
examines an artifact without upgrading attribution; `--fiction` includes
fiction for literary discussion.

`context` reads a piece without its body, then asks in one query for the
passages that name it (`body.piece.id`), in the order of their numbers, which
the endpoint holds an index for. It checks that they are numbered from 0
without a gap. Use it when it matters where in a piece something is said, and
who said it: talks, conversations and coauthored work.

`around` reads the passages before and after one passage, in its piece: the
hit a search returned, by its `id`. It is one query for that piece's passages
whose numbers are within one of the hit's, or `--depth` of it (20 at most;
`context` is the whole piece). Use it when a hit's own words are not enough
and the whole piece is more than the question needs.

`text` reads one whole piece in a single request: the piece is its own text.
The output is the piece without its body, the `format` of the body (`html` or
`markdown`) and the `body` itself, with its links and media where they occur.
An address that begins with `/` is on https://sellsbrothers.com. A picture
written into a body as its own bytes is left out, and `omitted` says so. A
passage's `range` is its place in the body as the endpoint holds it. Both
`context` and `text` refuse an unverified transcript without `--unverified`.
A piece's `url` is its address: a post's and a page's on sellsbrothers.com
(`/12706` is https://sellsbrothers.com/12706), a document's whole. A passage's
`url` is always whole.

`related` names the pieces most like one piece. It compares the piece with
those one search for its title and summary finds (the endpoint's best mode,
as many hits as `search` shows, each hit's piece once) and with those nearest
it on its lists: its topics, or its collection when it has no topic. A topic
or a year of posts is read by date, so its nearest are the pieces published
just before and just after; a book is read by chapter, so they are the
chapters either side. Those sharing most of the piece's lists go first. A
topic says a piece was filed with another; the search says it is about the
same thing, and it reaches pieces no list of the piece's holds. The
endpoint's `stdlib/similar` scores the piece against 39 of them on the words
of their titles, summaries and tags. `similar` returns the best pairs of a
whole selection, at most its `maxLimit`, so the client sends the piece with
only as many others as leave room for every pair (13 at 100 pairs), in three
calls: the search's best fill two, the lists' nearest the third, and either
takes the room the other leaves. `items` are those pieces, best first, each
as a list shows it (`key`, `kind`, `title`, `published`, `summary`, `url`,
`topics`, `listing`, and whether the endpoint has its words, `has_text`) with
`match.score` and `match.shared` (the lists it shares with the piece, none
for one only the search found); `found`, `candidates` and `compared` say how
many the search found, how many there were with those from the lists, and how
many were scored. When the endpoint will not rank the title's and summary's
words, `note` says so and the lists are gone by alone. A piece on no list is
compared with what the search finds. It is a short list of neighbours, not
everything on a subject: search for that.

`get archive` says what exists: totals, the date range, each kind of work
(`shelves`: what it is called and how it is collected), counts by kind and by
year with a reference to each year, every collection with its reference, and
every tag with its reference. `get` a collection's reference for one book, one
publication, or one year of a kind: what it is, how many pieces it has, how it
is read (`order`: `reading` or `date`) and the collections either side of it.
`get` a year's reference for what each kind published in it, and a tag's for
its `forms`, its count and its years. None of them lists its pieces. Use them
for what was published and when; search for what was said.

`check` answers whether a list of pieces is sound: a collection, a topic or a
year, by the reference the archive or a piece gave. The client reads the
list's pieces by query and checks that as many came as the list counts.
`stdlib/lint` holds each piece to the endpoint's rules (a title, a date,
attribution, a collection that exists), and `stdlib/duplicates` finds the
pieces of the list with the same title and date. Both read a bounded
selection whole (`maxResources` in
each one's capabilities; a larger one is refused, never checked in part), so
the client sends the list in parts: each lint call few enough to return every
finding, and every two halves of what a duplicates call compares together, so
that any two pieces meet in some call. `findings` and `duplicates` are empty
when nothing is wrong; `calls` says what it cost. A list that would need more
than 40 calls is refused whole. Passages are not linted here, and pieces in
different lists are not compared.

## Native wire

GET `/` for the ServiceDescriptor and discovery links.
GET `/sys/capabilities` for live Core capabilities; the installed types and
operations are declared under `/sys/packages/`, each package under its binding
(`corpus` for the types and the corpus's own operation, `stdlib` for the
standard operations; BeadType, RelationshipType and Operation beads), and
`stdlib/reflect` lists them all, each as its bare
PackageMember body (`packageAuthority`, `memberName`, then its schema or signature). A type condition names a TypeRef and matches by is-a
unless asked for `exact`: `{"kind":"is-type","type":{"type":"corpus/passage"},"match":"exact"}`;
`{"type":"corpus"}` is every corpus type but the relationship type,
which is-a `rel`. GET `/-/enumerate` for the resources a filter selects; GET `/{id}` for a resource.
Projection uses `?select=` JSON or baseline `?include=`, `?omit=`, `?expand=`:
`?omit=/body/body` is a piece without its words, and a selector's
`"expand":["piece"]` fills a passage's piece in.
Enumerate filters with `?where=` JSON; a field path starts at an envelope member
(`body`, `id`, `type`, `metadata`, …), and any other start is refused. Actions
follow the raw `/-/` fence: export is `/-/export`, the one bulk read, a JSONL
stream between `export-begin` and `export-end` lines. What Chris wrote (posts,
pages, files, documents) is versioned: history is `/{id}/-/revisions`,
a pinned read `?revision=`, and the change feed `/sys/changes/-/pull`. What the
endpoint makes when asked (lists, passages, declarations) has no history and
is not read at a revision: either is refused 400.
Enumerate answers the first `items` (at most 100). When more remain it adds
`channel`, a reference to a channel that holds them all, and `cursor`, where
its own stop; the rest is read with GET `/{channel id}/-/pull?after=<cursor>`,
a window at a time, each window's `cursor` leading to the next. Enumerate
itself takes no `after` (it is refused). A window can be short, or empty, and
still not be the last: a condition on a field with no index is scanned within
a budget. Only a window with no `cursor` ends a selection. The client follows
up to 20 windows, then fails instead of reporting part of a selection. The
endpoint stops keeping a channel when the corpus is written (410
`resource-erased`): the client asks its question again, up to three times.
`revisions` and the query operation answer the same way. Use returned IDs
rather than guessing URL encodings. Enumerate's `sort` is a list of `{"field": [...], "direction":
"asc"|"desc"}`, and stdlib query's `sort` is the same. Both order
values by JSON type and value (`null`, then `false`, `true`, numbers by value,
strings by code point), so a passage's `ordinal` sorts as a number, and a
resource with no date comes first oldest first and last
newest first. A bound (`lt`, `le`, `gt`, `ge`) holds only of a value of its
own type: `published < "2020"` selects no undated piece, and `eq` null
selects the undated. A piece's `published` is as precise as is
known (`2007`, `2001-05`, `2011-12-13`), and compares as text.

An operation is called at its own address. POST `/sys/packages/stdlib/search/-/call` with JSON named arguments and a unique idempotencyKey:

```json
{"arguments":[{"name":"text","value":"go_router"},{"name":"mode","value":"lexical"},{"name":"select","value":{"omit":[]}},{"name":"limit","value":20}],"idempotencyKey":"unique-request-key"}
```

Only `outcome.kind:success` succeeds; its value is `outcome.value`. Search
returns `resource`, `score` and `snippet` per hit; `select` chooses how much of
each passage comes back, and `where` filters. A snippet marks matched words
with `<mark>` and `</mark>`. A hit is a passage, which carries its `piece`
reference and its `range` in that piece's body, counted in characters. The
reply's `metadata.more` (where
search's capabilities' `more` says) and the `Chris-Bot-More-Results` header say
whether there are more. `sort` with `[{"field":["body","published"],"direction":"desc"}]`
is this endpoint's extension: in a `lexical` search it puts everything the words
match newest first. A search is limited to one piece by `body.key` or
`body.piece.id`. A mode the endpoint does not offer
is refused, never answered as another mode. The query operation, at `/sys/packages/stdlib/query/-/call`, takes
`where`, `sort`, `select` and `limit` the same way. Query supports `all`, `any`, `not` and `cond`.
It offers no traversal (its capabilities say `via: false`; one is refused 422
`query-capability-unsupported`): what a relationship would reach is a field to
ask by. Leaf conditions are shared with Enumerate and use
root-addressed FieldPath arrays. Substring matching is literal and
case-sensitive. Passages carry no search field; a filter on one is refused.
Ordered comparisons are lexical under this draft.

The orders the endpoint holds an index for, and so pages through however
large the selection: `id.id`; a post's or a page's `body.date`; a piece's
`body.published`; and one piece's passages by `body.ordinal`. Any other order
is sorted from the whole selection, which must be 250 resources or fewer, or
the query is refused (400 `limit-exceeded`; the client says “Unbounded
selection, not a miss”). The fields it finds pieces by without reading them
all: `id.id`, `type`, `body.key`, `body.kind`, `body.published`,
`body.collection.id`, `body.tags`, `body.title` and `body.url`; passages by
`body.piece.id`, `body.key` and `body.ordinal`. A piece and its passages
share a `body.key`, so a query for one of them says which: a piece by its
type (`{"kind":"compare","field":["type"],"op":"in","value":["corpus/post","corpus/page","corpus/document"]}`),
a passage by `is-type`.

`stdlib/count` answers how many a predicate selects.
Unoffered features refuse; a call to an operation the endpoint does not
have is 404. `/sys/capabilities` advertises Core's primitives only. What each
operation offers (search's modes, limits, snippet marks, `sort` and `more`;
query's `via`; graph's depth and size; how many resources one `similar`,
`duplicates` or `lint` call reads, and how many pairs or findings it returns)
is that operation's capability metadata: `metadata.capabilities`
of its declaration at `/sys/packages/stdlib/<name>`. `similar` and `duplicates`
take a `type` (`corpus` is every piece), the `fields` to compare and a
`where`; `lint` takes a `where`. They read only a selection an index can
bound, 250 resources at most: a list of ids, a collection, a small tag.

The corpus's package has one operation of its own, `posts`, declared at
`/sys/packages/corpus/posts` and called the same way at
`/sys/packages/corpus/posts/-/call`: the site's posts in the site's order,
newest first. It takes `topic` (a tag's slug), `start` (from 0) and `count`
(100 at most), and answers `items` (references, each with its `rev`) and
`total`. It reads and changes nothing (`safe: true` in its declaration, which
the client checks before it calls it); the [site workflow](site.md) uses it.

The client sends an empty User-Agent for the existing edge policy. Optional
`CHRIS_BOT_HTTP_LOG` retains full receipts, including query text. Errors fail
explicitly: the command exits non-zero, prints the status and the endpoint's
Problem on stderr, and prints no result. A 502/503/504 read retries with bounded
delay unless the Problem says a retry cannot help; a 429 is waited out, as
long as it says and twice at most, and reported with its `Retry-After` when
it still stands or names more than half a minute; 410 means restart an
expired selection. A `hybrid` or
`semantic` search that fails is not answered as word search; `--mode lexical`
asks for that. Never treat failures as no matches.
The optional local `verify` wording check is not factual or voice certification;
`--max-words` applies only to an actual user-requested word bound.

Pinned Core 0.2.3 source: `gastownhall/bdp`
`e3f6b41730ee3a0e5d718f0734e957c82908b048`, the spec revision of upstream's
`main` at the end of 2026-12-11, which the endpoint's descriptor gives as its `revision`. The independent read-only
checker is upstream's `scripts/current-provider-kit.mjs`; its pin and the
correction it needs are recorded with release verification. Protocol qualification and conversation evaluation are separate.
