/** The event and run on the screen stay in the address, so a reload brings them back. */
export interface Place {
  event: number | null;
  run: number | null;
}

const id = (value: string | null) => (value && /^[1-9]\d{0,8}$/.test(value) ? Number(value) : null);

export function readAddress(): Place {
  const query = new URLSearchParams(window.location.search);
  return { event: id(query.get("event")), run: id(query.get("run")) };
}

/** Going to a run or away from one is a step that the Back button takes back. */
export function writeAddress({ event, run }: Place) {
  const before = readAddress();
  const query = new URLSearchParams();
  if (event !== null) query.set("event", String(event));
  if (run !== null) query.set("run", String(run));
  const search = query.toString();
  const address = search ? `?${search}` : window.location.pathname;
  if (before.run === run) window.history.replaceState(null, "", address);
  else window.history.pushState(null, "", address);
}
