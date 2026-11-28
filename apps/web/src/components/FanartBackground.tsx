import { useState } from "react";
import { webRoot } from "../lib/api";
import { validShowSlug } from "../lib/show-document";

/** Uses the authenticated artwork cache without exposing an API token in the image URL. */
export function FanartBackground({ slug, opacity }: { slug: string; opacity: number }) {
  const [failed, setFailed] = useState(false);
  if (failed || !validShowSlug(slug)) return null;
  const match = /^(\D+)(\d+)$/.exec(slug)!;
  return (
    <div
      className="fanart-background"
      aria-hidden="true"
      style={{ opacity: Math.max(0, Math.min(1, opacity)) }}
    >
      <img
        src={`${webRoot}/cache/images/${match[1]}/${match[2]}.fanart.jpg`}
        alt=""
        onError={() => setFailed(true)}
      />
    </div>
  );
}
