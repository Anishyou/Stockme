import { useEffect, useState } from "react";
import { Header } from "../ui/Header";
import { questionLink, readPlace } from "./address";
import { AskForm } from "./AskForm";
import { PriceList } from "./PriceList";
import { PricePage } from "./PricePage";

/** All questions about share prices, the form that asks a new one, or one of them. */
export function PricesPage() {
  const [place, setPlace] = useState(readPlace);
  const [isNew, setIsNew] = useState(false);
  useEffect(() => {
    const onBack = () => {
      setIsNew(false);
      setPlace(readPlace());
    };
    window.addEventListener("popstate", onBack);
    return () => {
      window.removeEventListener("popstate", onBack);
    };
  }, []);
  return (
    <>
      <Header current="Forecasts" />
      {place.at === "list" ? (
        <PriceList />
      ) : place.at === "ask" ? (
        <AskForm
          first={place.company}
          onAsked={(question) => {
            window.history.pushState(null, "", questionLink(question));
            window.scrollTo(0, 0);
            setPlace(readPlace());
            setIsNew(true);
          }}
        />
      ) : (
        <PricePage key={place.question} id={place.question} version={place.version} isNew={isNew} />
      )}
    </>
  );
}
