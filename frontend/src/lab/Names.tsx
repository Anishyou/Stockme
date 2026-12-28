import { Fragment } from "react";
import { short } from "./words";
import { plain } from "../lib/words";

/** What somebody typed or put into the address, one after the other */
export function Names({ all }: { all: string[] }) {
  return all.map((name, i) => (
    <Fragment key={i}>
      {i > 0 && (i === all.length - 1 ? " and " : ", ")}
      <bdi>{short(plain(name))}</bdi>
    </Fragment>
  ));
}
