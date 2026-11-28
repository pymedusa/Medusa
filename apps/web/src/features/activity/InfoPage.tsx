import { IrcPage } from "./IrcPage";
import { NewsArticle } from "./NewsArticle";
export function InfoPage({ section }: { section: string }) {
  return section === "irc" ? <IrcPage /> : <NewsArticle section={section} />;
}
