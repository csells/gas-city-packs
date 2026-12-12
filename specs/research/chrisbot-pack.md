# Chrisbot pack research and validation

Researched November 1, 2026 against Gas City main snapshot
`d5261665dcd8f12e8a5a7ed4fdf9343f849f8c37`. Examined the authoring guide,
authoritative specification, agent discovery, provider/model configuration,
skill materialization command and session CLI. Installed CLI: gc 1.4.2.

## Decisions traced to upstream

- [Pack specification](https://github.com/gastownhall/gascity/blob/d5261665dcd8f12e8a5a7ed4fdf9343f849f8c37/docs/reference/specs/pack-spec.md):
  schema 2, scoped product name `csells/chrisbot`, conventional agent directory,
  prompt discovery, agent-local skill discovery and source-relative paths.
  Pack metadata does not determine the import binding. Binding `chrisbot`
  produces city agent identity `chrisbot.chris`.
- [Create and Share Packs](https://github.com/gastownhall/gascity/blob/d5261665dcd8f12e8a5a7ed4fdf9343f849f8c37/docs/guides/shareable-packs.md):
  use a durable GitHub tree URL, `gc import add/install/check`, and commit the
  resolved `packs.lock`. Private helper code stays with the owning skill.
- [Configure an Agent](https://github.com/gastownhall/gascity/blob/d5261665dcd8f12e8a5a7ed4fdf9343f849f8c37/docs/guides/configuring-an-agent.md):
  `option_defaults.model = "sonnet"` selects the model. A pack-owned provider
  inheriting `builtin:claude` avoids requiring the consumer's `claude` alias
  or overriding their provider settings.
- [Agent discovery implementation](https://github.com/gastownhall/gascity/blob/d5261665dcd8f12e8a5a7ed4fdf9343f849f8c37/internal/config/agent_discovery.go):
  discovers `agents/chris/skills/` and `prompt.template.md` directly. No custom
  installer, copied cache paths, legacy attachment lists or symlinks are needed.
- [Skill materializer](https://github.com/gastownhall/gascity/blob/d5261665dcd8f12e8a5a7ed4fdf9343f849f8c37/cmd/gc/cmd_internal_materialize_skills.go):
  actual provider materialization places the skill under `.claude/skills/`.
- `gc session new --help` and `gc session attach --help`: manual sessions are
  persistent conversations. No always-on named session or worker pool is needed.
  The user explicitly starts Chris; import alone does not start inference.

The skill and client are extracted from the reviewed production release,
without changing their conversational policy. Provenance hashes are retained in
[skill-provenance.json](skill-provenance.json). Production BDP is the only corpus
dependency. No endpoint implementation, secret or private corpus is published.

## Validation boundary

Validated using real Gas City configuration loading, strict prompt rendering,
provider-specific skill materialization and the real public BDP endpoint. Tests
of the client preserve ranking, normalization, transient-error and attribution
regressions. Native Sonnet exercises the rendered prompt and materialized skill.

An attempt to initialize a default disposable factory encountered the host's
existing shared Beads schema mismatch (v57 versus v66). Beads refused automatic
migration. No schema migration was authorized or attempted as a remedy. Subsequent
pack/config/materialization checks use a disposable file-backed city with real
core imports and production BDP data. No controller-managed session, tmux
attach/resume, or Mission Control browser flow is claimed as tested here.
This package adds configuration and an existing client, and does not deploy or
change the production BDP service or any existing factory's configuration.

Executed checks: six client regressions passed; strict `gc prime` rendered
the Chris prompt; `gc config show --validate` accepted both the minimal import
and the disposable city with real pinned core imports; actual materialization
installed Chris's complete skill alongside seven core skills. The materialized
client's live normalized go_router source Query returned 25 matches.
The core control-dispatcher emits an informational singleton/drain advisory in
this CLI version; Chris defines neither a pool nor an always-on session, so that
upstream core advisory does not require a Chris pack change.

For maintenance, run `python3 -m unittest discover -s tests -v`. To inspect the
installed artifact, run `gc config show --validate`, `gc import check` and
`gc prime chrisbot.chris --strict` from a consuming city.

## Public installation and conversation results

Published pack payload commit: `446e02df654cd3f0c98ec7d909539496fbc168ba`.
Anonymous GitHub raw access succeeds and matches the local manifest. The exact
README `gc import add` command fetched the public pack into a new disposable
city, wrote the pinned SHA into the import and `packs.lock`, and passed
`gc import check` (one remote import). Strict public prompt rendering succeeded.
The resolved agent is city-scoped `chris`, provider `chrisbot-claude`, model
`sonnet`; the import qualifies its runtime name as `chrisbot.chris`.
Actual materialization from the public download produced a skill whose five
files exactly match the provenance hashes. Its context command read the real
Microsoft-to-Telerik announcement through production BDP.

Two native Sonnet turns used the rendered pack prompt and materialized skill.
Both completed without execution errors and the exact-input audit passed. The
first reply retrieved career context and compared developer advocacy with Gas
City; the follow-up applied that perspective to a small team's concern about
losing interesting work. The model retained context. Ten HTTP receipts include
nine successful reads and one correctly refused overbroad Query (413); the
agent narrowed its retrieval. Three actual Link-walk requests were recorded.
Both answers were reviewed against their source context. The voice remains
somewhat essay-like and can explain evidence limits too much; this is not a
claim of indistinguishability from Chris or exhaustive corpus coverage.

The test harness ran the native Claude provider after Gas City prompt rendering
and skill materialization, rather than a controller-managed Gas City session.
The shared Beads mismatch described above remains outside this pack's scope.
GitHub Actions also passed all six client regressions.

## Version 1.2.0: Core 0.2.3

The `update/chrisbot-core-023` branch carries the exact five skill/client files
from the provider release, pinned by `skill-provenance.json`. It uses
`/stdlib/{name}/-/call`. The default endpoint is `https://chris-bot.sellsbrothers.com/`;
`CHRIS_BOT_BDP_ORIGIN` remains available for explicit testing.

The Python suite passes seven tests, including the action-fence route regression.
A fresh native Sonnet conversation using this pack's actual skill completed three
continuing turns against the staged BDP service, with retained HTTP receipts and
clean conversation input. Existing Gas City template/session configuration is
unchanged; that lifecycle was not requalified by this protocol-only migration.

Provider qualification uses Core `33dc2f2` and PR442 `38797b3` with the required
compactFilter schema correction. The actual Worker passes32 applicable cases,
with116 normative clauses accounted. The local 128 MiB sampled-memory check remains historical failed evidence;
release readiness is verified separately on the actual Cloudflare Edge runtime. Exact source hashes and
conversation evidence are retained with the provider's Core0.2.3 verification.

## 2.0.0

Pack 2.0.0 carries the skill as it is in csells/sb8 commit `80720044b`
(`chris-bot/skill/chris-bot`, byte for byte; hashes in
[skill-provenance.json](skill-provenance.json)), the client for the endpoint's
package `chris-bot` 2.0.0 over BDP Core 0.2.3 (upstream `008bd8b`). That
client searches with `stdlib/search` instead of filtering normalized
properties, reads whole texts, and knows a search too broad to rank by its
Problem code (`limit-exceeded`, `limit: search-work`); `search --count` is gone.
It needs an endpoint serving package 2.0.0, so the version is a major one.

`tests/test_client.py` is now sb8's hermetic client tests (ClientTests,
SearchModeTests, FailureTests from `chris-bot/tests/skill-client.test.py`),
pointed at this pack's copy: 33 tests, each against a local endpoint whose
answers the test chooses. The tests that run the client over the real corpus
stay in sb8. The Gas City checks above (import, `gc prime`, materialization,
public installation, conversations) were run on 1.0.0 and have not been
repeated for 2.0.0.

## The site client (unreleased)

The skill now carries the site workflow of csells/sb8's plan 0024, step 4, as
it is in sb8 commit `7dbc41045` (byte for byte; hashes in
[skill-provenance.json](skill-provenance.json)): `scripts/website.py` and
`references/site.md`, which read what sellsbrothers.com shows and let its
author write posts through the endpoint. `bdp.py` and its references are
brought to the same commit: search capabilities are read from
`/sys/operations/stdlib/search`, and the scope is versioned.

`tests/test_client.py` is refreshed from sb8's `skill-client.test.py`
(ClientTests, SearchModeTests, FailureTests). `tests/test_website.py` holds
the pack's `website.py` to sb8's hermetic site tests (CredentialTests and
DocumentationTests): the write credential is read from OpenBao through the
home-lab client (a stand-in here), sent as Access headers and never logged,
and the OpenBao task is closed after a failed read. The tests that run the
client against a real endpoint stay in sb8. The Gas City checks were not
repeated.

## The rename to bdp.sellsbrothers.com (released as 3.0.0)

The endpoint moves to https://bdp.sellsbrothers.com/ (sb8 plan 0024, "The
endpoint's name"), and the skill is carried as it is in sb8 commit `0edd36f5f`,
which renames it: the client's default origin, its references, this README and
the prompt name the new host. The old host is dropped at the endpoint's
promotion with no forward, so a pack naming it stops working; this pack is
released with the rename (as 2.0.0 by sb8's decision of 2026-12-04; as 3.0.0
by Chris's of 2026-12-05, below).

Checked with gc 1.5.1 on `ff92691`'s pack in a disposable
file-backed city importing the pack by path (no core imports, no Beads, no
controller): `gc config show --validate` accepts it, `gc prime chrisbot.chris
--strict` renders the prompt naming https://bdp.sellsbrothers.com/, and
`gc internal materialize-skills` materializes the skill, whose seven files match
the provenance hashes. The public installation and conversations were not
repeated: the branch is not pushed.

## Read only (released as 3.0.0)

Chris decided on 2026-12-05 (sb8 plan 0024, "Writing, the three clients and
`content/`") that the published skill and pack carry no write support of any
kind: writing the site is his alone, with his own site CLI in sb8, which is
not part of this pack. The skill is carried as it is in sb8 commit
`a00bf7da0` (hashes in [skill-provenance.json](skill-provenance.json)):
`website.py` reads only (home, topics, the feed, On this day, pages, a post,
page or file, and a post's public history), anonymously; it has no write
command, credential or OpenBao handling. `bdp.py` refuses a request with a
body unless it is a stdlib call. The README and the prompt say the skill and
the pack only read.

`tests/test_website.py` replaces the site client's credential and
documentation tests: `ReadOnlyTests` hold every file of `packs/chrisbot` to
the forbidden patterns of sb8's `chris-bot/tests/skill-read-only.test.mjs`
(write methods, routes and headers, credential and OpenBao handling, signing
in, write commands and instructions); `ReadTests` check that reads are
anonymous GETs, that the client has no write command, and that `bdp.py`
refuses a body outside a stdlib call; `HostTests` still hold the pack to
bdp.sellsbrothers.com and refuse the old host. sb8's own guard, run with
`CHRIS_BOT_PACK_DIR` naming this pack, passes for the skill and the pack.

Checked with gc 1.5.1 in a disposable file-backed city importing the pack by
path: `gc config show --validate` accepts it, `gc prime chrisbot.chris
--strict` renders the prompt, and the materialized skill's seven files match
the provenance hashes.

## 3.0.0

Chris decided on 2026-12-05 (sb8 plan 0024, "Decisions after the writing
work") that this pack's release is 3.0.0: the read-only pack at
https://bdp.sellsbrothers.com/. The host change breaks old installs, which
name the endpoint's old host, and that host is dropped at the endpoint's
promotion with no forward; so the version is a major one. 2.0.0 stays the
release at the old host (above, "2.0.0"). 3.0.0 carries the rename and the
read-only skill, both above: the skill as it is in csells/sb8 commit
`b6a60ab34` since 2026-12-09 (the hashes in
[skill-provenance.json](skill-provenance.json), which names the release), for
the endpoint as it is promoted: the `chris-bot` package 5.1.0 over BDP Core
0.2.3 on upstream `main`, where the reflection spec (gastownhall/bdp#653) is
merged (protocol revision `core-0.2.3-main-3`). That endpoint
refuses an `isType` that is a bare string (400), so the skill sends every
`isType` as a TypeRef (`{"type": "chris-bot/source"}`), and its reference
describes the types as `BeadType` and `RelationshipType` declarations and every
id with a revision; `tests/test_typeref.py` holds the scripts to TypeRefs (it
fails on the skill of `a00bf7da0`). It is published only with the endpoint's
promotion.

Carried again on 2026-12-09 from sb8 `b6a60ab34` (the hashes in
[skill-provenance.json](skill-provenance.json) are that commit's), for the
endpoint on upstream `main` with reflection merged and the rc5 rulings
(protocol revision `core-0.2.3-main-3`). Three files changed: `SKILL.md`,
`references/bdp.md` and `scripts/bdp.py`. The client reads and calls each
stdlib operation at `/sys/packages/stdlib/<name>`; it has three commands more,
`around` (the passages either side of a hit), `related` (the pieces most like
one, among those a search for it finds and those listed with it) and `check`
(a year, book or topic held to the endpoint's rules); an answer cut short is
asked for again and then reported; and `--until` sends a lower bound with it,
since an upper bound alone now selects undated passages too.
`tests/test_client.py` is sb8's hermetic client tests again, with StdlibTests
beside the three classes it had. The pack's 55 tests pass (Python 3.14), sb8's
read-only guard over the pack passes its six tests, and against the staged
endpoint the pack's copy of the skill reads what the staged website shows,
11 of 11 (sb8 `scripts/staging/skill-views.mjs`). The Gas City checks were
not run again.

Carried before that on 2026-12-07 from sb8 `9f5a4e8d7`, where the endpoint's
`stdlib/reflect` began answering each member as its bare PackageMember body:
one sentence of `references/bdp.md` says so, and the other six files are the
same bytes as before. The skill calls no reflect, so its scripts did not
change. The pack's 41 tests pass (Python 3.14), sb8's read-only guard over
the pack passes its six tests, and against the staged endpoint the skill's
views equal the staged website's, 11 of 11 (sb8
`scripts/staging/skill-views.mjs`). The Gas City checks were not run again.

Checked on 2026-12-06 with the skill of sb8 `e83bc30a7`: the pack's 41
tests pass; sb8's read-only guard over the pack passes; the Gas City checks
below pass; and against the staged endpoint (sb8 plan 0024, "Staged for
review") the skill's views equal the staged website's (sb8
`scripts/staging/skill-views.mjs`).

Checked first (skill of `a00bf7da0`) on the 3.0.0 working tree: the pack's 40 tests pass (Python 3.13);
sb8's guard (`CHRIS_BOT_PACK_DIR` naming `packs/chrisbot`, sb8 `1b18f3493`'s
`chris-bot/tests/skill-read-only.test.mjs`) passes its six tests; and with gc
1.5.1, `gc lint packs/chrisbot` is ok, and in a disposable file-backed city
importing the pack by path `gc config show --validate` accepts it, `gc prime
chrisbot.chris --strict` renders the prompt naming
https://bdp.sellsbrothers.com/, and the materialized skill's seven files match
the provenance hashes. The public installation and conversations were not
repeated: the branch is not pushed.

## Released, 2026-12-12

Released to `main` on 2026-12-12, at Chris's instruction, with sb8's
promotion of the endpoint to https://bdp.sellsbrothers.com/ the same day
(sb8 plan 0031). The old host, `chris-bot.sellsbrothers.com`, stopped
answering at 18:30 UTC, so every earlier release fails until it is updated.

`main` had gone on to 1.2.1 while this branch was built from the commit
before 1.1, and 2.0.0 was never pushed, so the release is a merge of the
two. The skill, its tests and the provenance are this branch's: the seven
files are sb8's `chris-bot/skill/chris-bot` at `8927075fc`, byte for byte.
From `main` come the agent's default of medium reasoning effort
(`agent.toml`), the README's note on giving a Gas City session an endpoint
by an environment patch, and the records of 1.2.0 and 1.2.1. 1.2.1 is the
last release that names the old host.

Checked on the merged tree, against production: the pack's 66 tests pass
(Python 3.14); sb8's read-only guard over the pack passes its six tests; the
README's two direct reads (`search go_router --pieces`, `context
'blog:2011/12706'`) answer from https://bdp.sellsbrothers.com/, the client's
default; and the pack's copy of the skill reads what
https://sellsbrothers.com shows, 11 of 11 (sb8
`scripts/staging/skill-views.mjs`). The Gas City checks were not run again:
`gc` is not on the machine the release was made from. The public
installation and conversations were not repeated.
