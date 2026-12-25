/** Which words two passages do not share, so that the eye finds the change at once. */

export interface Part {
  text: string;
  /** Not at this place in the other passage */
  isDifferent: boolean;
}

/** Longer ones are shown without marks. The time to compare them grows with the square. */
const MOST_WORDS = 1500;

/** So few shared words between two marks are marked with them, or the eye gets confetti. */
const SMALL_GAP = 2;

/** Above this share of marked words, marks no longer point at anything. */
const MOST_MARKED = 0.4;

/** Signs around a word do not make it another one: "guidance," is "guidance". */
const bare = (word: string) => word.toLowerCase().replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}%€$£]+$/gu, "");

export function compareWording(before: string, after: string): { before: Part[]; after: Part[] } {
  const [old, now] = [before, after].map((text) => text.split(/\s+/).filter(Boolean)) as [
    string[],
    string[],
  ];
  if (old.length > MOST_WORDS || now.length > MOST_WORDS) {
    return { before: whole(before), after: whole(after) };
  }
  const shared = sharedPlaces(old.map(bare), now.map(bare));
  const isNew = [
    marksOf(old.length, new Set(shared.map(([place]) => place))),
    marksOf(now.length, new Set(shared.map(([, place]) => place))),
  ] as const;
  const marked = isNew.flat().filter(Boolean).length;
  if (marked > MOST_MARKED * (old.length + now.length)) {
    return { before: whole(old.join(" ")), after: whole(now.join(" ")) };
  }
  return { before: joined(old, isNew[0]), after: joined(now, isNew[1]) };
}

export const hasMarks = ({ before, after }: { before: Part[]; after: Part[] }) =>
  [...before, ...after].some((part) => part.isDifferent);

/** For each word whether it gets a mark: those that are not shared, and small gaps between them */
function marksOf(size: number, shared: Set<number>): boolean[] {
  const marks = Array.from({ length: size }, (_, place) => !shared.has(place));
  let last = -1;
  for (const [place, isMarked] of [...marks].entries()) {
    if (!isMarked) continue;
    if (last >= 0 && place - last - 1 <= SMALL_GAP) marks.fill(true, last, place);
    last = place;
  }
  return marks;
}

const whole = (text: string): Part[] => [{ text, isDifferent: false }];

/**
 * What both begin and end with belongs together, or a word that comes twice would be matched
 * with its first place and tear the change apart.
 */
function sharedPlaces(a: string[], b: string[]): [number, number][] {
  const shorter = Math.min(a.length, b.length);
  let begin = 0;
  while (begin < shorter && a[begin] === b[begin]) begin++;
  let end = 0;
  while (end < shorter - begin && a.at(-1 - end) === b.at(-1 - end)) end++;
  const middle = longestCommon(a.slice(begin, a.length - end), b.slice(begin, b.length - end));
  return [
    ...Array.from({ length: begin }, (_, i): [number, number] => [i, i]),
    ...middle.map(([i, j]): [number, number] => [begin + i, begin + j]),
    ...Array.from({ length: end }, (_, i): [number, number] => [a.length - end + i, b.length - end + i]),
  ];
}

/** The places of the words that both have in the same order, as many as there can be */
function longestCommon(a: string[], b: string[]): [number, number][] {
  const width = b.length + 1;
  /** At [i, j]: how many words the ends of both from there on share */
  const size = new Uint16Array((a.length + 1) * width);
  const at = (i: number, j: number) => size[i * width + j] ?? 0;
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      size[i * width + j] = a[i] === b[j] ? at(i + 1, j + 1) + 1 : Math.max(at(i + 1, j), at(i, j + 1));
    }
  }
  const found: [number, number][] = [];
  for (let i = 0, j = 0; i < a.length && j < b.length; ) {
    if (a[i] === b[j]) found.push([i++, j++]);
    else if (at(i + 1, j) >= at(i, j + 1)) i++;
    else j++;
  }
  return found;
}

/** Neighbours of the same kind become one part. */
function joined(words: string[], marks: boolean[]): Part[] {
  const parts: Part[] = [];
  words.forEach((word, place) => {
    const isDifferent = marks[place] === true;
    const last = parts.at(-1);
    if (last?.isDifferent === isDifferent) last.text += ` ${word}`;
    else parts.push({ text: word, isDifferent });
  });
  return parts;
}
