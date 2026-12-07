# BDP Core0.2.3 workflow

The skill uses the public Core 0.2.3 endpoint at
https://bdp.sellsbrothers.com/. No endpoint configuration is needed for
normal use.
`CHRIS_BOT_BDP_ORIGIN` can select an explicit candidate for testing. Reads need no
credential, and no inference lives in this endpoint; the caller's agent supplies
reasoning and voice. Writing the site is [the site workflow](site.md).

Use the bundled Python client, keeping retrieval backstage:

```sh
python3 <skill-dir>/scripts/bdp.py search go_router --sources
python3 <skill-dir>/scripts/bdp.py search 'developer relations' devrel evangelist
python3 <skill-dir>/scripts/bdp.py search 'what makes a bug report useful'
python3 <skill-dir>/scripts/bdp.py context 'SOURCE_ID_FROM_RESULTS'
python3 <skill-dir>/scripts/bdp.py text 'SOURCE_ID_FROM_RESULTS'
```

A search is one call to the endpoint's `stdlib/search`, which ranks passages on
the words of their title, heading and text. The terms together are one search
text: a name, a few words or a whole question. Words match whole, with stemming,
so search `evangelist`, not `evangel`. `go_router`, `go-router`, `GoRouter` and
`go router` find one another; `gorouter` finds only passages that spell it joined.
The client first reads the endpoint's search capabilities (the `metadata.capabilities`
of `/sys/operations/stdlib/search`):
the modes it offers, how many hits a search and each mode returns, where a reply
says whether there are more, and the orders it offers. It uses `hybrid` when
offered, otherwise `lexical`. The output's `mode` says which; `--mode` names one.
It never asks for more hits than the capabilities state for the mode (100, or
50 for `semantic`).

Items are in the endpoint's order, at most two passages per source; `selection`
says so. Each is a passage with `match.score` and `match.snippet` added. A
snippet is cut from one paragraph of the passage, with each word the search
matched between `<mark>` and `</mark>`; one with no mark is how the passage
opens, found by its meaning or its title and not by its words. With
`--sources` each is a source instead, with its `tags`, `section` and
`description`, and `match.passage` names its best passage. `--recent` asks the
endpoint for everything the words match, newest first: a word search, which the
endpoint puts in date order itself. There is no total: `ranked` is how many hits
the endpoint returned, at most what it states for the mode, `--limit` shows up
to that many, and `more` says whether the endpoint has others beyond them, as
the reply's `metadata.more` says.

Use `--kind`, `--voice`, `--since` and `--until` when they help. A kind is one
the endpoint's archive lists (`get archive`, `shelves`); any other is refused
before anything is searched. The endpoint
applies a filter, including the default exclusion of fiction and unverified
transcripts, to its best-ranked matches only. When that leaves a short result
the output carries a `note`. When it leaves nothing while more matches exist,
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

The representation has structured `id` (`scope`, `id`), a type path, an
`authority` naming where its type is defined (`sys/types/chris-bot`, pinned at
the version of the types; the type's own declaration, a `beadtype` (a
relationship type's is a `beadtype/relationship-type`, which adds its `source`
and `target` types), is at `sys/types/` plus the type path, with its parent in
`refines` and its `supertypes`), and domain `body`. The scope is versioned, so
every `id` carries a `rev`: what Chris wrote (a post, a page, a corpus source)
keeps every revision, and what the endpoint computes from it (sources,
passages, texts) is held at its current revision only, with no history. Read `body.text`, `body.others`,
`body.genre` and `body.attribution`. The original source ID remains `body.source_id`.
Attribution spans use UTF-16 offsets into the original text. First-person facts
require eligible supporting spans; inferred labels, fiction and others' words
cannot become Chris's memories. `--unverified` examines an artifact without
upgrading attribution; `--fiction` includes fiction for literary discussion.

`context` reads the source, then asks in one query for the passages its
containment relationships reach, and sorts by ordinal. It verifies that it holds
every passage the source counts. Relationships are resources with `body.source`
and `body.target` references. Links describe containment and passage order, not
inferred topics. Find related works by search and read each one's context.

