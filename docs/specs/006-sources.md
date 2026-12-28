# 006 Data sources

**Goal:** runs get dated documents by themselves instead of having them typed in.
This first part is what all connectors share. Each connector follows in its own pull
request: SEC EDGAR filings, earnings dates and estimates, news, market prices.

## Shared part
- A connector is one class: a name, its settings, and one method that collects for one
  company. Adding one needs that class, its key and its entry in a list, as with model
  providers.
- One polite HTTP client for all: a rate limit per host, a time limit, a size limit,
  a few retries for 429 and 5xx that respect `Retry-After`. It only talks to the hosts
  that a connector names, also after a redirect.
- Errors never repeat a key, an address with a key in it, or what the source wrote.

## Stored documents
- `source_documents`: company, source, the source's own id, kind (`filing` or `news`),
  title, address, text, `published_at` and `fetched_at`.
- `published_at` is when the public could first read it. An item without a reliable time
  is not stored. If only a day is known, the end of that day in the source's own time
  zone counts, so nothing looks older than it is.
- The same item is stored once. If its text changed, the new text is stored beside the
  old one and dated when it was fetched, so an agent never sees a later edit as old.
- Rows never change and are never deleted, in the database as well.
- Text is reduced to plain text and is untrusted data, like everything agents read.

## Collecting
- `POST /api/companies/{id}/collect` collects from every usable source and says for each
  what is new or what went wrong. One failing source does not stop the others.
- Sources marked daily also run once a day while the API is up, for companies with an
  event ahead. After a restart, a day that was already collected is not repeated.
- Without its key, a source is off and says so in `GET /api/sources`.
- Tests never use the network.

## Runs
- A run may be started without documents. It then uses the stored ones of its company,
  published before its start and after the last report, newest first, up to a fixed
  amount of text. If news do not all fit, the newest and those with the company in the title come
  first (030).
  What was left out is kept with the run and shown with it, also later (043). Documents in the request still work as before.
- The run keeps its own copy, as it does now.

## Done when
- A made-up connector in the tests goes from collection to a run with its documents
- Tests prove: nothing dated after the run's start gets in, edits are kept apart, rows
  hold against raw SQL, a failing source is isolated, keys never show up in errors
- Lint, strict types and all tests pass

## Decided while building
- **Two kinds of source.** `Source` collects for one company and stores what it finds in
  whatever table it likes. `DocumentSource` builds on it for items that agents read, and
  does the storing. Runs read `source_documents` and one table of past share prices (033), so estimates and market
  prices in tables of their own cannot reach an agent by accident.
- **What a source covers.** Each names its countries. `collect` skips a source that does
  not cover the company, and answers 409 if none is left.
- **After an error,** what was stored before it stays. The answer then holds the error
  and no count.
- **The last report** is the latest one that is past at the start of the run. A report
  that is still to come does not count. Documents count from two days before it, because
  the report itself often comes minutes before the time in its event, or on the evening
  before. Without a last report, the last 120 days count: a little more than a quarter,
  since annual reports take longer. Only the agent that compares two reports gets one from before
  that time (039).
- **How much a run gets:** 240,000 bytes of filings and 60,000 bytes of news, titles and
  addresses included. The budget reserves a token for each byte, so this fits the default
  budget at up to about $5 per million tokens. Each kind has its own share, because the
  news of one week could otherwise push out every filing of a large company. Documents
  are taken whole or not at all. One that is too long is left out, and shorter, older
  ones still get in. Documents with the same time, such as the parts of a filing, are
  taken in the order in which they were stored. A company's own results statement counts as a
  filing here, although news sources bring it (039).
- **No stored documents,** or only ones that are too long: the run is refused with 409. The exception is a
  question about the share price if past prices are stored (046).
- **An edit is a changed text.** A new title or time alone is not one. Going back to an
  earlier text is. The newest version dated before the run's start counts. A
  company's own results statement keeps its first day, and its title says if its words have changed
  since (039). The database
  itself sets the time of each fetch, and refuses an edit with any other date or one that
  skips a version.
- **Not stored:** items without text, title or web address, those with an id that cannot
  be stored, and those dated before 2000 or after 2100, since some sources write 0 for a
  time they do not know. They are skipped with a line in the log.
- **From HTML to text:**
  - Hidden parts are dropped with the scripts. Agents read what people see.
  - An empty table cell keeps its place, so that a figure stays under its period. Only
    columns that are empty in the whole table are dropped. A cell over several columns
    or rows (`colspan`, `rowspan`, at most 100 of each) takes all its places, with its
    text in the first one. A cell that is not displayed has no place.
  - Raised and lowered text is set apart, such as `1,234 [1]` for a footnote, whether a
    tag or a style moves it.
  - A page gives at most 10 million characters. Its last line says if more was left out.
- **The daily collection** looks every hour for what is missing on this day (UTC), so a
  failure is tried again. A collection on request counts for the day as well. It is off
  unless `COLLECT_DAILY` is true, which Docker Compose sets, so no test starts it. Each
  source has its own loop, so a slow one does not hold up the others.
- **One collection at a time** for each source and company. A second one waits, since two
  at once could store the older text last.
- **Requests** ask for gzip only, are limited to 30 seconds and 25 MB after unpacking,
  and are tried three times. If a source asks for more than a minute of patience, the
  request fails at once and its host is left alone until then.
- **Logs** name the place of an unexpected fault but not its message, which can hold what
  a source wrote. The request log of httpx is off, because it holds full addresses.
- **On shutdown,** open requests get two seconds, since a collection can take minutes.

### How to add a connector
1. Add its key to `Settings`, `.env.example` and `compose.yaml`.
2. Write one class in `stockme/sources/`, based on `DocumentSource`, and list it in
   `SOURCES`. `MadeUp` in `tests/test_sources.py` is a complete example.
   - `name`, `needs` (the variable without which it is off), `countries`, `daily`. With
     `without_event`, the daily collection also covers companies without an event ahead,
     for a source that finds such events.
   - `from_settings` returns None if `filled(settings.its_key)` is None. Otherwise it gets
     its access with `http.only({"host": seconds between requests}, headers)`. Keys go
     into headers, never into an address. The one exception is EODHD, which takes its key
     nowhere else: `key_in_address`, see spec 021.
   - `fetch` yields a `Document` for each item published after `since`, as soon as it has
     it. It skips `known` ids only if their text can never change.
3. HTML goes through `plain_text`, a mere date through `end_of_day`.
4. Split what is longer than a run can take into parts with ids of their own, and yield
   them from first to last.
5. If a limit covers several hosts, divide it between them. Connectors that name the
   same host share its limit by themselves.
6. For anything but documents, base the class on `Source`, and bring a table and
   `collect`. Something that is not collected per company, such as prices at the lock,
   needs no class here at all, only `http.only` from the `Http` in `main.py`.
7. If the source only allows so many calls a day, put each request into
   `Share.request` and override `next_up` and `allowance`, as in `eodhd_news.py`. What
   belongs to no company, such as an index, is collected in `start_round`. A
   `RoundOverError` ends the round of the day for this source until an hour later.
8. Test with `create_app(settings, providers, Http(httpx.MockTransport(...)), [YourClass])`.
