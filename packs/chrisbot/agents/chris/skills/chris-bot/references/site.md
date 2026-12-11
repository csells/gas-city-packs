# Read sellsbrothers.com

The site is its BDP endpoint: every post, page and picture is a versioned
resource, and the website shows what the endpoint holds. Use the bundled client
and print its JSON; it exits non-zero with the reason on stderr and nothing on
stdout.

This skill only reads. It reads anonymously, as every reader does, and sees
only what readers see. Nothing in it changes the site: the site is Chris's to
write, with his own tool, which is not part of this skill.

```sh
python3 <skill-dir>/scripts/website.py COMMAND ...
```

## Read what the site shows

Each command is one of the website's views and gives the same posts in the
same order:

| The website | The client |
| --- | --- |
| Home (`/`, `/page/N`) | `home [--page N]`: the posts, newest first, eight a page |
| A topic (`/tagged/ai`) | `topic AI [--page N]`: the posts with that tag, however it is written |
| The feed (`/feed.rss`) | `feed`: the 31 newest posts |
| On this day | `on-this-day MM-DD`: earlier years' posts, books, podcasts and videos of that day |
| A post, page or file | `read REF`: by id (`2026/a-post.md`), address (`/a-post`) or `https://sellsbrothers.com/a-post` |
| The pages | `pages` |
| Everything | `bdp.py` (the [client workflow](bdp.md)): `get /archive`, `search`, `text` |

`read` gives what the website renders: the fields (`title`, `date`,
`url`, `tags`, `disqus`, …) and `body`, the Markdown or HTML as written
(`format` says which). A post or a page here is the same resource `bdp.py`
calls a piece: `bdp.py text` reads it by its key, and search finds its
passages.

The order is the endpoint's, not the client's. `home`, `topic` and `feed` ask
the corpus's `posts` operation (declared at `/sys/packages/corpus/posts`) for
one page of the site's order, with the total, and read those posts in one
query; the operation reads and changes nothing. `pages` is a query for every
page, and `on-this-day` a query for the posts published on that day of each
year the archive lists. No view reads the whole site to show a part of it.

## History

`history ID` lists a post's public revisions, oldest first, each with `rev`,
`committedAt`, who wrote it (`by`), its `message` when it has one, its title
and address, and whether it was a deletion. `read ID --revision REV` reads
one of them. `CHRIS_BOT_BDP_ORIGIN` selects another endpoint, as for `bdp.py`.