`text` reads one whole piece in a single request: the source and its complete
`markdown`. Use it to read an authored piece from start to finish. The
markdown keeps the piece's links and its media where they occur: images as
`![alt](address)`, videos and embedded pages with `"video"` or `"embed"` after
the address. A `/media/…` address is a file the endpoint serves; put the
endpoint in front of it. Attribution
spans live on passages, so use `context` when it matters who said which words:
talks, conversations and coauthored work. Both take a `body.source_id`, which
the endpoint looks up in its index, or a reference it returned (a passage's
`body.source`, a source's `id`) or its URL, which is followed as given; the
client never makes an id up. Both refuse an unverified transcript without
`--unverified`.

`get archive` says what exists: totals, the date range, each kind of work
(`shelves`: what it is called and how it is collected), counts by kind and by
year with a reference to each year, and every collection with its reference.
`get` a collection's reference for one book, one publication, or one year of a
kind, with its entries in reading order; `get` a year's reference for what each
kind published in it. Use them for what was published and when; search for
what was said.

## Native wire

GET `/` for the ServiceDescriptor and discovery links.
GET `/sys/capabilities` for live Core capabilities; the installed types and
operations are declared under `/sys/types/` and `/sys/operations/` (BeadType,
RelationshipType and Operation beads), and `stdlib/reflect` lists them all, each as its bare
PackageMember body (`packageAuthority`, `memberName`, then its schema or signature); GET `/bdp/openapi` for
the static contract. A type condition names a TypeRef and matches by is-a
unless asked for `exact`: `{"kind":"is-type","type":{"type":"chris-bot/source"},"match":"exact"}`;
`{"type":"chris-bot"}` is every chris-bot type but the two relationship types,
which are-a `rel`. GET `/-/list` for List, a page at a time; GET `/{id}` for a resource.
Projection uses `?select=` JSON or baseline `?include=`, `?omit=`, `?expand=`.
List filters use `?where=` JSON; a field path starts at an envelope member
(`body`, `id`, `type`, `metadata`, …), and any other start is refused. Actions
follow the raw `/-/` fence: export is `/-/export`, the one bulk read, a JSONL
stream between `export-begin` and `export-end` lines. What Chris wrote (posts,
pages, files, corpus documents) is versioned: history is `/{id}/-/revisions`,
a pinned read `?revision=`, and the change feed `/sys/changes/-/pull`. What the
endpoint computes (sources, texts, passages) has no revision: its history is
refused 400.
List returns `items`, an opaque `cursor` while there is more, and `head:true`
and no cursor at exhaustion; it continues only by `after` (a position such as `from` is refused). A page can
be short, or empty, and still not be the last: a condition on a field with no
index is scanned within a budget. Only `head:true` ends a selection. The client
follows up to 20 pages, then fails instead of reporting part of a selection.
A cursor binds the publication and selection. Use returned IDs rather than
guessing URL encodings. List's `sort` is a list of `{"field": [...], "direction":
"asc"|"desc"}` and orders as text (`10` before `9`); stdlib query's `sort` names
the direction `order` and orders numbers by value, so a passage's `ordinal` is
put in order through query.

POST `/stdlib/search/-/call` with JSON named arguments and a unique idempotencyKey:

```json
{"arguments":[{"name":"text","value":"go_router"},{"name":"mode","value":"lexical"},{"name":"select","value":{"omit":[]}},{"name":"limit","value":20}],"idempotencyKey":"unique-request-key"}
```

Only `outcome.kind:success` succeeds; its value is `outcome.value`. Search
returns `resource`, `score` and `snippet` per hit; `select` chooses how much of
each passage comes back, and `where` filters. A snippet marks matched words
with `<mark>` and `</mark>`. A passage carries a `source` reference, and its
`range` in the source's whole text (`texts/…`, which the source's `text`
reference names), counted in characters. The reply's `metadata.more` (where
search's capabilities' `more` says) and the `Chris-Bot-More-Results` header say
whether there are more. `sort` with `[{"field":["body","published"],"order":"desc"}]`
is this endpoint's extension: in a `lexical` search it puts everything the words
match newest first. A mode the endpoint does not offer
is refused, never answered as another mode. POST `/stdlib/query/-/call` takes
`where` and `request` the same way. Query supports `all`, `any`, `not`, `cond`
and actual-neighbor `via`. Leaf conditions are shared with List and use
root-addressed FieldPath arrays. Substring matching is literal and
case-sensitive. Passages carry no search field; a filter on one is refused.
Ordered comparisons are lexical under this draft. `stdlib/count` answers for
everything, a type or a kind, and refuses a count it would have to scan too far
for. Unoffered features refuse; a call to an operation the endpoint does not
have is 404. `/sys/capabilities` advertises Core's primitives only. What each
operation offers (search's modes, limits, snippet marks, `sort` and `more`;
query's `via`) is that operation's capability metadata: `metadata.capabilities`
of its definition at `/sys/operations/stdlib/<name>`.

The client sends an empty User-Agent for the existing edge policy. Optional
`CHRIS_BOT_HTTP_LOG` retains full receipts, including query text. Errors fail
explicitly: the command exits non-zero, prints the status and the endpoint's
Problem on stderr, and prints no result. A 502/503/504 read retries with bounded
delay unless the Problem says a retry cannot help;429 requires waiting and
reports `Retry-After`;410 means restart an expired selection. A `hybrid` or
`semantic` search that fails is not answered as word search; `--mode lexical`
asks for that. Never treat failures as no matches.
The optional local `verify` wording check is not factual or voice certification;
`--max-words` applies only to an actual user-requested word bound.

Pinned Core 0.2.3 source: `gastownhall/bdp`
`aa9bf97819675653868ba40c2fbb0208e0fc7b9e`, the spec revision of upstream
`main` past the `bdp-core-0.2.3-rc3.1` tag. The independent read-only
checker is upstream's `scripts/current-provider-kit.mjs`; its pin and the
correction it needs are recorded with release verification. Protocol qualification and conversation evaluation are separate.
