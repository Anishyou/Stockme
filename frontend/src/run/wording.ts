/** Which words two passages do not share, so that the eye finds the change at once. */

export interface Part {
  text: string;
  /** Not at this place in the other passage */
  isDifferent: boolean;
}

/** Longer ones are shown without marks. The time to compare them grows with the square. */
const MOST_WORDS = 1500;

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
  return {
    before: joined(old, new Set(shared.map(([place]) => place))),
    after: joined(now, new Set(shared.map(([, place]) => place))),
  };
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
function joined(words: string[], shared: Set<number>): Part[] {
  const parts: Part[] = [];
  words.forEach((word, place) => {
    const isDifferent = !shared.has(place);
    const last = parts.at(-1);
    if (last?.isDifferent === isDifferent) last.text += ` ${word}`;
    else parts.push({ text: word, isDifferent });
  });
  return parts;
}
