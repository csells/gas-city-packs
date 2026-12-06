# Read and write sellsbrothers.com

The site is its BDP endpoint: every post, page and picture is a versioned
resource, and the website shows what the endpoint holds. A write is live on the
site within seconds; there is no publish step. Use the bundled client and print
its JSON; it exits non-zero with the reason on stderr and nothing on stdout.

```sh
python3 <skill-dir>/scripts/website.py COMMAND ...
```

## Read what the site shows

Reads are anonymous and see only what readers see. Each command is one of the
website's views and gives the same posts in the same order:

| The website | The client |
| --- | --- |
| Home (`/`, `/page/N`) | `home [--page N]`: the posts, newest first, eight a page |
| A topic (`/tagged/ai`) | `topic AI [--page N]`: the posts with that tag, however it is written |
| The feed (`/feed.rss`) | `feed`: the 31 newest posts |
| On this day | `on-this-day MM-DD`: earlier years' posts, books, podcasts and videos of that day |
| A post, page or file | `read REF`: by id (`2026/a-post.md`), address (`/a-post`) or `https://sellsbrothers.com/a-post` |
| The pages | `pages` |
| Everything | `bdp.py` (the [client workflow](bdp.md)): `get /archive`, `search`, `text` |

`read` gives the source the website renders: the fields (`title`, `date`,
`url`, `tags`, `disqus`, …) and `body`, the Markdown or HTML as written.

## Write a post

Every write signs in (below). The steps:

1. **Draft.** `draft --title T --tag AI --body-file FILE` (`-` reads stdin).
   The text starts with its H1 (`# T`). The client gives the post the site's
   scheme: id `YEAR/slug.md`, address `/slug` (from the title, or `--slug`), a
   permanent comment identity `disqus: entry_<32 hex>`, and `date` now in
   Pacific time with its offset (or `--date 2026-12-05T10:00:00-08:00`). A
   draft is invisible to readers everywhere; see it with `drafts` or
   `read ID --signed-in`.
2. **Pictures.** `upload FILE --post ID [--name N] [--alt A]` stores the bytes
   by their hash and makes the file `YEAR/_images/slug/NAME`; it prints the
   Markdown reference to put in the text.
3. **Publish.** `publish ID [--now]` (`--now` dates it the moment it goes
   live). The post is then on home, its topics, the feed and its address.
4. **Revise.** Read first, then `edit ID --rev REV` with `--title`, `--date`,
   `--url`, `--description`, `--tag` (repeat; replaces the tags), `--no-tags`,
   `--body-file`, or `--set FIELD=JSON` for any other field. `REV` is the
   revision the author's change is based on: the `rev` that `read` showed.
   Readers see the text's H1, not `title`: `--title` also retitles an H1
   that was the old title; otherwise change the H1 in the text yourself.
5. **Take back or delete.** `unpublish ID` makes it a draft again;
   `delete ID --rev REV` retires it (its address answers 410; history stays).

`--message TEXT` on any write records why in the revision's provenance.

A post needs `title`, `date` (a timestamp with offset), `url`, `disqus` and
`tags` (a list, possibly empty), which the website's renderer needs. The client
refuses a write that would lose one, before sending anything. Keep a published
post's `url` and `disqus`: they are its permanent address and comment thread.

## History

`history ID` lists the public revisions (`--signed-in`: drafts too), each with
`rev`, `committedAt`, who wrote it (`by`), `message`, and whether it was a
draft or a deletion. `read ID --revision REV` reads one;
`restore ID --revision REV` makes it current again as a new revision, so
history only grows.

## A refused write (412)

Every revision write is conditional on the revision it was based on. When the
post changed in between, the endpoint refuses it with 412 and the client exits
3, printing what changed between that revision and the current one, field by
field and as a diff of the text. Nothing was written and nothing is tried
again. Show the author what changed and let them decide; to go ahead, `read`
again and edit from the new `rev`. Never rerun the write with the new
revision on your own.

## The credential

Writes, drafts and history of drafts need the writer's Cloudflare Access
service token. The client reads it from OpenBao for each run (secrets
`home-lab/chris-bot/bdp-writer`, fields `client_id` and `client_secret`,
through the home-lab skill's `obo_kv.py`), sends it as Access headers and holds
it only in memory. Never put it in a file, the repository, a log, a prompt or a
command's arguments, and never print it. `CHRIS_BOT_BDP_AUTH` may name another
provider: `cmd:COMMAND` (its stdout is `Name: value` header lines) or
`env:NAME`; local tests use `cmd:node chris-bot/scripts/local-access.mjs header
DIR chris@sellsbrothers.com`. Without a credential a write fails with "No
write credential"; a 401 or 403 means the token is not a writer's. Reads never
send it. `CHRIS_BOT_BDP_ORIGIN` selects another endpoint, as for `bdp.py`.
