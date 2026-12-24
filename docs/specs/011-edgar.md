# 011 SEC EDGAR filings

**Goal:** a run on a US company gets its latest official filings by itself, free and
without a key. Built on the shared layer of spec 006.

## Rules
- Annual, quarterly and current reports: 10-K, 10-Q, 8-K, their amendments, and the
  earnings release attached to an 8-K (exhibit 99), which is where the figures are.
- `published_at` is when the public could first read the filing, in the right time zone.
- The SEC asks every program to say who it is. `SEC_USER_AGENT` holds that, and without
  it the source is off. It is the owner's own text and never written into the repository.
- At most 10 requests a second over both SEC hosts together; stay well below.
- A filing that is too long for a run is stored in parts that make sense on their own,
  named by section, from first to last. What helps least for a forecast, such as
  exhibits with contracts and the XBRL header, is left out.
- A company is found by its ticker. One that the SEC does not list gives a clear message.
- Saved real responses serve the tests, shortened but otherwise unchanged.

## Done when
- The ten US companies of spec 009 have been collected for real once, and the figures of
  at least three filings were compared with the original by eye
- Collecting twice stores nothing twice
- Lint, strict types and all tests pass

## Not done yet: no contact with real filings
The SEC answered every request from the machine on which this was built with 403, under
two different agent texts without a contact address. So nothing here has met a real answer:
- The tests use made-up pages in the layout that EDGAR is known to have. Saved real ones
  must replace them.
- The ten companies were not collected, and no figures were compared with an original.
- `sources/html.py` is unchanged and has still not been tried on a real filing.
- The sizes and the names of sections below are estimates. Check with real companies what
  a run gets.

To finish, set a real name and contact address as `SEC_USER_AGENT` and collect once.

## Decided while building
- **Parts, the most useful one first.** A report (10-K, 10-Q) gives management's
  discussion, statements with notes, market risk and risk factors. An 8-K with results
  gives the earnings release, other exhibits 99, then its own text; any other 8-K starts
  with its own text. Everything else is left out: business, legal proceedings, contracts,
  covers, signatures.
- **Room for the release.** A run takes the newest filings first, and the quarterly report
  often comes after the release. So a report takes at most 140,000 bytes, results 80,000,
  any other 8-K 20,000, together less than the 240,000 of a run. A part has at most
  40,000, is cut between lines and if possible not inside a table. A section that is cut
  short says so in its last line.
- **Finding sections.** By the title or number of the item. Of two with the same name the
  longer one counts, since the other is from the table of contents. If neither discussion
  nor statements are found, the text is taken from its start.
- **The time** is the one of acceptance on the index page of the filing, which is New
  York's. But most filings sent after 17:30 are dated to the next business day and only
  published then, so 6:00 on the official day counts if it is later. The list of filings
  has the time of acceptance as well, marked as UTC, but whether that is true could not be
  checked. It only serves to skip old filings, with five days to spare.
- **Ids** are the filing's number with place and count, such as
  `0001234567-26-000001/2of5`. So a filing with a missing part is noticed and fetched
  again, and a complete one is never fetched twice.
- **Requests:** two a second for each host, four together.
- **Not covered:** transition reports (10-KT, 10-QT), exhibits that are not web pages, and
  annual reports whose figures are in exhibit 13.
