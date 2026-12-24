import type { CompanyListed } from "../api/types";

const groupsOf = (companies: CompanyListed[]) =>
  [
    { name: "Ready", companies: companies.filter((one) => one.can_ask_share) },
    { name: "No current price yet", companies: companies.filter((one) => !one.can_ask_share) },
  ].filter((group) => group.companies.length > 0);

/** The options of a list of companies: first those whose share can be asked about right now. */
export const CompanyOptions = ({
  companies,
  nameOf = ({ name }) => name,
}: {
  companies: CompanyListed[];
  nameOf?: (company: CompanyListed) => string;
}) =>
  groupsOf(companies).map(({ name, companies }) => (
    <optgroup key={name} label={`${name} (${companies.length})`}>
      {companies.map((one) => (
        <option key={one.id} value={one.id}>
          {nameOf(one)}
        </option>
      ))}
    </optgroup>
  ));
