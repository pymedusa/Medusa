import { useState } from "react";
import { webRoot } from "../../lib/api";

export function ShowPoster({
  slug,
  title,
  type = "poster",
}: {
  slug: string;
  title: string;
  type?: "poster" | "banner";
}) {
  const [failed, setFailed] = useState(false);
  const match = /^(\D+)(\d+)$/.exec(slug);
  if (failed || !match)
    return (
      <div className="poster-placeholder" aria-hidden="true">
        {title.slice(0, 1).toUpperCase()}
      </div>
    );
  return (
    <img
      className="show-poster"
      src={`${webRoot}/cache/images/${encodeURIComponent(match[1] ?? "")}/${match[2]}.${type}.jpg`}
      alt=""
      loading="lazy"
      width={240}
      height={360}
      onError={() => setFailed(true)}
    />
  );
}
