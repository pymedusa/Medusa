import { useState } from "react";
import { webRoot } from "../../lib/api";
export function ShowNetwork({ network }: { network?: string }) {
  const [failed, setFailed] = useState(false);
  const replacements: Record<string, string> = {
    Č: "C",
    á: "a",
    é: "e",
    ñ: "n",
    É: "e",
    ק: "q",
    ש: "s",
    ת: "t",
    " ": "-",
  };
  const name = (network ?? "")
    .replace(/[ČáéñÉקשת ]/g, (character) => replacements[character] ?? character)
    .toLowerCase();
  return (
    <img
      className="show-network-image"
      width={54}
      height={27}
      src={`${webRoot}/images/network/${failed || !name ? "nonetwork" : encodeURIComponent(name)}.png`}
      alt={network || "No Network"}
      title={network || "No Network"}
      onError={() => setFailed(true)}
    />
  );
}
