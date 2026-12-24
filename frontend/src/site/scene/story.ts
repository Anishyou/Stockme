import { clamp, timing } from "./lock";

/** Seconds until a locked picture has made room for the next question */
const REOPEN = 0.9;

/** What has happened in the picture so far, in plain numbers. It draws nothing. */
export class Story {
  /** Seconds that the far lines have moved */
  drift = 0;
  /** Seconds that this share has been traded. They stop when its answer is locked. */
  trade = 0;
  /** Seconds since the press on "lock", or -1 before it */
  since = -1;
  /** From 1 to 0: how much of the last locked picture is still there */
  rest = 0;
  /** From 0 to 1: how far the last judge who joined can be seen */
  joined = 1;
  before: { answers: number[]; trade: number } | null = null;
  answers: number[];

  constructor(answers: number[]) {
    this.answers = answers;
  }

  get locked() {
    return this.since >= timing(this.answers.length).done;
  }

  /** Something happens that has to look smooth. Otherwise the lines only drift. */
  get busy() {
    return this.rest > 0 || this.joined < 1 || (this.since >= 0 && !this.locked);
  }

  lock() {
    if (this.since < 0) this.since = 0;
  }

  /** One more judge */
  join(answers: number[]) {
    this.answers = answers;
    this.joined = 0;
  }

  /** The next question, or the same one again */
  reopen(answers: number[]) {
    this.before = { answers: this.answers, trade: this.trade };
    this.answers = answers;
    // Far enough away in the prices to be another share
    this.trade += 90;
    this.since = -1;
    this.rest = 1;
  }

  advance(seconds: number) {
    this.drift += seconds;
    this.rest = clamp(this.rest - seconds / REOPEN);
    this.joined = clamp(this.joined + seconds / 0.5);
    const { snap, done } = timing(this.answers.length);
    if (this.since < snap) this.trade += seconds;
    if (this.since >= 0) this.since = Math.min(done, this.since + seconds);
  }
}

/** The end of it, for a picture that stands still */
export function finished(answers: number[]): Story {
  const story = new Story(answers);
  story.lock();
  story.advance(timing(answers.length).snap);
  story.advance(9);
  return story;
}
