import { useState } from "react";
import { webRoot } from "../../lib/api";
import { BannerPlaceholder } from "./BannerPlaceholder";

export function ShowPoster({
  slug,
  title,
  type = "poster",
  hideWhenMissing = false,
}: {
  slug: string;
  title: string;
  type?: "poster" | "banner";
  hideWhenMissing?: boolean;
}) {
  const [failed, setFailed] = useState<string | null>(null);
  const match = /^(\D+)(\d+)$/.exec(slug);
  const source = match
    ? `${webRoot}/cache/images/${encodeURIComponent(match[1] ?? "")}/${match[2]}.${type}.jpg`
    : null;
  if ((!source || failed === source) && hideWhenMissing) return null;
  if ((!source || failed === source) && type === "banner")
    return <BannerPlaceholder title={title} />;
  if (!source || failed === source)
    return (
      <div className="poster-placeholder" aria-hidden="true">
        {title.slice(0, 1).toUpperCase()}
      </div>
    );
  return (
    <img
      className="show-poster"
      src={source}
      alt=""
      loading="lazy"
      width={type === "banner" ? 350 : 240}
      height={type === "banner" ? 65 : 360}
      onError={() => setFailed(source)}
    />
  );
}
