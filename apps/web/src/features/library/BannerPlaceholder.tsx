import { webRoot } from "../../lib/api";
import "./banner-placeholder.css";

export function BannerPlaceholder({ title }: { title: string }) {
  return (
    <div className="banner-placeholder" aria-hidden="true">
      <img
        className="show-poster"
        src={`${webRoot}/images/banner.png`}
        alt=""
        width={758}
        height={140}
      />
      <span className="banner-placeholder-title" title={title}>
        {title}
      </span>
    </div>
  );
}
