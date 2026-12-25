import { expect, it } from "vitest";
import { compareWording, type Part } from "./wording";

const shown = (parts: Part[]) =>
  parts.map((part) => (part.isDifferent ? `[${part.text}]` : part.text)).join(" ");

const compare = (before: string, after: string) => {
  const found = compareWording(before, after);
  return [shown(found.before), shown(found.after)];
};

it("marks the words that only one of the two has", () => {
  expect(
    compare(
      "We expect revenue to grow by at least 8% this year.",
      "We expect revenue to grow in the high single digits this year.",
    ),
  ).toEqual([
    "We expect revenue to grow [by at least 8%] this year.",
    "We expect revenue to grow [in the high single digits] this year.",
  ]);
});

it("keeps a change together although one of its words comes again", () => {
  expect(compare("It will grow by 8% in the year.", "It will grow in the mid range in the year.")).toEqual([
    "It will grow [by 8%] in the year.",
    "It will grow [in the mid range] in the year.",
  ]);
  expect(compare("more and more pumps", "more pumps")).toEqual(["more [and more] pumps", "more pumps"]);
});

it("marks nothing where only signs or spaces differ", () => {
  expect(compare("Growth, as  planned.", "Growth as\nplanned")).toEqual(["Growth, as planned.", "Growth as planned"]);
});

it("sees a changed figure", () => {
  expect(compare("about 8% of sales", "about 9% of sales")).toEqual(["about [8%] of sales", "about [9%] of sales"]);
  expect(compare("about 8% of sales", "about 8 of sales")).toEqual(["about [8%] of sales", "about [8] of sales"]);
});

it("marks all of two passages that share nothing", () => {
  expect(compare("One thing", "Another matter")).toEqual(["[One thing]", "[Another matter]"]);
});

it("shows very long passages as they are", () => {
  const long = "word ".repeat(2000).trim();
  expect(compareWording(long, `${long} more`).after).toEqual([{ text: `${long} more`, isDifferent: false }]);
});
