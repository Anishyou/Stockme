import { showDay } from "./dates";

interface Titled {
  title: string;
  url: string;
}

/** The table of past share prices, as the service names it: with a day as computers write it */
const TITLE = /^(Closing prices of .+ until )(\d{4}-\d{2}-\d{2})$/;
const ADDRESS = "https://eodhd.com/financial-summary/";

const found = ({ title, url }: Titled) => {
  const [, words, day] = (url.startsWith(ADDRESS) && TITLE.exec(title)) || [];
  return words && day && !Number.isNaN(Date.parse(day)) ? words + showDay(day) : null;
};

export const isPastPrices = (document: Titled) => found(document) !== null;

/**
 * The title of a document, with the day of past prices written like every other date. What is
 * stored stays: agents have read it, and runs are compared by what they have read.
 */
export const titleOf = (document: Titled) => found(document) ?? document.title;

/** Whether a run had nothing but past prices to go by */
export const readOnlyPrices = (documents: Titled[]) => documents.length > 0 && documents.every(isPastPrices);

export const ONLY_PRICES =
  "The agents only had past share prices to go by, and no news or filing.";
